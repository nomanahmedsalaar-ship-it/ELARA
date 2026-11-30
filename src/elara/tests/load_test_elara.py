import asyncio
import aiohttp
import psutil
import json
import time
from pathlib import Path

BASE_URL = "http://127.0.0.1:8000"
USER = "admin"
PWD = "admin"

# Helper to create auth token via login
async def get_token(session: aiohttp.ClientSession) -> str:
    async with session.post(f"{BASE_URL}/v1/auth/login", json={"username": USER, "password": PWD}) as r:
        data = await r.json()
        return data["access_token"]

async def post(endpoint, payload, token, session):
    headers = {"Authorization": f"Bearer {token}"}
    async with session.post(f"{BASE_URL}{endpoint}", json=payload, headers=headers) as r:
        return r.status, await r.text()

async def test_chat(token, session):
    # 50 concurrent chat POSTs
    payload = {"message": "test chat"}
    tasks = [post("/chat", payload, token, session) for _ in range(50)]
    return await asyncio.gather(*tasks)

async def test_cell_start(token, session, cell_id="1234"):
    tasks = [post(f"/v1/cells/{cell_id}/start", {}, token, session) for _ in range(20)]
    return await asyncio.gather(*tasks)

async def test_memory_write(token, session):
    payload = {"content": "sample memory", "category": "test"}
    tasks = [post("/v1/memory/write", payload, token, session) for _ in range(10)]
    return await asyncio.gather(*tasks)

async def test_pool_exhaustion(token, session):
    # 100 rapid sequential requests
    start = time.time()
    tasks = [post("/chat", {"message": f"msg {i}"}, token, session) for i in range(100)]
    results = await asyncio.gather(*tasks)
    duration = time.time()-start
    return results, duration

async def test_race_condition(token, session, key="race-key"):
    payload = {"content": "race value", "key": key}
    tasks = [post("/v1/memory/write", payload, token, session) for _ in range(10)]
    results = await asyncio.gather(*tasks)
    # read back
    async with session.get(f"{BASE_URL}/v1/memory/read?key={key}", headers={"Authorization": f"Bearer {token}"}) as r:
        read = await r.json()
    return results, read

async def sustained_load(token, session, duration=300):
    end = time.time()+duration
    stats = {}
    while time.time()<end:
        await test_chat(token, session)
        await asyncio.sleep(0.1)
    return stats

async def main():
    process = psutil.Process()
    start_cpu = process.cpu_percent()
    start_mem = process.memory_info().rss

    async with aiohttp.ClientSession() as session:
        token = await get_token(session)
        results = {
            "chat": await test_chat(token, session),
            "cell_start": await test_cell_start(token, session),
            "memory_write": await test_memory_write(token, session),
            "pool_exhaustion": await test_pool_exhaustion(token, session),
            "race": await test_race_condition(token, session),
        }

    end_cpu = process.cpu_percent()
    end_mem = process.memory_info().rss
    report = {
        "start_cpu_pct": start_cpu,
        "end_cpu_pct": end_cpu,
        "start_mem": start_mem,
        "end_mem": end_mem,
        "results": results,
    }
    Path("/home/salaar/ELARA/results").mkdir(parents=True, exist_ok=True)
    with open("/home/salaar/ELARA/results/load_test_elara_report.json", "w") as f:
        json.dump(report, f, indent=2)
    print("Report written to /home/salaar/ELARA/results/load_test_elara_report.json")

if __name__ == "__main__":
    asyncio.run(main())
