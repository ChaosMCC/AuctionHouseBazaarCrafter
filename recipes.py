"""Load SkyBlock crafting recipes from the NotEnoughUpdates-REPO.

We download the repo archive once (~50MB) and parse `items/*.json`. Each file
contains either an `recipe` dict (grid slots A1..C3) or a `recipes` list of
typed recipes (we use the first `crafting` entry).
"""

import json
import os
import urllib.request
import zipfile

NEU_ZIP_URL = "https://github.com/NotEnoughUpdates/NotEnoughUpdates-REPO/archive/refs/heads/master.zip"
GRID_SLOTS = [f"{r}{c}" for r in "ABC" for c in "123"]


def _parse_ingredient(token):
    """Parse 'ID:count' / 'ID-damage:count' / 'ID' -> (id, count)."""
    if not token:
        return "", 0
    if ":" in token:
        id_part, count_part = token.rsplit(":", 1)
        try:
            count = int(count_part)
        except ValueError:
            id_part, count = token, 1
    else:
        id_part, count = token, 1
    if "-" in id_part:
        # NEU encodes vanilla damage variants as "ID-N". For pricing, strip it;
        # we'll look up the base ID on bazaar/AH (most SkyBlock recipes use
        # damage 0, and exotic vanilla variants typically aren't priced).
        id_part = id_part.split("-", 1)[0]
    return id_part, count


def _extract_grid(grid_dict):
    out = {}
    for slot in GRID_SLOTS:
        val = grid_dict.get(slot)
        if not val or not isinstance(val, str):
            continue
        ing_id, count = _parse_ingredient(val)
        if not ing_id or count <= 0:
            continue
        out[ing_id] = out.get(ing_id, 0) + count
    return out


def _get_count(d, default=1):
    raw = d.get("count", default)
    try:
        return max(int(raw), 1)
    except (TypeError, ValueError):
        return default


def _ensure_archive(cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    zip_path = os.path.join(cache_dir, "neu_repo.zip")
    if not os.path.exists(zip_path):
        print("Downloading NotEnoughUpdates recipe archive (one-time, ~50MB)...")
        with urllib.request.urlopen(NEU_ZIP_URL) as r:
            data = r.read()
        with open(zip_path, "wb") as f:
            f.write(data)
    return zip_path


def load_recipes(cache_dir="data"):
    """Return {internal_name: {ingredients, output_count, displayname}}."""
    zip_path = _ensure_archive(cache_dir)
    recipes = {}
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            if "/items/" not in name or not name.endswith(".json"):
                continue
            with z.open(name) as f:
                try:
                    item = json.load(f)
                except Exception:
                    continue

            internal = item.get("internalname")
            if not internal:
                continue

            ingredients = {}
            output_count = 1

            grid_dict = item.get("recipe")
            if isinstance(grid_dict, dict):
                ingredients = _extract_grid(grid_dict)
                output_count = _get_count(grid_dict, 1)

            if not ingredients:
                recipe_list = item.get("recipes")
                if isinstance(recipe_list, list):
                    for r in recipe_list:
                        if not isinstance(r, dict):
                            continue
                        rtype = r.get("type", "crafting")
                        if rtype not in ("crafting", None):
                            continue
                        ingredients = _extract_grid(r)
                        if ingredients:
                            output_count = _get_count(r, 1)
                            break

            if not ingredients:
                continue

            recipes[internal] = {
                "ingredients": ingredients,
                "output_count": output_count,
                "displayname": item.get("displayname", internal),
            }
    return recipes
