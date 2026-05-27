# Hypixel SkyBlock Craft Flipper

A fast command-line tool that scans the Hypixel SkyBlock **Auction House** and **Bazaar**, prices every craftable item using its recipe, and prints a ranked list of the most profitable craft-and-resell flips.

Full scan completes in roughly **5–7 seconds** on a normal connection.

```
                   Top 10 Craft Flips  (sorted by profit)
┌────┬────────────────────────┬──────────┬─────┬─────────┬────────┬────────┐
│  # │ Item                   │ Sell BIN │ Lst │   Craft │ Profit │ Margin │
├────┼────────────────────────┼──────────┼─────┼─────────┼────────┼────────┤
│  1 │ Astraea                │  555.56M │   7 │ 482.12M │ 59.54M │    12% │
│  2 │ Hyperion               │  550.00M │ 125 │ 493.36M │ 42.89M │     9% │
│  3 │ Sting                  │  200.00M │  21 │ 160.51M │ 34.49M │    21% │
│  4 │ Fungal Tip Jar         │   59.00M │   4 │  29.86M │ 27.96M │    94% │
│  5 │ Relic of Coins         │  235.90M │  10 │ 206.04M │ 23.97M │    12% │
│  6 │ Valkyrie               │  525.00M │   7 │ 487.93M │ 23.94M │     5% │
│  7 │ Treasure Artifact      │   79.50M │   9 │  57.60M │ 20.31M │    35% │
│  8 │ Kuudra's Lung          │  119.00M │   3 │  95.89M │ 20.13M │    21% │
│  9 │ Terminator             │  486.00M │  44 │ 454.36M │ 19.49M │     4% │
│ 10 │ The Primordial         │  294.99M │  20 │ 268.30M │ 19.32M │     7% │
└────┴────────────────────────┴──────────┴─────┴─────────┴────────┴────────┘
```

## How it works

For every item in the [NotEnoughUpdates recipe repo](https://github.com/NotEnoughUpdates/NotEnoughUpdates-REPO), the tool:

1. **Fetches the sell price** — lowest BIN on the Auction House.
2. **Prices every ingredient** as the cheapest of:
   - instant-buy on the Bazaar,
   - lowest BIN on the Auction House,
   - **crafting it from its own recipe** (recursive, with memoization).
3. **Applies AH listing tax** (1% / 2% / 2.5% brackets) to the sell price.
4. **Ranks** the result by absolute profit or margin.

Because step 2 is recursive, the tool naturally figures out that, say, a Necron Blade should be priced from its own components if those are cheaper than buying the assembled blade — and so on, all the way down to raw Diamond on the Bazaar.

### Architecture

| File | Responsibility |
|---|---|
| `main.py` | CLI, output formatting |
| `api.py` | Async fetch of all AH pages + Bazaar |
| `nbt_fast.py` | Byte-scan NBT parser that extracts each auction's SkyBlock item ID directly from `item_bytes` (no NBT library — ~100× faster) |
| `recipes.py` | Downloads & parses the NotEnoughUpdates recipe archive |
| `engine.py` | Recursive memoized cost calculator + profit ranking |
| `requirements.txt` | `aiohttp`, `rich` |

## Requirements

- **Python 3.10+** (tested on 3.12)
- Internet connection

No Hypixel API key required — the `/v2/skyblock/auctions` and `/v2/skyblock/bazaar` endpoints are public.

## Install

```bash
git clone https://github.com/<your-user>/AuctionHouseBazaarCrafter.git
cd AuctionHouseBazaarCrafter
pip install -r requirements.txt
```

On first run the tool will download the NotEnoughUpdates recipe archive (~50 MB) into `data/neu_repo.zip`. Subsequent runs reuse it. Delete that file to refresh recipes.

## Usage

```bash
python main.py
```

That uses sensible defaults (top 30, min profit 100k, min 2 listings). A few useful filter combinations:

```bash
# Big profits only, healthy liquidity
python main.py --min-profit 5000000 --min-listings 5

# Best return on capital (sorted by margin %)
python main.py --sort margin --min-margin 0.20 --min-listings 5

# Budget-constrained — only flips you can afford
python main.py --max-cost 50000000

# Full ingredient breakdown for one item
python main.py --item HYPERION
```

### All flags

| Flag | Default | Description |
|---|---|---|
| `--top N` | 30 | Number of rows to display |
| `--min-profit N` | 100,000 | Minimum profit per craft (coins) |
| `--min-margin F` | 0 | Minimum profit margin (0.20 = 20%) |
| `--max-cost N` | 0 (none) | Maximum craft cost (coins) |
| `--min-listings N` | 2 | Require ≥ N BIN listings (filters out manipulation prices) |
| `--sort` | profit | `profit` or `margin` |
| `--item ID` | — | Print full ingredient breakdown for one internal ID |
| `--cache DIR` | `data` | Where to cache the NEU archive |

### Windows / PowerShell note

SkyBlock item names contain unicode glyphs (⚚, ✪, etc.). If your terminal is on the legacy cp1252 code page, set this once per session so they render:

```powershell
$env:PYTHONIOENCODING="utf-8"
```

## Understanding the output

| Column | Meaning |
|---|---|
| `Sell BIN` | Current lowest BIN on the Auction House |
| `Lst` | How many BIN listings exist — your safety check against manipulation |
| `Craft` | Cheapest way to produce one unit (Bazaar / AH / sub-craft) |
| `Profit` | `Sell BIN × (1 − AH tax) − Craft` |
| `Margin` | `Profit / Craft` |

`Lst` matters a lot. A flip showing `Lst: 2` and a huge profit usually means one or two players have parked outlier prices; relisting at the "lowest BIN" will just get instantly undercut. Filter with `--min-listings 5` or higher when you want a list you can actually execute on.

## Limitations and caveats

- **AH tax brackets are approximate.** Hypixel adjusts these occasionally; tune `ah_sale_tax_rate` in `engine.py` if needed.
- **Vanilla damage variants** (e.g. coloured wool) get their damage byte stripped during recipe parsing, so a handful of niche recipes are skipped rather than mispriced.
- **Lowest BIN sniping is competitive.** This tool tells you which crafts have margin *right now*; whether you can fill the order before someone undercuts you is a separate problem.
- **No volume model.** A 1000% margin on a thinly-traded item is not the same as a 30% margin on a Hyperion. Cross-reference `Lst` and consider bazaar volume (`buy_summary` / `sell_summary` lengths) for materials.
- **Recipes can be wrong or outdated.** The NEU repo is community-maintained. If a profit looks suspiciously good, verify the recipe in-game before committing capital.

## Disclaimer

This tool is provided for educational and personal use. It only reads from Hypixel's public API — no automation, botting, or game interaction. Use the information it produces at your own risk.

## License

MIT.
