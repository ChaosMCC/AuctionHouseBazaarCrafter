"""Async clients for the Hypixel SkyBlock Auction House and Bazaar."""

import asyncio

import aiohttp

from nbt_fast import extract_item_id

AH_URL = "https://api.hypixel.net/v2/skyblock/auctions"
BAZAAR_URL = "https://api.hypixel.net/v2/skyblock/bazaar"


async def _fetch_json(session, url, params=None, retries=3):
    last_err = None
    for attempt in range(retries):
        try:
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                resp.raise_for_status()
                return await resp.json()
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            last_err = e
            await asyncio.sleep(0.5 * (attempt + 1))
    raise last_err


async def fetch_bazaar(session):
    """Return {product_id: product_data} from the Bazaar."""
    data = await _fetch_json(session, BAZAAR_URL)
    return data.get("products", {})


def _process_page(auctions):
    """Reduce one page of auctions to {item_id: [lowest_bin, count]}."""
    out = {}
    for auc in auctions:
        if not auc.get("bin"):
            continue
        price = auc.get("starting_bid", 0)
        if price <= 0:
            continue
        item_bytes = auc.get("item_bytes")
        if isinstance(item_bytes, dict):
            item_bytes = item_bytes.get("data", "")
        if not item_bytes:
            continue
        item_id = extract_item_id(item_bytes)
        if not item_id:
            continue
        cur = out.get(item_id)
        if cur is None:
            out[item_id] = [price, 1]
        else:
            cur[1] += 1
            if price < cur[0]:
                cur[0] = price
    return out


def _merge(dst, src):
    for k, v in src.items():
        cur = dst.get(k)
        if cur is None:
            dst[k] = v
        else:
            cur[1] += v[1]
            if v[0] < cur[0]:
                cur[0] = v[0]


async def fetch_auctions(session, max_concurrency=20, progress=None):
    """Fetch every AH page and return {item_id: [lowest_bin, listing_count]}."""
    first = await _fetch_json(session, AH_URL, {"page": 0})
    total = first.get("totalPages", 1)
    loop = asyncio.get_event_loop()
    lowest = await loop.run_in_executor(None, _process_page, first.get("auctions", []))
    if progress:
        progress(1, total)

    sem = asyncio.Semaphore(max_concurrency)

    async def fetch_one(p):
        async with sem:
            page = await _fetch_json(session, AH_URL, {"page": p})
            return await loop.run_in_executor(None, _process_page, page.get("auctions", []))

    tasks = [asyncio.create_task(fetch_one(p)) for p in range(1, total)]
    done = 1
    for coro in asyncio.as_completed(tasks):
        page_lowest = await coro
        _merge(lowest, page_lowest)
        done += 1
        if progress:
            progress(done, total)
    return lowest
