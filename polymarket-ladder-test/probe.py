import asyncio, json, time, websockets, sys
UP, DN = sys.argv[1], sys.argv[2]
async def feed(name, url, sub, n=4, maxwait=15):
    t0=time.time()
    try:
        async with websockets.connect(url, open_timeout=10, max_size=None) as ws:
            print(name, "connected in %.0fms" % ((time.time()-t0)*1000))
            if sub: await ws.send(json.dumps(sub))
            for i in range(n):
                m = await asyncio.wait_for(ws.recv(), maxwait)
                print(name, "MSG", str(m)[:400])
            t=time.perf_counter(); pong=await ws.ping(); await pong; print(name,"ws ping rtt %.1fms"%((time.perf_counter()-t)*1000))
    except Exception as e: print(name, "ERR", repr(e)[:300])
async def main():
    await asyncio.gather(
      feed("BINANCE","wss://data-stream.binance.vision/ws/btcusdt@trade",None),
      feed("COINBASE","wss://ws-feed.exchange.coinbase.com",{"type":"subscribe","product_ids":["BTC-USD"],"channels":["matches"]}),
      feed("POLY","wss://ws-subscriptions-clob.polymarket.com/ws/market",{"assets_ids":[UP,DN],"type":"market"},n=6,maxwait=30),
    )
asyncio.run(main())
