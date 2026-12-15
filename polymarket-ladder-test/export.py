# Turns the paper-test outputs into JSON source files for the results page.
# Inputs: inputs/results.txt (analyze.py output), inputs/signbench.txt (signbench.py output),
#         inputs/leaderboard_*.json (Polymarket data API v2 leaderboard snapshots).
import json, re, os, sys, datetime, subprocess, zoneinfo
HERE = os.path.dirname(os.path.abspath(__file__)); IN = os.path.join(HERE, "inputs"); OUT = os.path.join(HERE, "export")
os.makedirs(OUT, exist_ok=True)
CODE = open(os.path.abspath(__file__)).read()
R = open(os.path.join(IN, "results.txt")).read()
num = lambda s: float(s.replace("$", "").replace(",", ""))
def save(name, rows, inputs):
    meta = [{"label": "export.py", "value": CODE, "type": "code", "lang": "python"}, {"label": "Input", "value": inputs},
            {"label": "Test code", "value": "polymarket-ladder-test/ in github.com/ianlai2/bakeneko-60 (pull request #1)"}]
    json.dump({"rows": rows, "meta": meta}, open(os.path.join(OUT, name + ".json"), "w"), indent=1)

# ---- run summary ----
m = re.search(r"loaded: (\d+) Binance trades, (\d+) Coinbase trades, (\d+) Polymarket events, span (\d+) min", R)
c = re.search(r"complete markets with official result: (\d+); Binance-TWAP proxy agrees with official outcome in (\d+)/(\d+)", R)
v = re.search(r"BTC realised volatility: ([\d.]+) \$/sqrt\(s\)\s+\(~(\d+) \$ per 5 min\)", R)
outcomes = re.search(r"outcomes: ([UD ]+)\n", R).group(1).split()
starts = [1797316800 + 300 * k for k in range(len(outcomes))]
# cross-check every outcome against Polymarket's official result
for s, o in zip(starts, outcomes):
    e = json.loads(subprocess.run(["curl", "-s", "--max-time", "15", f"https://gamma-api.polymarket.com/events?slug=btc-updown-5m-{s}"], capture_output=True, text=True).stdout)[0]["markets"][0]
    op = [float(x) for x in json.loads(e["outcomePrices"])]; names = json.loads(e["outcomes"])
    assert names[op.index(max(op))][0] == o, (s, o)
ET = zoneinfo.ZoneInfo("America/New_York")
lab = lambda s: datetime.datetime.fromtimestamp(s, ET).strftime("%-I:%M %p ET")
save("run", [{"minutes": int(m.group(4)), "markets": int(c.group(1)), "binance_trades": int(m.group(1)), "coinbase_trades": int(m.group(2)),
              "polymarket_events": int(m.group(3)), "proxy_agrees": int(c.group(2)), "btc_move_5min_usd": int(v.group(2)),
              "first_market": lab(starts[0]), "last_market_end": lab(starts[-1] + 300), "date": datetime.datetime.fromtimestamp(starts[0], ET).strftime("%Y-%m-%d")}],
     "results.txt (analyze.py on 2 recordings, 2026-12-15 06:38-07:41 UTC); outcomes checked against Polymarket's gamma API")

# ---- feed latency ----
rows = []
for label, feed in [("Binance (public mirror)", "Binance BTC trades"), ("Coinbase", "Coinbase BTC trades"), ("Polymarket book updates", "Polymarket book updates"), ("Polymarket trade prints", "Polymarket trade prints")]:
    x = re.search(re.escape(label) + r"\s+p50\s+(\d+) ms\s+p95\s+(\d+) ms", R)
    rows.append({"feed": feed, "kind": "One-way delay", "p50_ms": int(x.group(1)), "p95_ms": int(x.group(2))})
for f, feed in [("binance", "Binance (public mirror)"), ("coinbase", "Coinbase"), ("poly", "Polymarket")]:
    x = re.search(r"websocket round trip " + f + r"\s+p50\s+(\d+) ms", R)
    rows.append({"feed": feed, "kind": "Websocket round trip", "p50_ms": int(x.group(1)), "p95_ms": None})
late = int(re.search(r">1s late: (\d+)% of updates", R).group(1))
save("latency", rows, "results.txt section 1 (receive time on the test machine minus exchange timestamp; ~25 ms clock-offset uncertainty)")

# ---- reaction speed ----
corr = re.search(r"by lag:\n\s+(.+)\n", R).group(1)
save("reaction", [{"lag_ms": int(a), "correlation": float(b)} for a, b in re.findall(r"(\d+)ms:([+-][\d.]+)", corr)],
     "results.txt section 2: correlation of BTC-implied fair-value change (Binance exchange time) with later Polymarket UP mid change (Polymarket server time), 100 ms steps")
s = re.search(r"(\d+) sharp moves .*?half the move in p50 (\d+) ms, p90 (\d+) ms; never within 6s: (\d+)", R)
save("sharp_moves", [{"moves": int(s.group(1)), "half_p50_ms": int(s.group(2)), "half_p90_ms": int(s.group(3)), "not_within_6s": int(s.group(4)), "updates_over_1s_late_pct": late}],
     "results.txt section 2: fair-value shifts of 3c or more within 0.5 s, and time until the Polymarket mid covered half of the shift")

