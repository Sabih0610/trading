"""Public-endpoint delay from this PC to several spot exchanges. No account, no keys.

REST: 20 requests over one kept-alive connection; also each exchange's clock offset (NTP-style midpoint).
Stream: subscribe to BTC/USD(T) spot trades for 60 s; delay = local receive time minus the exchange's
trade timestamp, corrected by the clock offset (accurate to about half a request round trip).
"""

import asyncio
import json
import statistics as st
import time

import httpx
import websockets

EX = {
    "Binance": {
        "time": ("https://api.binance.com/api/v3/time", lambda j: j["serverTime"] / 1000),
        "ws": "wss://stream.binance.com:9443/ws/btcusdt@trade",
        "sub": None,
        "ts": lambda m: [m["T"] / 1000] if m.get("e") == "trade" else [],
    },
    "Kraken": {
        "time": ("https://api.kraken.com/0/public/Time", lambda j: j["result"]["unixtime"]),
        "ws": "wss://ws.kraken.com/v2",
        "sub": {"method": "subscribe", "params": {"channel": "trade", "symbol": ["BTC/USD"]}},
        "ts": lambda m: (
            [
                time.mktime(time.strptime(t["timestamp"][:19], "%Y-%m-%dT%H:%M:%S"))
                - time.timezone
                + float("0." + t["timestamp"][20:-1] if len(t["timestamp"]) > 20 else 0)
                for t in m.get("data", [])
            ]
            if m.get("channel") == "trade" and m.get("type") == "update"
            else []
        ),
    },
    "Coinbase": {
        "time": ("https://api.exchange.coinbase.com/time", lambda j: float(j["epoch"])),
        "ws": "wss://ws-feed.exchange.coinbase.com",
        "sub": {"type": "subscribe", "product_ids": ["BTC-USD"], "channels": ["matches"]},
        "ts": lambda m: (
            [
                time.mktime(time.strptime(m["time"][:19], "%Y-%m-%dT%H:%M:%S"))
                - time.timezone
                + float("0." + m["time"][20:-1])
            ]
            if m.get("type") == "match"
            else []
        ),
    },
    "OKX": {
        "time": (
            "https://www.okx.com/api/v5/public/time",
            lambda j: int(j["data"][0]["ts"]) / 1000,
        ),
        "ws": "wss://ws.okx.com:8443/ws/v5/public",
        "sub": {"op": "subscribe", "args": [{"channel": "trades", "instId": "BTC-USDT"}]},
        "ts": lambda m: [int(t["ts"]) / 1000 for t in m.get("data", [])] if "data" in m else [],
    },
    "Bybit": {
        "time": (
            "https://api.bybit.com/v5/market/time",
            lambda j: int(j["result"]["timeNano"]) / 1e9,
        ),
        "ws": "wss://stream.bybit.com/v5/public/spot",
        "sub": {"op": "subscribe", "args": ["publicTrade.BTCUSDT"]},
        "ts": lambda m: [t["T"] / 1000 for t in m.get("data", [])] if m.get("topic") else [],
    },
}


def rest(name: str, cfg: dict) -> dict:
    url, parse = cfg["time"]
    rtts, offsets = [], []
    with httpx.Client(timeout=10, headers={"User-Agent": "PrivateResearch/1.0"}) as c:
        first = time.perf_counter()
        c.get(url)
        first = time.perf_counter() - first
        for _ in range(20):
            t0w, t0 = time.time(), time.perf_counter()
            r = c.get(url)
            rtt = time.perf_counter() - t0
            server = parse(r.json())
            rtts.append(rtt)
            offsets.append(server - (t0w + rtt / 2))
    # use the offset from the fastest round trips (least asymmetric)
    best = sorted(zip(rtts, offsets, strict=True))[:5]
    return {
        "first_request_s": first,
        "median_rtt_ms": st.median(rtts) * 1000,
        "min_rtt_ms": min(rtts) * 1000,
        "clock_offset_s": st.median(o for _, o in best),
    }


async def stream(name: str, cfg: dict, offset: float, seconds: float = 60) -> dict:
    delays = []
    try:
        async with websockets.connect(cfg["ws"], open_timeout=15, max_size=2**22) as ws:
            if cfg["sub"]:
                await ws.send(json.dumps(cfg["sub"]))
            end = time.time() + seconds
            while time.time() < end:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=end - time.time())
                except TimeoutError:
                    break
                now = time.time()
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                for ts in cfg["ts"](msg):
                    delays.append((now + offset - ts) * 1000)
    except Exception as e:  # report and continue with the other exchanges
        return {"error": f"{type(e).__name__}: {e}"[:160]}
    if not delays:
        return {"trades": 0}
    delays.sort()
    return {
        "trades": len(delays),
        "median_ms": st.median(delays),
        "p10_ms": delays[len(delays) // 10],
        "p90_ms": delays[9 * len(delays) // 10],
    }


async def main() -> None:
    results = {}
    for name, cfg in EX.items():
        try:
            results[name] = {"rest": rest(name, cfg)}
        except Exception as e:
            results[name] = {"rest": {"error": f"{type(e).__name__}: {e}"[:160]}}
    tasks = {n: stream(n, c, results[n]["rest"].get("clock_offset_s", 0.0)) for n, c in EX.items()}
    for n, r in zip(tasks, await asyncio.gather(*tasks.values()), strict=True):
        results[n]["stream"] = r
    for n, r in results.items():
        print(n, json.dumps(r, default=lambda x: round(x, 3)))


asyncio.run(main())
