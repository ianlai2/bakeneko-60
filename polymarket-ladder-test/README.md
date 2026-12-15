# Polymarket 5-minute BTC ladder: paper test

A no-money test of a viral claim. The claim was that a latency-optimised bot runs a "ladder" of bids on
Polymarket's 5-minute "Bitcoin Up or Down" markets, rewrites them about 2 ms after each BTC tick, and makes
steady profit. **No orders were placed.** Everything here records public market data and simulates fills offline.

## Scripts

| File | What it does |
|---|---|
| `probe.py` | Connects to the Binance (public mirror), Coinbase and Polymarket websocket feeds and prints a few messages. |
| `collect.py` | Records BTC trades from both exchanges plus Polymarket's full book and trade stream for each 5-minute market. Usage: `python3 collect.py <seconds> <outdir>`. |
| `signbench.py` | Signs Polymarket-format EIP-712 orders with a throwaway key, both with `eth-account` and with a precomputed-hash + libsecp256k1 path. Checks the signatures match and times both. |
| `analyze.py` | Replays the recordings. Measures feed delay and how fast Polymarket reprices after BTC moves, checks whether UP + DOWN can be bought for under $1, and paper-trades the ladder with optimistic, trade-through and queue-aware fill models. Usage: `python3 analyze.py <outdir> [<outdir2> ...]`. |
| `export.py` | Turns `results.txt`, the signing benchmark output and leaderboard snapshots (placed in `inputs/`) into the JSON source files behind the results page. |
| `results.txt` | Output of `analyze.py` on the run described below. |

Dependencies: `pip install websockets eth-account coincurve`.
Note that `collect.py` writes about 7 GB per hour.

## Run (2026-12-15, 06:38–07:41 UTC, Google Cloud, Iowa)

63 minutes, 12 complete markets. All 12 official outcomes matched a Binance 60-second TWAP proxy.

- **Settlement:** markets settle on Chainlink's BTC/USD 60-second TWAP, start vs end of the window. They do not settle on Binance or Coinbase spot directly.
- **Signing:** about 0.34 ms per order with `eth-account` and about 0.035 ms with the fast path, and the signatures are identical. That is about a 10x speed-up, not the claimed "48 ms → 0.02 ms". Signing a full 198-level ladder takes about 8 ms.
- **Reaction speed:** the Polymarket mid starts following a BTC-implied fair-value move within 100–300 ms. It covers half of a sharp move in about 600 ms (p50).
- **UP + DOWN under $1:** never seen. The best ask on UP plus the best ask on DOWN was at least $1.00 in all 14,160 snapshots (median $1.01).
- **Ladder P&L with a queue-aware fill model** (orders join the back of the queue at each price level):
  - every level below the ask: −30%
  - fair-value ladder with 2 ms staleness: −27%
  - with 150 ms staleness: −18%
  - with 2 s staleness: −29%
- **Optimistic model:** only when fills are assumed to always be first in the queue does the fair-value ladder show about +2% to +7%.

### Caveats

- 12 markets from one time of day is a small sample.
- The fair-value model is a simple Brownian TWAP model, with Binance standing in for Chainlink.
- The queue model is approximate: cancellations ahead of us only shrink the queue via a cap at the level's total size.
- Maker rebates are ignored.
- Polymarket's websocket feed reached the test machine with delay spikes of up to about 19 s. The analysis uses exchange and server timestamps rather than arrival times to avoid look-ahead bias.
