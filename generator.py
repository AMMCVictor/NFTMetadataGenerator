#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
NFT Metadata Generator

- Treats each first-level subfolder as a trait type (e.g., `Background/`, `Faces/`).
- Treats each file inside a trait folder as a trait value.
- Produces metadata JSON files for a collection.

Outputs will be written to `output/metadata/{tokenId}.json`.

This script DOES NOT composite images; it only generates metadata JSONs.
"""

import os
import json
import random
import hashlib
from pathlib import Path
from typing import Dict, List, Tuple
from collections import defaultdict

# -------------- Utilities --------------

def slug_to_title(slug: str) -> str:
    """Convert filename slug to a human-readable Title Case string.
    Examples: "eye-in-flames" -> "Eye In Flames", "o-o" -> "O O""" 
    name = os.path.splitext(slug)[0]
    # replace common separators
    for sep in ["_", "-", "."]:
        name = name.replace(sep, " ")
    # collapse spaces
    name = " ".join(name.split())
    # special cases where uppercase or symbols should be preserved
    # Keep short tokens as-is (e.g., "XD", "OwO")
    tokens = name.split(" ")
    def fix_token(tok: str) -> str:
        if len(tok) <= 3 and not tok.isalpha():
            return tok
        # preserve common internet slang case
        if tok.upper() in {"XD", "X-X", "OwO", "O-O", "O.O", "O_O"}:
            return tok.upper()
        return tok.capitalize()
    titled = " ".join(fix_token(t) for t in tokens)
    return titled

# Very small built-in PT->EN mapping for common words we spotted
PT_EN_MAP = {
    "katana": "Katana",
    "guitarra": "Guitar",
    "asa": "Wing",
    "anjo": "Angel",
    "morcego": "Bat",
    "noite": "Night",
    "tarde": "Afternoon",
    "deserto": "Desert",
    "cigarro": "Cigarette",
    "bota": "Boot",
    "nariz": "Nose",
    "escorrendo": "Runny",
    "assustado": "Scared",
    "limitacao": "Limitation",
    "pidão": "Beggar",
    "pidao": "Beggar",
}

# Optional trait presence probabilities (chance the trait appears)
# Increased presence to make higher rarities more attainable overall
OPTIONAL_PRESENCE: Dict[str, float] = {
    "back": 0.5,         # 50% present, 50% omitted
    "accessories": 0.4,  # reduce Accessories presence (40% present)
}

# Trait importance weights for rarity score contribution (0..1+)
# Requirement: Skins contributes the most, followed by Background, Back, Accessories (least among these four)
TRAIT_SCORE_WEIGHTS: Dict[str, float] = {
    "Skins": 1.00,
    "Background": 0.80,
    "Back": 0.60,
    "Accessories": 0.40,
    "Outfit": 0.30,
    "Faces": 0.30,
    "Head": 0.30,
}

def to_english_human(value: str) -> str:
    """Attempt to convert slugs (possibly Portuguese) to English-friendly titles.
    - Applies a tiny PT->EN map to single tokens when it matches.
    - Otherwise falls back to Title Case from the slug.
    """
    base = os.path.splitext(value)[0]
    # If there are hyphens/underscores, translate token by token
    tokens = [t for t in base.replace("_", "-").split("-") if t]
    translated: List[str] = []
    for t in tokens:
        lower = t.lower()
        if lower in PT_EN_MAP:
            translated.append(PT_EN_MAP[lower])
        else:
            translated.append(slug_to_title(t))
    human = " ".join(translated)
    # Clean double spaces
    human = " ".join(human.split())
    return human

# -------------- Core --------------

def read_config(config_path: Path) -> Dict:
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    return cfg


def scan_traits(root: Path, excludes: List[str]) -> Dict[str, List[str]]:
    """Scan first-level subfolders as traits and list file names inside as values.
    Returns a dict: { trait_type: [value_filename, ...] }
    """
    traits: Dict[str, List[str]] = {}
    for entry in root.iterdir():
        if entry.is_dir() and entry.name not in excludes and not entry.name.startswith("."):
            files = [f.name for f in entry.iterdir() if f.is_file() and not f.name.startswith(".")]
            if files:
                traits[entry.name] = sorted(files)
    return traits