# ---- UP + DOWN parity ----
a = re.search(r"best ask UP \+ best ask DOWN: p50 ([\d.]+), min ([\d.]+); under \$1.00 in (\d+)/(\d+) snapshots", R)
b = re.search(r"best bid UP \+ best bid DOWN: p50 ([\d.]+), max ([\d.]+)", R)
save("parity", [{"snapshots": int(a.group(4)), "under_1": int(a.group(3)), "ask_sum_p50": float(a.group(1)), "ask_sum_min": float(a.group(2)), "bid_sum_p50": float(b.group(1)), "bid_sum_max": float(b.group(2))}],
     "results.txt section 3: best asks and best bids of UP and DOWN, sampled every 250 ms")

# ---- ladder results ----
STRATS = [("naive ladder (every level below ask)", "Bid every price below the ask", None), ("fair-value ladder, 2ms stale", "Fair-value ladder", 2),
          ("fair-value ladder, 150ms stale (this box)", "Fair-value ladder", 150), ("fair-value ladder, 500ms stale", "Fair-value ladder", 500), ("fair-value ladder, 2s stale", "Fair-value ladder", 2000)]
sec4 = R[R.index("== 4."):R.index("== 5.")]; sec5 = R[R.index("== 5."):]
rows = []
for model, block in [("First in line (optimistic)", sec4[sec4.index("front of queue --"):sec4.index("trade-through --")]),
                     ("Fill only if price trades through", sec4[sec4.index("trade-through --"):]), ("Realistic queue", sec5)]:
    for key, strat, stale in STRATS:
        x = re.search(re.escape(key) + r"\s+fills\s+(\d+)\s+capital \$\s*([\d.]+)\s+PnL \$\s*([+-]?[\d.]+)\s*\(\s*([+-]?[\d.]+)%\)\s+green(?: mkts)? (\d+)/(\d+)", block)
        if not x: continue
        name = strat if stale is None else f"{strat}, {stale:,} ms stale"
        rows.append({"id": f"{model[:5]}|{name}", "fill_model": model, "strategy": name, "staleness_ms": stale, "fills": int(x.group(1)), "capital_usd": float(x.group(2)),
                     "pnl_usd": float(x.group(3)), "return_pct": float(x.group(4)), "green_markets": int(x.group(5)), "markets": int(x.group(6))})
save("ladder", rows, "results.txt sections 4 and 5: 5 shares per price level, maker orders, no fees or rebates")

pm = re.findall(r"per market: ((?:[UD][+-]\d+ ?)+)", sec5)
names = ["Bid every price below the ask", "Fair-value ladder, 2 ms stale", "Fair-value ladder, 150 ms stale", "Fair-value ladder, 2,000 ms stale"]
rows = []
for nm, line in zip(names, pm):
    for k, tok in enumerate(line.split()):
        assert tok[0] == outcomes[k]
        rows.append({"market": lab(starts[k]), "market_start_utc": datetime.datetime.fromtimestamp(starts[k], datetime.timezone.utc).isoformat(), "outcome": "Up" if tok[0] == "U" else "Down", "strategy": nm, "pnl_usd": int(tok[1:])})
save("per_market", rows, "results.txt section 5 per-market lines (realistic queue model)")

# ---- signing ----
S = open(os.path.join(IN, "signbench.txt")).read()
rows = []
for label, name in [("standard (eth-account)", "Standard library (eth-account)"), ("fast (precomputed + libsecp256k1)", "Fast path (precomputed hashes + libsecp256k1)")]:
    x = re.search(re.escape(label) + r"\s+per order p50 ([\d.]+) ms\s+p95 ([\d.]+) ms\s+all 198 ladder orders ([\d.]+) ms", S)
    rows.append({"method": name, "per_order_p50_ms": float(x.group(1)), "per_order_p95_ms": float(x.group(2)), "ladder_198_ms": float(x.group(3))})
assert "signatures identical: yes" in S
save("signing", rows, "signbench.txt (signbench.py: EIP-712 Polymarket orders, throwaway key, identical signatures)")

# ---- wallet ----
at = open(os.path.join(IN, "leaderboard_fetched_at.txt")).read().strip(); rows = []
for p, label in [("all", "All time"), ("month", "Last 30 days"), ("week", "Last 7 days"), ("day", "Last 24 hours")]:
    d = json.load(open(os.path.join(IN, f"leaderboard_{p}.json")))["data"]
    rows.append({"period": label, "pnl_usd": round(d["pnl"], 2), "volume_usd": round(d["volume"], 2), "pnl_rank": d["rank_pnl"]})
save("wallet", rows, f"Polymarket data API v2 leaderboard for the wallet named in the tweet (stepahead), fetched {at}")
print("wrote", sorted(os.listdir(OUT)))
