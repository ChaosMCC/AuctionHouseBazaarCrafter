"""Hypixel SkyBlock Craft Flipper.

Pulls live Auction House + Bazaar data, prices every craftable item using
recursive recipe expansion (NotEnoughUpdates recipes), and prints the most
profitable craft-and-resell flips.
"""

import argparse
import asyncio
import re
import sys
import time

import aiohttp
from rich.console import Console
from rich.table import Table

# SkyBlock item names contain unicode glyphs (e.g. ⚚). Force UTF-8 so the
# Windows default code page (cp1252) doesn't crash rendering.
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

from api import fetch_auctions, fetch_bazaar
from engine import compute_flips
from recipes import load_recipes

console = Console()

_COLOR_CODE = re.compile(r"§.")


def strip_color(s):
    return _COLOR_CODE.sub("", s or "")


def fmt_coins(n):
    n = float(n)
    sign = "-" if n < 0 else ""
    n = abs(n)
    if n >= 1_000_000_000:
        return f"{sign}{n/1_000_000_000:.2f}B"
    if n >= 1_000_000:
        return f"{sign}{n/1_000_000:.2f}M"
    if n >= 1_000:
        return f"{sign}{n/1_000:.1f}k"
    return f"{sign}{n:,.0f}"


async def run(args):
    t0 = time.time()

    console.print("[cyan]Loading NEU recipes...[/]")
    recipes = load_recipes(cache_dir=args.cache)
    console.print(f"  [dim]{len(recipes)} recipes loaded in {time.time()-t0:.1f}s[/]")

    t1 = time.time()
    console.print("[cyan]Fetching Bazaar + Auction House...[/]")

    last_pct = [-1]
    def progress(done, total):
        pct = int(done * 100 / total)
        if pct != last_pct[0] and pct % 5 == 0:
            last_pct[0] = pct
            sys.stdout.write(f"\r  AH pages: {done}/{total} ({pct}%)   ")
            sys.stdout.flush()

    timeout = aiohttp.ClientTimeout(total=60)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        bazaar_task = asyncio.create_task(fetch_bazaar(session))
        auctions_task = asyncio.create_task(fetch_auctions(session, progress=progress))
        bazaar = await bazaar_task
        auctions = await auctions_task
    sys.stdout.write("\r" + " " * 60 + "\r")
    console.print(f"  [dim]Bazaar: {len(bazaar)} products | AH: {len(auctions)} unique items in {time.time()-t1:.1f}s[/]")

    t2 = time.time()
    console.print("[cyan]Pricing recipes...[/]")
    flips = compute_flips(recipes, bazaar, auctions)
    console.print(f"  [dim]{len(flips)} priced in {time.time()-t2:.1f}s[/]")

    rows = [f for f in flips if f["profit"] >= args.min_profit]
    if args.max_cost > 0:
        rows = [f for f in rows if f["craft_cost"] <= args.max_cost]
    if args.min_margin > 0:
        rows = [f for f in rows if f["margin"] >= args.min_margin]
    if args.min_listings > 0:
        rows = [f for f in rows if f["listings"] >= args.min_listings]

    rows.sort(key=lambda x: x["margin" if args.sort == "margin" else "profit"], reverse=True)

    if args.item:
        match = next((x for x in flips if x["id"].upper() == args.item.upper()), None)
        if not match:
            console.print(f"[red]No flip data for item '{args.item}'.[/]")
            return
        _print_breakdown(match)
        return

    title = f"Top {min(args.top, len(rows))} Craft Flips  (sorted by {args.sort})"
    table = Table(title=title, header_style="bold magenta", show_lines=False)
    table.add_column("#", justify="right", style="dim")
    table.add_column("Item", overflow="fold")
    table.add_column("Sell BIN", justify="right")
    table.add_column("Lst", justify="right", style="dim")
    table.add_column("Craft", justify="right")
    table.add_column("Profit", justify="right", style="bold green")
    table.add_column("Margin", justify="right", style="green")

    for i, f in enumerate(rows[: args.top], 1):
        table.add_row(
            str(i),
            strip_color(f["name"]),
            fmt_coins(f["sell_price"]),
            str(f["listings"]),
            fmt_coins(f["craft_cost"]),
            fmt_coins(f["profit"]),
            f"{f['margin']*100:.0f}%",
        )

    console.print(table)
    console.print(
        f"[dim]Filters: min-profit={fmt_coins(args.min_profit)} "
        f"min-margin={args.min_margin*100:.0f}% "
        f"max-cost={'none' if args.max_cost == 0 else fmt_coins(args.max_cost)} "
        f"min-listings={args.min_listings}[/]"
    )
    console.print(f"[dim]Total runtime: {time.time()-t0:.1f}s[/]")
    console.print(
        "[dim]Tip: pass --item <INTERNAL_ID> for the full ingredient breakdown.[/]"
    )


def _print_breakdown(f):
    console.print(f"\n[bold]{strip_color(f['name'])}[/]  ([dim]{f['id']}[/])")
    console.print(f"  Sell (lowest BIN): {fmt_coins(f['sell_price'])}  | listings: {f['listings']}")
    console.print(f"  Net sale (after AH tax): {fmt_coins(f['net_sale'])}")
    console.print(f"  Craft cost: {fmt_coins(f['craft_cost'])}  | output count: {f['output_count']}")
    console.print(f"  Profit: [bold green]{fmt_coins(f['profit'])}[/]  | margin: {f['margin']*100:.1f}%")

    bt = Table(title="Ingredients", show_lines=False, header_style="cyan")
    bt.add_column("Ingredient")
    bt.add_column("Qty", justify="right")
    bt.add_column("Unit", justify="right")
    bt.add_column("Subtotal", justify="right")
    for ing_id, qty, unit, sub in f["breakdown"]:
        bt.add_row(ing_id, str(qty), fmt_coins(unit), fmt_coins(sub))
    console.print(bt)


def main():
    p = argparse.ArgumentParser(description="Hypixel SkyBlock Craft Flipper")
    p.add_argument("--top", type=int, default=30, help="Show top N flips (default 30)")
    p.add_argument("--min-profit", type=int, default=100_000, help="Min profit per craft (default 100k)")
    p.add_argument("--min-margin", type=float, default=0.0, help="Min profit margin, 0.10 = 10%% (default 0)")
    p.add_argument("--max-cost", type=int, default=0, help="Max craft cost (0 = unlimited)")
    p.add_argument("--min-listings", type=int, default=2, help="Min AH listings to trust the sell price (default 2)")
    p.add_argument("--sort", choices=["profit", "margin"], default="profit", help="Sort key")
    p.add_argument("--cache", default="data", help="Cache directory for the NEU archive")
    p.add_argument("--item", default=None, help="Print full breakdown for a specific INTERNAL_ID")
    args = p.parse_args()

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