def combinations_random(traits: Dict[str, List[str]], size: int, seed: int, no_duplicates: bool, forced: List[Dict[str, str]] = None) -> List[Dict[str, str]]:
    """Generate random combinations of trait values using rarity weights.
    Returns a list of dicts with extra metadata:
      [{
         'combo': {trait_type: value_filename, ...},
         'probs': {trait_type: selection_probability_float},
         'tiers': {trait_type: optional_tier_string}
       }, ...]
    Deduplicate by hashing the ordered tuple of chosen files when no_duplicates is True.
    """
    rng = random.Random(seed)
    trait_types = sorted(traits.keys())
    seen = set()
    result: List[Dict[str, Dict[str, str]]] = []
    attempts = 0
    max_attempts = size * 200  # allow more attempts when weighting is skewed

    # Seed with forced combos first (compute tiers similarly)
    if forced:
        for fcombo in forced:
            combo: Dict[str, str] = {}
            probs: Dict[str, float] = {}
            tiers: Dict[str, str] = {}
            for t in trait_types:
                if t in fcombo:
                    choice = fcombo[t]
                    combo[t] = choice
                    # derive tier label
                    weights_map, tier_map = weights_for_trait(t, traits[t])
                    tier = tier_map.get(choice)
                    if tier:
                        tiers[t] = tier
                    probs[t] = 0.0
                else:
                    # apply same optional omission and weighted selection for unfixed traits
                    t_lower = t.lower()
                    if t_lower in {"back", "accessories"}:
                        presence = OPTIONAL_PRESENCE.get(t_lower, 0.5)
                        if rng.random() > presence:
                            continue
                        continue
                    values = traits[t]
                    weights_map, tier_map = weights_for_trait(t, values)
                    weights = [weights_map[v] for v in values]
                    total_w = sum(weights) if weights else 0.0
                    if total_w <= 0:
                        choice = values[0]
                        prob = 1.0 / len(values) if values else 0.0
                    else:
                        cum = []
                        c = 0.0
                        for w in weights:
                            c += w
                            cum.append(c)
                        r = rng.random() * total_w
                        idx = 0
                        for i, cv in enumerate(cum):
                            if r <= cv:
                                idx = i
                                break
                        choice = values[idx]
                        prob = (weights[idx] / total_w) if total_w > 0 else 0.0
                    combo[t] = choice
                    probs[t] = prob
                    tier = tier_map.get(choice)
                    if tier:
                        tiers[t] = tier
            if no_duplicates:
                sig = tuple(combo.get(t, "(none)") for t in trait_types)
                digest = hashlib.sha256("|".join(sig).encode("utf-8")).hexdigest()
                if digest in seen:
                    continue
                seen.add(digest)
            result.append({"combo": combo, "probs": probs, "tiers": tiers})

    while len(result) < size and attempts < max_attempts:
        attempts += 1
        combo: Dict[str, str] = {}
        probs: Dict[str, float] = {}
        tiers: Dict[str, str] = {}
        # choose each trait value according to weights
        for t in trait_types:
            # Optional traits: Back and Accessories have 50% chance to be omitted
            t_lower = t.lower()
            if t_lower in {"back", "accessories"}:
                presence = OPTIONAL_PRESENCE.get(t_lower, 0.5)
                # include only with given presence probability
                if rng.random() > presence:
                    continue
            values = traits[t]
            weights_map, tier_map = weights_for_trait(t, values)
            weights = [weights_map[v] for v in values]
            total_w = sum(weights) if weights else 0.0
            # fallback to uniform if weights are invalid
            if total_w <= 0:
                choice = rng.choice(values)
                prob = 1.0 / len(values) if values else 0.0
            else:
                # emulate random.choices with our rng for reproducibility
                # build cumulative distribution
                cum = []
                c = 0.0
                for w in weights:
                    c += w
                    cum.append(c)
                r = rng.random() * total_w
                idx = 0
                for i, cv in enumerate(cum):
                    if r <= cv:
                        idx = i
                        break
                choice = values[idx]
                prob = (weights[idx] / total_w) if total_w > 0 else 0.0
            combo[t] = choice
            probs[t] = prob
            if t in tier_map or tier_map.get(choice):
                tier = tier_map.get(choice)
                if tier:
                    tiers[t] = tier
        if no_duplicates:
            # Use '(none)' placeholder for omitted optional traits
            sig = tuple(combo.get(t, "(none)") for t in trait_types)
            digest = hashlib.sha256("|".join(sig).encode("utf-8")).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
        result.append({"combo": combo, "probs": probs, "tiers": tiers})
    if len(result) < size:
        print(f"Warning: Only generated {len(result)} unique combinations out of requested {size}. Trait space may be too small or weighting is very restrictive.")
    return result

