# Paper-test of the tweet's setup on recorded live data. No orders are placed anywhere.
import json, sys, math, bisect, statistics as st, collections, datetime, subprocess
DIRS = sys.argv[1:]
def iso_ms(s): return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000
def pct(a, q): a = sorted(a); return a[min(len(a) - 1, int(len(a) * q))] if a else float("nan")
# ---------- load ----------
B, C, R, M = [], [], [], {}
BBA = collections.defaultdict(list); TR = []; EV = collections.defaultdict(list); DLY_PC = []; DLY_TR = []; NP = 0
for d in DIRS:
    for m in json.load(open(f"{d}/markets.json")): M[m["start"]] = m
for d in DIRS:
    for l in open(f"{d}/binance.jsonl"): x = json.loads(l); B.append((x["t"] / 1e6, x["T"], x["p"]))
    for l in open(f"{d}/coinbase.jsonl"): x = json.loads(l); C.append((x["t"] / 1e6, iso_ms(x["time"]), x["p"]))
    for l in open(f"{d}/rtt.jsonl"): R.append(json.loads(l))
cut = 0
for d in DIRS:
    last = 0
    for l in open(f"{d}/poly.jsonl"):
        x = json.loads(l); tl = x["t"] / 1e6
        if tl <= cut: continue
        last = max(last, tl)
        for e in (x["m"] if isinstance(x["m"], list) else [x["m"]]):
            NP += 1; ts = float(e["timestamp"]) if e.get("timestamp") else tl
            if "price_changes" in e:
                if NP % 20 == 0: DLY_PC.append(tl - ts)
                for c in e["price_changes"]:
                    a = c["asset_id"]
                    if c.get("best_bid") and c.get("best_ask"): BBA[a].append((ts, float(c["best_bid"]), float(c["best_ask"])))
                    if c["side"] == "BUY": EV[a].append((ts, 1, (round(float(c["price"]), 2), float(c["size"]))))
            elif e.get("event_type") == "book":
                a = e["asset_id"]
                if e.get("bids") and e.get("asks"): BBA[a].append((ts, max(float(b["price"]) for b in e["bids"]), min(float(q["price"]) for q in e["asks"])))
                EV[a].append((ts, 0, {round(float(b["price"]), 2): float(b["size"]) for b in e.get("bids", [])}))
            elif e.get("event_type") == "last_trade_price":
                DLY_TR.append(tl - ts); a = e["asset_id"]
                TR.append((ts, a, float(e["price"]), float(e["size"]), e["side"]))
                EV[a].append((ts, 2, (round(float(e["price"]), 2), float(e["size"]), e["side"])))
    cut = max(cut, last)
B.sort(); C.sort()
# dedupe overlapping recorders: keep first copy of each exchange trade by (exchange time, price)
def dedupe(a):
    seen = set(); out = []
    for z in a:
        k = (z[1], z[2])
        if k not in seen: seen.add(k); out.append(z)
    return out
B, C = dedupe(B), dedupe(C)
tok2 = {}
for s, m in M.items():
    for i, tk in enumerate(m["tokens"]): tok2[tk] = (s, m["outcomes"][i])
print(f"loaded: {len(B)} Binance trades, {len(C)} Coinbase trades, {NP} Polymarket events, span {(B[-1][0]-B[0][0])/60000:.0f} min")
# ---------- 1. feed delays ----------
print("\n== 1. Feed delay as seen from this container (Google Cloud, Iowa; via a proxy) ==")
print("   one-way = local receive time - exchange timestamp (includes ~+25ms clock-offset uncertainty)")
for name, a in [("Binance (public mirror)", B), ("Coinbase", C)]:
    dl = [t - T for t, T, _ in a]; print(f"   {name:24s} p50 {pct(dl,.5):7.0f} ms   p95 {pct(dl,.95):7.0f} ms")
pd_ = DLY_TR
pc = DLY_PC
print(f"   {'Polymarket book updates':24s} p50 {pct(pc,.5):7.0f} ms   p95 {pct(pc,.95):7.0f} ms   (>1s late: {100*sum(x>1000 for x in pc)/max(len(pc),1):.0f}% of updates)")
print(f"   {'Polymarket trade prints':24s} p50 {pct(pd_,.5):7.0f} ms   p95 {pct(pd_,.95):7.0f} ms")
for f in ["binance", "coinbase", "poly"]:
    r = [x["ms"] for x in R if x["f"] == f]
    if r: print(f"   websocket round trip {f:9s} p50 {pct(r,.5):6.0f} ms")
# ---------- official outcomes ----------
OUT = {}
for s, m in M.items():
    try:
        e = json.loads(subprocess.run(["curl", "-s", "--max-time", "15", f"https://gamma-api.polymarket.com/events?slug={m['slug']}"], capture_output=True, text=True).stdout)[0]["markets"][0]
        op = [float(v) for v in json.loads(e["outcomePrices"])]
        if max(op) > 0.99: OUT[s] = m["outcomes"][op.index(max(op))]
    except Exception: pass
