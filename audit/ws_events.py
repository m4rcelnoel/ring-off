import asyncio, sys, websockets
async def main(origin, cookie=None):
    h = {"Origin": origin}
    if cookie: h["Cookie"] = cookie
    try:
        async with websockets.connect("ws://127.0.0.1:28080/ws/events", additional_headers=h) as ws:
            print("connected, first msg:", (await asyncio.wait_for(ws.recv(), 5))[:80])
    except Exception as e: print("rejected:", e)
asyncio.run(main(*sys.argv[1:]))
