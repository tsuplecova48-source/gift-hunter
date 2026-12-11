import asyncio
import logging
import os

import aiohttp

import db
from parser import parse_gift_page

log = logging.getLogger("collector")

DELAY = float(os.getenv("COLLECT_DELAY", "0.6"))      # пауза между запросами, сек
MISS_LIMIT = int(os.getenv("MISS_LIMIT", "25"))       # сколько подряд пустых = конец
BATCH = int(os.getenv("COLLECT_BATCH", "150"))        # новых номеров за проход
REFRESH = int(os.getenv("REFRESH_BATCH", "60"))       # обновить старых записей за проход

MISSING = "missing"
ERROR = "error"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; GiftHunter/1.0)",
    "Accept-Language": "en",
}


async def fetch(session: aiohttp.ClientSession, name: str, num: int):
    url = f"https://t.me/nft/{name}-{num}"
    try:
        async with session.get(url) as r:
            if r.status == 429:
                wait = int(r.headers.get("Retry-After", "30"))
                log.warning("429, жду %s с", wait)
                await asyncio.sleep(wait)
                return ERROR
            if r.status == 404:
                return MISSING
            if r.status != 200:
                return ERROR
            text = await r.text()
    except Exception as e:
        log.warning("Ошибка запроса %s: %s", url, e)
        return ERROR
    data = parse_gift_page(text)
    return data if data else MISSING


async def crawl_new(session, name: str, start: int):
    n, misses, last_ok = start, 0, start - 1
    for _ in range(BATCH):
        res = await fetch(session, name, n)
        await asyncio.sleep(DELAY)
        if res == ERROR:
            break
        if res == MISSING:
            misses += 1
            if misses >= MISS_LIMIT:
                break
        else:
            misses = 0
            last_ok = n
            await db.upsert_gift(name, n, res)
        n += 1
    await db.set_next(name, last_ok + 1)
    return last_ok >= start


async def refresh_old(session):
    for name, num in await db.oldest(REFRESH):
        res = await fetch(session, name, num)
        await asyncio.sleep(DELAY)
        if isinstance(res, dict):
            await db.upsert_gift(name, num, res)


async def run():
    async with aiohttp.ClientSession(
        headers=HEADERS, timeout=aiohttp.ClientTimeout(total=20)
    ) as session:
        while True:
            try:
                found = False
                for name, nxt in await db.get_tracked():
                    found |= await crawl_new(session, name, nxt)
                await refresh_old(session)
                await asyncio.sleep(5 if found else 120)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Сбой цикла сборщика")
                await asyncio.sleep(30)