# ---------- fair value from Binance (proxy for Chainlink 60s TWAP) ----------
B2 = sorted((z[1], z[2]) for z in B); bt = [z[0] for z in B2]; bp = [z[1] for z in B2]  # Binance exchange clock
def px(t):
    i = bisect.bisect_right(bt, t) - 1; return bp[i] if i >= 0 else None
def twap(a, b, step=0.25):
    v = [px(a + k * step) for k in range(int((b - a) / step))]; v = [x for x in v if x]; return sum(v) / len(v) if v else None
# per-second volatility (in $ per sqrt(s)) from 1s Binance returns
secs = range(int(bt[0] / 1000) + 1, int(bt[-1] / 1000)); ps = [px(s * 1000) for s in secs]
dif = [b - a for a, b in zip(ps, ps[1:]) if a and b]; SIG = st.pstdev(dif)
print(f"\n   BTC realised volatility: {SIG:.2f} $/sqrt(s)  (~{SIG*math.sqrt(300):.0f} $ per 5 min)")
Phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))
KS = {}
FC = {}
def fair_up(s, t):
    k = (s, int(t // 100))
    if k not in FC: FC[k] = _fair_up(s, k[1] * 100)
    return FC[k]
def _fair_up(s, t):  # market s window [s, s+300] s
    if s not in KS: KS[s] = twap((s - 60) * 1000, s * 1000)
    K = KS[s]; end = (s + 300) * 1000; a = end - 60_000; S = px(t)
    if K is None or S is None or t >= end: return None
    if t < a:
        mean = S; var = SIG**2 * ((a - t) / 1000 + 20)
    else:
        known = twap(a, t) if t - a > 500 else S; r = (end - t) / 1000; w = (t - a) / 60_000
        mean = w * known + (1 - w) * S; var = SIG**2 * r**3 / (3 * 3600)
    return Phi((mean - K) / math.sqrt(var)) if var > 0 else (1.0 if mean >= K else 0.0)
complete = sorted(s for s in M if s in OUT and (s - 60) * 1000 > bt[0] and (s + 300) * 1000 < bt[-1])
agree = sum((("Up" if twap((s + 240) * 1000, (s + 300) * 1000) >= KS.setdefault(s, twap((s - 60) * 1000, s * 1000)) else "Down") == OUT[s]) for s in complete)
print(f"   complete markets with official result: {len(complete)}; Binance-TWAP proxy agrees with official outcome in {agree}/{len(complete)}")
print("   outcomes:", " ".join(OUT[s][0] for s in complete))
# ---------- Polymarket book state (best bid/ask per token, on local clock) ----------
for v in BBA.values(): v.sort()
TR.sort()
BT = {k: [z[0] for z in v] for k, v in BBA.items()}
def bba(tok, t):
    i = bisect.bisect_right(BT[tok], t) - 1; return BBA[tok][i][1:] if i >= 0 else (None, None)
# ---------- 2. lead-lag: how long until Polymarket reprices after BTC moves ----------
print("\n== 2. How fast does Polymarket reprice after a BTC move? (Binance exchange time vs Polymarket server time) ==")
STEP = 100; lags = range(0, 31); num = collections.Counter(); n = 0; xs = []; ys = []
events = []
for s in complete:
    up = M[s]["tokens"][0]
    ts = list(range((s + 10) * 1000, (s + 270) * 1000, STEP))
    fv = [fair_up(s, t) for t in ts]; mid = []
    for t in ts:
        b, a = bba(up, t); mid.append((b + a) / 2 if b is not None and a - b <= 0.05 else None)
    for i in range(len(ts) - 31):
        if fv[i] is None or fv[i + 1] is None: continue
        dF = fv[i + 1] - fv[i]
        for L in lags:
            if mid[i + L] is not None and mid[i + L + 1] is not None:
                xs.append((L, dF, mid[i + L + 1] - mid[i + L]))
    # event study: fair value jumps >=3c within 500ms
    i = 0
    while i < len(ts) - 60:
        if fv[i] is not None and fv[i + 5] is not None and abs(fv[i + 5] - fv[i]) >= 0.03 and mid[i] is not None and 0.1 < fv[i] < 0.9:
            sgn = 1 if fv[i + 5] > fv[i] else -1; target = abs(fv[i + 5] - fv[i]) / 2
            for k in range(1, 60):
                if mid[i + k] is not None and sgn * (mid[i + k] - mid[i]) >= target: events.append(k * STEP); break
            else: events.append(None)
            i += 30
        else: i += 1
cor = {}
for L in lags:
    a = [(x, y) for l, x, y in xs if l == L]
    if len(a) > 50:
        mx = st.mean(x for x, _ in a); my = st.mean(y for _, y in a)
        cv = sum((x - mx) * (y - my) for x, y in a); sx = math.sqrt(sum((x - mx) ** 2 for x, _ in a)); sy = math.sqrt(sum((y - my) ** 2 for _, y in a))
        cor[L] = cv / (sx * sy) if sx and sy else 0
best = max(cor, key=cor.get) if cor else 0
print("   correlation of BTC-implied fair-value change with later Polymarket mid change, by lag:")
print("   " + "  ".join(f"{L*STEP}ms:{cor[L]:+.2f}" for L in [0, 1, 2, 3, 5, 8, 10, 15, 20, 30] if L in cor))
print(f"   peak at {best*STEP} ms after the move")
ok = [e for e in events if e is not None]
print(f"   {len(events)} sharp moves (fair value shifts >=3c in 0.5s): Polymarket mid covered half the move in p50 {pct(ok,.5):.0f} ms, p90 {pct(ok,.9):.0f} ms; never within 6s: {events.count(None)}")
# ---------- 3. UP + DOWN < $1 ----------
print("\n== 3. Is UP + DOWN ever buyable for under $1? ==")
under = 0; tot = 0; mins = []; bidsum = []
for s in complete:
    u, d = M[s]["tokens"]
    for t in range(s * 1000, (s + 295) * 1000, 250):
        bu, au = bba(u, t); bd, ad = bba(d, t)
        if au is None or ad is None: continue
        tot += 1; mins.append(au + ad); bidsum.append(bu + bd)
        if au + ad < 1: under += 1
print(f"   best ask UP + best ask DOWN: p50 {pct(mins,.5):.2f}, min {min(mins):.2f}; under $1.00 in {under}/{tot} snapshots ({100*under/max(tot,1):.1f}%)")
print(f"   best bid UP + best bid DOWN: p50 {pct(bidsum,.5):.2f}, max {max(bidsum):.2f}  -> resting bids on both sides already sum to ~$0.99")
# ---------- 4. ladder paper trading ----------
print("\n== 4. Paper-trading the ladder (5 shares per price level, maker orders, no fees) ==")
print("   fill rule 'front of queue' = optimistic: any taker sell at or below our bid fills us")
print("   fill rule 'trade-through'  = conservative: only fills if price trades below our bid")
SIZE = 5
def sim(strategy, L, rule, margin=0.02):
    pnl = collections.Counter(); cost = 0; fills = 0; per_mkt = collections.defaultdict(lambda: [0, 0, 0.0, 0.0])
    for t, tok, p, sz, side in TR:
        if side != "SELL" or tok not in tok2: continue
        s, oc = tok2[tok]
        if s not in complete or not (s * 1000 <= t < (s + 300) * 1000): continue
        tq = t - L  # our quotes reflect what we knew L ms before the trade
        b, a = bba(tok, tq)
        if a is None: continue
        top = round(a - 0.01, 2)  # never cross the spread
        if strategy == "fair":
            f = fair_up(s, tq)
            if f is None: continue
            f = f if oc == "Up" else 1 - f
            top = min(top, math.floor((f - margin) * 100) / 100)
        if top < 0.01: continue
        if rule == "front": hit = [p] if p <= top else []
        else: hit = [round(x / 100, 2) for x in range(int(round(p * 100)) + 1, int(round(top * 100)) + 1)][:1]
        for lvl in hit:
            q = min(SIZE, sz) if rule == "front" else SIZE
            win = 1.0 if OUT[s] == oc else 0.0
            pnl[s] += q * (win - lvl); cost += q * lvl; fills += 1
            pm = per_mkt[s]; pm[0 if oc == "Up" else 1] += q; pm[2 if oc == "Up" else 3] += q * lvl
    tot = sum(pnl.values()); wins = sum(1 for s in complete if pnl[s] > 0)
    paired = [(c1 / n1 + c2 / n2) for n1, n2, c1, c2 in per_mkt.values() if n1 and n2]
    return tot, cost, fills, wins, paired, pnl
rows = [("naive ladder (every level below ask)", "naive", 0), ("fair-value ladder, 2ms stale", "fair", 2), ("fair-value ladder, 150ms stale (this box)", "fair", 150), ("fair-value ladder, 500ms stale", "fair", 500), ("fair-value ladder, 2s stale", "fair", 2000)]
for rule in ["front", "through"]:
    print(f"   -- fill rule: {'front of queue' if rule=='front' else 'trade-through'} --")
    for label, strat, L in rows:
        tot, cost, fills, wins, paired, pnl = sim(strat, L, rule)
        avgpair = f"{st.mean(paired):.2f}" if paired else "-"
        print(f"   {label:42s} fills {fills:5d}  capital ${cost:8.0f}  PnL ${tot:+8.2f}  ({100*tot/max(cost,1):+5.1f}%)  green mkts {wins}/{len(complete)}  avg UP+DOWN cost {avgpair}")
tot, cost, fills, wins, paired, pnl = sim("fair", 150, "front")
print("   per-market PnL, fair-value ladder @150ms, front-of-queue: " + " ".join(f"{OUT[s][0]}:{pnl[s]:+.0f}" for s in complete))

# ---------- 5. queue-aware ladder simulation ----------
print("\n== 5. Ladder with a realistic order queue (join the back of the line at each price; fill only after orders ahead trade) ==")
for v in EV.values(): v.sort(key=lambda z: (z[0], z[1]))
capcache = {}
def cap(strategy, s, oc, tok, t, L, margin=0.02):
    key = (strategy, s, oc, L, int((t - L) // 100))
    if key in capcache: return capcache[key]
    b, a = bba(tok, t - L); c = None
    if a is not None:
        c = round(a - 0.01, 2)
        if strategy == "fair":
            f = fair_up(s, t - L)
            if f is None: c = None
            else:
                f = f if oc == "Up" else 1 - f; c = min(c, math.floor((f - margin) * 100) / 100)
    capcache[key] = c; return c
def simq(strategy, L):
    pnl = collections.Counter(); cost = 0.0; nf = 0; legs = collections.defaultdict(lambda: [0, 0, 0.0, 0.0])
    for tok, evs in EV.items():
        if tok not in tok2: continue
        s, oc = tok2[tok]
        if s not in complete: continue
        win = 1.0 if OUT[s] == oc else 0.0
        book = {}; mine = {}; lastc = -1; dirty = True  # mine: level -> [queue_ahead, remaining]
        for ts, kind, x in evs:
            if not (s * 1000 <= ts < (s + 300) * 1000): continue
            c = cap(strategy, s, oc, tok, ts, L)
            if c != lastc or dirty:
                for lvl in [l for l in mine if c is None or l > c]: del mine[lvl]      # cancel above the limit
                if c is not None:
                    for k in range(1, int(round(c * 100)) + 1):                          # post missing levels at back of queue
                        lvl = k / 100
                        if lvl not in mine: mine[lvl] = [book.get(lvl, 0.0), SIZE]
                lastc = c; dirty = False
            if kind == 0:
                book = dict(x); dirty = True
                for lvl, m in mine.items(): m[0] = min(m[0], book.get(lvl, 0.0))
            elif kind == 1:
                lvl, sz = x; book[lvl] = sz
                if lvl in mine: mine[lvl][0] = min(mine[lvl][0], sz)
            elif kind == 2 and x[2] == "SELL":
                p, sz, _ = x; fills = []
                for lvl, m in mine.items():
                    if lvl > p + 1e-9: fills.append((lvl, m[1]))                         # traded through: fully filled
                    elif abs(lvl - p) < 1e-9:
                        q = max(0.0, min(m[1], sz - m[0])); m[0] = max(0.0, m[0] - sz)
                        if q > 0: fills.append((lvl, q))
                for lvl, q in fills:
                    pnl[s] += q * (win - lvl); cost += q * lvl; nf += 1
                    lg = legs[s]; lg[0 if oc == "Up" else 1] += q; lg[2 if oc == "Up" else 3] += q * lvl
                    mine[lvl][1] -= q
                    if mine[lvl][1] <= 1e-9: del mine[lvl]; dirty = True                 # repost at back next event
    return pnl, cost, nf, legs
res = {}
for label, strat, L in [("naive ladder (every level below ask)", "naive", 0), ("fair-value ladder, 2ms stale", "fair", 2), ("fair-value ladder, 150ms stale (this box)", "fair", 150), ("fair-value ladder, 2s stale", "fair", 2000)]:
    pnl, cost, nf, legs = simq(strat, L); tot = sum(pnl.values()); res[label] = pnl
    vals = [pnl[s] for s in complete]; sd = st.pstdev(vals) if len(vals) > 1 else 0
    tstat = (st.mean(vals) / (sd / math.sqrt(len(vals)))) if sd else 0
    paired = [(c1 / n1 + c2 / n2) for n1, n2, c1, c2 in legs.values() if n1 and n2]
    print(f"   {label:42s} fills {nf:5d}  capital ${cost:7.0f}  PnL ${tot:+8.2f} ({100*tot/max(cost,1):+5.1f}%)  green {sum(v>0 for v in vals)}/{len(vals)}  per-mkt mean ${st.mean(vals):+.1f} sd ${sd:.1f} (t={tstat:+.2f})")
for label, pnl in res.items():
    print(f"   {label[:26]:26s} per market: " + " ".join(f"{OUT[s][0]}{pnl[s]:+.0f}" for s in complete))
