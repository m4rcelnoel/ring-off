import asyncio, json, sys, websockets
async def main(src, origin=None):
    hdrs = {"Origin": origin} if origin else {}
    async with websockets.connect(f"ws://127.0.0.1:28080/ws/video?src={src}", additional_headers=hdrs) as ws:
        await ws.send(json.dumps({"type": "mse", "value": "avc1.640029"}))
        try:
            for _ in range(3):
                print("recv:", str(await asyncio.wait_for(ws.recv(), 8))[:150])
        except Exception as e: print("end:", type(e).__name__)
asyncio.run(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
