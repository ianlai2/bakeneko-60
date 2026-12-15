# Records BTC spot trades (Binance mirror, Coinbase) and Polymarket 5m BTC Up/Down books+trades.
import asyncio, json, time, sys, urllib.request, os, websockets
DUR = int(sys.argv[1]); OUT = sys.argv[2]; os.makedirs(OUT, exist_ok=True)
END = time.time() + DUR
def now(): return time.time_ns()
def gamma(slug):
    with urllib.request.urlopen(f"https://gamma-api.polymarket.com/events?slug={slug}", timeout=15) as r:
        e = json.load(r)
    e = e[0]; m = e["markets"][0]
    return {"slug": slug, "start": int(slug.split("-")[-1]), "tokens": json.loads(m["clobTokenIds"]), "outcomes": json.loads(m["outcomes"]), "cond": m["conditionId"]}
markets = []
t = int(time.time()); s0 = t - t % 300
for k in range(0, DUR // 300 + 2):
    try: markets.append(gamma(f"btc-updown-5m-{s0+300*k}"))
    except Exception as ex: print("no market", s0+300*k, ex, flush=True)
json.dump(markets, open(f"{OUT}/markets.json", "w"), indent=1)
print("markets", [m["slug"] for m in markets], flush=True)
files = {n: open(f"{OUT}/{n}.jsonl", "a") for n in ["binance", "coinbase", "poly", "rtt"]}
async def run(name, url, sub, handler, pinger):
    while time.time() < END:
        try:
            async with websockets.connect(url, open_timeout=15, max_size=None, ping_interval=None) as ws:
                if sub: await ws.send(json.dumps(sub))
                pt = asyncio.create_task(pinger(ws))
                try:
                    while time.time() < END:
                        m = await asyncio.wait_for(ws.recv(), 60); handler(m, now())
                finally: pt.cancel()
        except Exception as ex: print(name, "reconnect", repr(ex)[:200], flush=True); await asyncio.sleep(1)
pending = {}
async def ws_ping(name):
    async def p(ws):
        while True:
            await asyncio.sleep(5); t = time.perf_counter()
            try: await asyncio.wait_for(await ws.ping(), 5); files["rtt"].write(json.dumps({"f": name, "ms": (time.perf_counter()-t)*1000, "t": now()})+"\n")
            except Exception: pass
    return p
async def poly_ping(ws):
    while True:
        await asyncio.sleep(5); pending["poly"] = time.perf_counter(); await ws.send("PING")
def h_bin(m, t):
    d = json.loads(m); files["binance"].write(json.dumps({"t": t, "T": d["T"], "p": float(d["p"]), "q": float(d["q"])})+"\n")
def h_cb(m, t):
    d = json.loads(m)
    if d.get("type") in ("match", "last_match"): files["coinbase"].write(json.dumps({"t": t, "time": d["time"], "p": float(d["price"]), "q": float(d["size"])})+"\n")
def h_poly(m, t):
    if m == "PONG":
        if "poly" in pending: files["rtt"].write(json.dumps({"f": "poly", "ms": (time.perf_counter()-pending.pop("poly"))*1000, "t": t})+"\n")
        return
    files["poly"].write(json.dumps({"t": t, "m": json.loads(m)})+"\n")
async def flusher():
    while time.time() < END:
        await asyncio.sleep(2); [f.flush() for f in files.values()]
async def main():
    toks = [x for m in markets for x in m["tokens"]]
    await asyncio.gather(
        run("binance", "wss://data-stream.binance.vision/ws/btcusdt@trade", None, h_bin, await ws_ping("binance")),
        run("coinbase", "wss://ws-feed.exchange.coinbase.com", {"type": "subscribe", "product_ids": ["BTC-USD"], "channels": ["matches"]}, h_cb, await ws_ping("coinbase")),
        run("poly", "wss://ws-subscriptions-clob.polymarket.com/ws/market", {"assets_ids": toks, "type": "market"}, h_poly, poly_ping),
        flusher())
asyncio.run(main()); print("done", flush=True)
