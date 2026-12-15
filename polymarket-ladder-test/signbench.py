import time, os, statistics
from eth_account import Account
from eth_account.messages import encode_typed_data
from eth_utils import keccak
import coincurve
acct = Account.create()  # throwaway key, never funded
DOMAIN = {"name": "Polymarket CTF Exchange", "version": "1", "chainId": 137, "verifyingContract": "0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E"}
TYPES = {"Order": [{"name": n, "type": t} for n, t in [("salt","uint256"),("maker","address"),("signer","address"),("taker","address"),("tokenId","uint256"),("makerAmount","uint256"),("takerAmount","uint256"),("expiration","uint256"),("nonce","uint256"),("feeRateBps","uint256"),("side","uint8"),("signatureType","uint8")]]}
TOKEN = 547917770355177235391971714016207456190784750048550758567146698474233266176
def order(price_c, salt):
    size = 10_000_000  # 10 shares, 6 decimals
    return {"salt": salt, "maker": acct.address, "signer": acct.address, "taker": "0x0000000000000000000000000000000000000000", "tokenId": TOKEN,
            "makerAmount": size * price_c // 100, "takerAmount": size, "expiration": 0, "nonce": 0, "feeRateBps": 0, "side": 0, "signatureType": 0}
# A) standard library path
def sign_std(o):
    msg = encode_typed_data(domain_data=DOMAIN, message_types=TYPES, message_data=o)
    s = Account.sign_message(msg, acct.key); return s.signature
# B) fast path: precomputed type hash + domain separator, raw keccak + libsecp256k1
TYPEHASH = keccak(b"Order(uint256 salt,address maker,address signer,address taker,uint256 tokenId,uint256 makerAmount,uint256 takerAmount,uint256 expiration,uint256 nonce,uint256 feeRateBps,uint8 side,uint8 signatureType)")
DOMSEP = keccak(keccak(b"EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)") + keccak(b"Polymarket CTF Exchange") + keccak(b"1") + (137).to_bytes(32,"big") + bytes(12) + bytes.fromhex(DOMAIN["verifyingContract"][2:]))
MAKER = bytes(12) + bytes.fromhex(acct.address[2:]); ZERO = bytes(32); PK = coincurve.PrivateKey(bytes(acct.key))
u = lambda x: x.to_bytes(32, "big")
def sign_fast(o):
    sh = keccak(TYPEHASH + u(o["salt"]) + MAKER + MAKER + ZERO + u(o["tokenId"]) + u(o["makerAmount"]) + u(o["takerAmount"]) + ZERO + ZERO + ZERO + u(o["side"]) + u(o["signatureType"]))
    sig = PK.sign_recoverable(keccak(b"\x19\x01" + DOMSEP + sh), hasher=None)
    return sig[:64] + bytes([sig[64] + 27])
orders = [order(p, int.from_bytes(os.urandom(4), "big")) for p in range(1, 100)] * 2
assert all(sign_std(o) == sign_fast(o) for o in orders[:20]), "signatures differ"
print("signatures identical: yes")
for name, f in [("standard (eth-account)", sign_std), ("fast (precomputed + libsecp256k1)", sign_fast)]:
    for o in orders[:20]: f(o)
    per = []
    for o in orders:
        t = time.perf_counter(); f(o); per.append((time.perf_counter() - t) * 1000)
    t = time.perf_counter(); [f(o) for o in orders[:198]]; batch = (time.perf_counter() - t) * 1000
    print(f"{name:36s} per order p50 {statistics.median(per):.3f} ms  p95 {sorted(per)[int(len(per)*.95)]:.3f} ms   all 198 ladder orders {batch:.1f} ms")