def weights_for_trait(trait_type: str, values: List[str]) -> Tuple[Dict[str, float], Dict[str, str]]:
    """Return selection weights for each value of a trait and optional rarity tier labels.
    Special handling for 'Skins' as requested:
      - Glitch: Ultra Rare (very low weight)
      - Rainbow: Super Rare (low weight)
      - Retro, Golden, Diamond: Rare (medium-low weight)
      - Green: Most Common (high weight)
      - Others: Uncommon (normal weight)
    """
    weights: Dict[str, float] = {}
    tiers: Dict[str, str] = {}
    if trait_type.lower() == "skins":
        for v in values:
            stem = os.path.splitext(v)[0].lower()
            # classification by keyword
            if "glitch" in stem:
                weights[v] = 0.08  # Ultra Rare: very low weight
                tiers[v] = "Ultra Rare"
            elif "rainbow" in stem:
                weights[v] = 0.2   # Super Rare (skins)
                tiers[v] = "Super Rare"
            elif any(k in stem for k in ["retro", "gold", "golden", "diamond", "diamante"]):
                weights[v] = 0.5   # Rare (skins)
                tiers[v] = "Rare"
            elif any(k in stem for k in ["green", "verde"]):
                weights[v] = 2.0   # reduce dominance of Green
                tiers[v] = "Common"
            else:
                weights[v] = 1.0   # Uncommon baseline
                tiers[v] = "Uncommon"
    elif trait_type.lower() == "outfit":
        for v in values:
            stem = os.path.splitext(v)[0].lower()
            # Super Rare outfits: vampire, wizard, king, and painter (as requested)
            if any(k in stem for k in ["outfit-vampire", "outfit-wizard", "outfit-king", "vampire", "wizard", "king"]):
                weights[v] = 0.15  # Outfit Super Rare: rarer than Outfit Rare
                tiers[v] = "Super Rare"
            elif "painter" in stem:
                weights[v] = 0.2   # Outfit SR but slightly easier than other SR
                tiers[v] = "Super Rare"
            elif "outfit-clown" in stem or "clown" in stem:
                weights[v] = 0.8   # Outfit Rare: more frequent than SR, rarer than common
                tiers[v] = "Rare"
            else:
                weights[v] = 1.0
                tiers[v] = "Common"
    elif trait_type.lower() == "head":
        for v in values:
            stem = os.path.splitext(v)[0].lower()
            # Rare heads set, but slightly easier overall
            rare_heads = {"crown", "wizard-hat", "beanie-pumpkin", "halo", "eureka", "pirate-hat"}
            if any(k in stem for k in rare_heads):
                weights[v] = 0.6   # Head Rare: rarer than common
                tiers[v] = "Rare"
            else:
                weights[v] = 1.0
                tiers[v] = "Common"
    elif trait_type.lower() == "faces":
        # Specific faces become Uncommon but easier to appear
        special_uncommon = [
            "cigarette",           # face cigarette
            "eye-in-flames",       # eye on flames
            "pipe",                # pipe
            "mustache-surprised",  # mustache surprised
            "eye-pirate",          # eye pirate
        ]
        # also attempt to catch vampire tooth variants
        for v in values:
            stem = os.path.splitext(v)[0].lower()
            if any(k in stem for k in special_uncommon) or ("tooth" in stem and "vampire" in stem):
                weights[v] = 1.2  # Uncommon but easier than default
                tiers[v] = "Uncommon"
            else:
                weights[v] = 1.0
                tiers[v] = "Common"
    elif trait_type.lower() == "background":
        # Specific rare backgrounds
        rare_keys = {"afternoon", "night", "desert", "background-beach"}
        for v in values:
            stem = os.path.splitext(v)[0].lower()
            if stem in rare_keys:
                weights[v] = 0.8  # Increase chance for rare backgrounds
                tiers[v] = "Rare"
            else:
                weights[v] = 1.0  # Common
                tiers[v] = "Common"
    elif trait_type.lower() == "back":
        # All Back are Rare, but wings are Super Rare
        for v in values:
            stem = os.path.splitext(v)[0].lower()
            if "wing" in stem or "asa" in stem:
                weights[v] = 0.6  # Increase chance for Super Rare wings
                tiers[v] = "Super Rare"
            else:
                weights[v] = 0.9  # Increase chance for other Rares
                tiers[v] = "Rare"
    elif trait_type.lower() == "accessories":
        # Accessories are Uncommon overall
        for v in values:
            weights[v] = 1.0  # Make slightly more common to boost top-tier combos
            tiers[v] = "Uncommon"
    else:
        # default uniform weights
        for v in values:
            weights[v] = 1.0
        # no tiers for non-skin traits by default
    return weights, tiers


