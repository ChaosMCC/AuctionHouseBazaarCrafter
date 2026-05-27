"""Cost calculation and flip ranking.

The unit cost of any item is the minimum of:
  - instant-buy on Bazaar (if listed)
  - lowest BIN on the Auction House (if listed)
  - crafting it from its own recipe (recursive, with memoization)

Recursion is bounded by `max_depth` and a `visited` set to avoid cycles, so
even tangled recipe graphs terminate quickly.
"""

# AH listing tax brackets (claim fee on sale).
def ah_sale_tax_rate(price):
    if price < 10_000_000:
        return 0.01
    if price < 100_000_000:
        return 0.02
    return 0.025


def ah_net_sale(price):
    return price * (1.0 - ah_sale_tax_rate(price))


def _bazaar_instant_buy(bazaar, item_id):
    p = bazaar.get(item_id)
    if not p:
        return None
    qs = p.get("quick_status", {})
    bp = qs.get("buyPrice", 0)
    if bp and bp > 0:
        return float(bp)
    sells = p.get("sell_summary", [])
    if sells:
        v = sells[0].get("pricePerUnit", 0)
        return float(v) if v else None
    return None


def _ah_lowest(auctions, item_id):
    cur = auctions.get(item_id)
    if not cur:
        return None
    return float(cur[0])


def _direct_cost(item_id, bazaar, auctions):
    cands = []
    bz = _bazaar_instant_buy(bazaar, item_id)
    if bz and bz > 0:
        cands.append(bz)
    ah = _ah_lowest(auctions, item_id)
    if ah and ah > 0:
        cands.append(ah)
    return min(cands) if cands else None


def best_unit_cost(item_id, recipes, bazaar, auctions, memo, visited=frozenset(), max_depth=6):
    if item_id in memo:
        return memo[item_id]
    if item_id in visited or len(visited) >= max_depth:
        cost = _direct_cost(item_id, bazaar, auctions)
        memo[item_id] = cost
        return cost

    direct = _direct_cost(item_id, bazaar, auctions)

    crafted = None
    info = recipes.get(item_id)
    if info:
        new_visited = visited | {item_id}
        total = 0.0
        ok = True
        for ing_id, qty in info["ingredients"].items():
            u = best_unit_cost(ing_id, recipes, bazaar, auctions, memo, new_visited, max_depth)
            if u is None or u <= 0:
                ok = False
                break
            total += u * qty
        if ok:
            crafted = total / max(info["output_count"], 1)

    options = [c for c in (direct, crafted) if c is not None and c > 0]
    result = min(options) if options else None
    memo[item_id] = result
    return result


def compute_flips(recipes, bazaar, auctions):
    """Return a list of flip dicts for every recipe with a sellable output."""
    memo = {}
    flips = []
    for internal, info in recipes.items():
        sell_entry = auctions.get(internal)
        if not sell_entry:
            continue
        sell_price = float(sell_entry[0])
        listings = int(sell_entry[1])

        # Craft cost: for ingredients, use the cheapest acquire path (which may
        # itself be a sub-craft). For the OUTPUT item we don't recurse — we're
        # selling it, not acquiring it.
        total_ing_cost = 0.0
        breakdown = []
        ok = True
        for ing_id, qty in info["ingredients"].items():
            unit = best_unit_cost(ing_id, recipes, bazaar, auctions, memo)
            if unit is None:
                ok = False
                break
            total_ing_cost += unit * qty
            breakdown.append((ing_id, qty, unit, unit * qty))
        if not ok:
            continue

        craft_cost = total_ing_cost / max(info["output_count"], 1)
        net_sale = ah_net_sale(sell_price)
        profit = net_sale - craft_cost
        margin = (profit / craft_cost) if craft_cost > 0 else 0.0

        flips.append({
            "id": internal,
            "name": info["displayname"],
            "sell_price": sell_price,
            "listings": listings,
            "output_count": info["output_count"],
            "craft_cost": craft_cost,
            "net_sale": net_sale,
            "profit": profit,
            "margin": margin,
            "breakdown": breakdown,
        })
    return flips