def compute_trait_probability_space(trait_type: str, values: List[str]) -> Dict[str, float]:
    """Return unconditional probability for each possible selection of a trait.
    Includes a '(none)' entry for optional traits Back/Accessories to reflect omission chance.
    """
    weights_map, _ = weights_for_trait(trait_type, values)
    w_sum = sum(weights_map.values()) if values else 0.0
    # conditional on presence
    cond = {v: (weights_map[v] / w_sum) if w_sum > 0 else 0.0 for v in values}
    t_lower = trait_type.lower()
    presence = 1.0
    if t_lower in {"back", "accessories"}:
        presence = OPTIONAL_PRESENCE.get(t_lower, 0.5)
    # unconditional probabilities
    probs_map: Dict[str, float] = {v: presence * cond[v] for v in values}
    if t_lower in {"back", "accessories"}:
        probs_map["(none)"] = 1.0 - presence
    return probs_map


def classify_overall(score_0_100: float, tiers_cfg: Dict[str, float]) -> str:
    """Classify overall rarity given 0-100 score and thresholds.
    tiers_cfg expects keys: uncommon_max, rare_max, epic_max.
    """
    c = float(tiers_cfg.get("common_max", 20))
    u = float(tiers_cfg.get("uncommon_max", 40))
    r = float(tiers_cfg.get("rare_max", 70))
    e = float(tiers_cfg.get("epic_max", 90))
    if score_0_100 <= c:
        return "Common"
    if score_0_100 <= u:
        return "Uncommon"
    if score_0_100 <= r:
        return "Rare"
    if score_0_100 <= e:
        return "Epic"
    return "Legendary"


def build_attributes(
    combo: Dict[str, str],
    probs: Dict[str, float],
    tiers: Dict[str, str],
    trait_types: List[str],
    trait_values_map: Dict[str, List[str]],
    tiers_cfg: Dict[str, float],
) -> Tuple[List[Dict[str, str]], float, float, str]:
    """Build attributes and compute rarity.
    Returns (attributes, total_inverse_p, score_0_100, overall_class)
    Scoring to 0-100 uses per-trait normalization based on unconditional probability spaces.
    """
    attrs: List[Dict[str, str]] = []
    norm_contributions: List[float] = []
    norm_weights: List[float] = []

    # Prepare per-trait probability spaces (unconditional)
    spaces: Dict[str, Dict[str, float]] = {}
    for t in trait_types:
        spaces[t] = compute_trait_probability_space(t, trait_values_map[t])

    total_inverse_p = 0.0

    for t in trait_types:
        selected = combo.get(t, "(none)")
        # unconditional probability of selection
        space = spaces[t]
        p_uncond = max(space.get(selected, 0.0), 1e-9)
        inv_p = 1.0 / p_uncond
        total_inverse_p += inv_p

        # normalization: rare (low p) -> contribution near 1
        p_values = list(space.values())
        min_p = max(min(p_values), 1e-9)
        max_p = max(p_values)
        if max_p <= min_p:
            norm = 0.0
        else:
            norm = (max_p - p_uncond) / (max_p - min_p)
        # store normalized contribution and its trait importance weight
        norm_contributions.append(norm)
        norm_weights.append(TRAIT_SCORE_WEIGHTS.get(t, 1.0))

        # Only output attribute when the trait is present (not '(none)')
        if selected != "(none)":
            value_human = to_english_human(selected)
            attr: Dict[str, str] = {
                "trait_type": t,
                "value": value_human,
            }
            # add tier info when available
            tier = tiers.get(t)
            if tier:
                attr["rarity_tier"] = tier
            if t.lower() == "skins":
                stem = os.path.splitext(selected)[0].lower()
                if "glitch" in stem:
                    attr["rarity_tier"] = "Ultra Rare"
                elif "rainbow" in stem:
                    attr["rarity_tier"] = "Super Rare"
                elif any(k in stem for k in ["retro", "gold", "golden", "diamond"]):
                    attr["rarity_tier"] = "Rare"
                elif any(k in stem for k in ["green", "verde"]):
                    attr["rarity_tier"] = "Common"
                else:
                    attr["rarity_tier"] = "Uncommon"
            attrs.append(attr)

    # Compute overall 0-100 (weighted by trait importance)
    if norm_contributions:
        total_w = sum(norm_weights) if norm_weights else 0.0
        if total_w > 0:
            avg_norm = sum(n * w for n, w in zip(norm_contributions, norm_weights)) / total_w
        else:
            avg_norm = sum(norm_contributions) / len(norm_contributions)
    else:
        avg_norm = 0.0
    score_0_100 = round(100.0 * avg_norm, 2)
    overall_class = classify_overall(score_0_100, tiers_cfg)

    return attrs, round(total_inverse_p, 6), score_0_100, overall_class


def write_metadata(out_dir: Path, token_id: int, base_image_uri: str, name_prefix: str, description: str, attributes: List[Dict[str, str]], total_rarity_score: float, score_0_100: float, rarity_class: str, external_url_base: str = "") -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    image_field = f"{base_image_uri.rstrip('/')}/{token_id}.png" if base_image_uri else ""
    metadata = {
        "name": f"{name_prefix} #{token_id}",
        "description": description,
        "image": image_field,
        "attributes": attributes,
        "rarity_class": rarity_class,
    }
    if external_url_base:
        metadata["external_url"] = f"{external_url_base.rstrip('/')}/{token_id}"

    with open(out_dir / f"{token_id}.json", "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)


def main():
    root = Path(__file__).parent
    config_path = root / "config.json"
    if not config_path.exists():
        raise SystemExit("Missing config.json. Please create it (a template is provided in README.md).")

    cfg = read_config(config_path)

    collection_name = cfg.get("collection_name", "My NFT")
    description = cfg.get("description", "")
    edition_size = int(cfg.get("edition_size", 10))
    image_base_uri = cfg.get("image_base_uri", "")
    external_url_base = cfg.get("external_url_base", "")
    seed = int(cfg.get("seed", 42))
    exclude_folders = cfg.get("exclude_folders", [])
    output_dir = root / cfg.get("output_dir", "output/metadata")
    unique_combinations = bool(cfg.get("unique_combinations", True))
    rarity_tiers_cfg = cfg.get("rarity_tiers", {"uncommon_max": 40, "rare_max": 70, "epic_max": 90})

    traits = scan_traits(root, excludes=exclude_folders)
    if not traits:
        raise SystemExit("No trait folders with files found. Place trait images inside first-level subfolders.")

    print("Detected trait types and counts:")
    for k, v in sorted(traits.items()):
        print(f" - {k}: {len(v)} values")

    # Build forced combos for exactly 1 each, if assets exist
    forced: List[Dict[str, str]] = []
    try:
        outfits = set(traits.get("Outfit", []))
        heads = set(traits.get("Head", []))
        if "outfit-king.png" in outfits and "crown.png" in heads:
            forced.append({"Outfit": "outfit-king.png", "Head": "crown.png"})
        if "outfit-wizard.png" in outfits and "wizard-hat.png" in heads:
            forced.append({"Outfit": "outfit-wizard.png", "Head": "wizard-hat.png"})
    except Exception:
        pass

    combos = combinations_random(traits, edition_size, seed, unique_combinations, forced=forced)

    trait_types = sorted(traits.keys())

    # Build all items first (no writing yet)
    built_items = []
    tier_counts: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for token_id, item in enumerate(combos, start=1):
        combo = item["combo"]
        probs = item["probs"]
        tiers = item["tiers"]
        attributes, total_score, score_0_100, rarity_class = build_attributes(
            combo, probs, tiers, trait_types, traits, rarity_tiers_cfg
        )
        # Count per-trait rarity tiers when available (independent of final class assignment)
        for attr in attributes:
            rt = attr.get("rarity_tier")
            if rt:
                ttype = attr.get("trait_type", "Unknown")
                tier_counts[ttype][rt] += 1
        built_items.append({
            "token_id": token_id,
            "attributes": attributes,
            "total_rarity_score": total_score,
            "score_0_100": score_0_100,
            "initial_class": rarity_class,
        })

    # Optional: enforce target distribution of classes
    rarity_targets = cfg.get("rarity_targets", None)
    final_classes: Dict[int, str] = {}
    if rarity_targets:
        # Normalize target fractions and convert to counts
        size = len(built_items)
        order = ["Legendary", "Epic", "Rare", "Uncommon"]
        targets = {k: float(v) for k, v in rarity_targets.items() if k in order}
        rem_frac = max(0.0, 1.0 - sum(targets.values()))
        targets["Common"] = rem_frac
        # Compute base counts via floor
        base_counts = {k: int(size * targets[k]) for k in targets}
        assigned = sum(base_counts.values())
        remaining = size - assigned
        # Distribute the remainder to highest tiers first
        tier_priority = ["Legendary", "Epic", "Rare", "Uncommon", "Common"]
        i = 0
        while remaining > 0:
            base_counts[tier_priority[i % len(tier_priority)]] += 1
            remaining -= 1
            i += 1
        # Sort items by score descending
        sorted_items = sorted(built_items, key=lambda x: x["score_0_100"], reverse=True)
        idx = 0
        for tier in tier_priority:
            cnt = base_counts.get(tier, 0)
            for _ in range(cnt):
                if idx >= len(sorted_items):
                    break
                final_classes[sorted_items[idx]["token_id"]] = tier
                idx += 1
        # Any leftovers (unlikely) default to Common
        for it in sorted_items[idx:]:
            final_classes[it["token_id"]] = "Common"
    else:
        # Use initial classification
        for it in built_items:
            final_classes[it["token_id"]] = it["initial_class"]

    # Now write metadata with final classes and log class counts
    class_counts: Dict[str, int] = defaultdict(int)
    for it in built_items:
        token_id = it["token_id"]
        rarity_class = final_classes[token_id]
        class_counts[rarity_class] += 1
        attributes = list(it["attributes"])  # copy
        # Append visible overall rarity as an attribute (class only)
        attributes.append({
            "trait_type": "Rarity",
            "value": rarity_class,
        })
        # Add integer rarity score (0-100) as a separate numeric attribute
        attributes.append({
            "trait_type": "Rarity Score",
            "value": int(round(it["score_0_100"])),
            "display_type": "number",
        })
        write_metadata(
            out_dir=output_dir,
            token_id=token_id,
            base_image_uri=image_base_uri,
            name_prefix=collection_name,
            description=description,
            attributes=attributes,
            total_rarity_score=it["total_rarity_score"],
            score_0_100=it["score_0_100"],
            rarity_class=rarity_class,
            external_url_base=external_url_base,
        )

    print(f"Done. Wrote {len(combos)} metadata files to '{output_dir}'.")
    # Prepare Legendary token id list
    legendary_ids = sorted([it["token_id"] for it in built_items if final_classes.get(it["token_id"]) == "Legendary"])
    # Print summary
    total = len(combos)
    print("\nRarity Class Summary:")
    for cls in ["Common", "Uncommon", "Rare", "Epic", "Legendary"]:
        cnt = class_counts.get(cls, 0)
        pct = (cnt / total * 100.0) if total else 0.0
        print(f" - {cls}: {cnt} ({pct:.2f}%)")

    if legendary_ids:
        print("\nLegendary Token IDs:")
        print(", ".join(str(i) for i in legendary_ids))

    print("\nPer-Trait Rarity Tier Counts:")
    for trait_type in sorted(tier_counts.keys()):
        print(f" {trait_type}:")
        for tier_name, cnt in sorted(tier_counts[trait_type].items()):
            print(f"   - {tier_name}: {cnt}")

    # Write JSON summary
    summary = {
        "total": total,
        "class_counts": dict(class_counts),
        "class_percentages": {k: (v / total * 100.0 if total else 0.0) for k, v in class_counts.items()},
        "per_trait_tier_counts": {k: dict(v) for k, v in tier_counts.items()},
        "legendary_ids": legendary_ids,
    }
    summary_path = output_dir / "rarity_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"\nWrote rarity summary to '{summary_path}'.")


if __name__ == "__main__":
    main()
