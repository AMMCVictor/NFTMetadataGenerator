#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PNG Composer for CryptoSouls

- Reads metadata JSONs from output/metadata/*.json
- For each token, composites PNG layers in order:
  background (bottom) -> skins -> back -> outfit -> head -> faces -> accessories (top)
- Saves final images to output/images/{tokenId}.png

Assumptions:
- Trait folders exist at the project root with images: Background/, Skins/, Back/, Outfit/, Head/, Faces/, Accessories/
- Filenames in those folders match the ones used to generate metadata values via the same humanization logic.
- All layers share the same canvas size; background defines the canvas.
"""

import json
import os
from pathlib import Path
from typing import Dict, Optional

from PIL import Image

# --------- Utilities (keep in sync with generator.py) ---------

def slug_to_title(slug: str) -> str:
    name = os.path.splitext(slug)[0]
    for sep in ["_", "-", "."]:
        name = name.replace(sep, " ")
    name = " ".join(name.split())
    tokens = name.split(" ")
    def fix_token(tok: str) -> str:
        if len(tok) <= 3 and not tok.isalpha():
            return tok
        if tok.upper() in {"XD", "X-X", "OwO", "O-O", "O.O", "O_O"}:
            return tok.upper()
        return tok.capitalize()
    titled = " ".join(fix_token(t) for t in tokens)
    return titled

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

def to_english_human(value: str) -> str:
    base = os.path.splitext(value)[0]
    tokens = [t for t in base.replace("_", "-").split("-") if t]
    translated = []
    for t in tokens:
        lower = t.lower()
        if lower in PT_EN_MAP:
            translated.append(PT_EN_MAP[lower])
        else:
            translated.append(slug_to_title(t))
    human = " ".join(translated)
    human = " ".join(human.split())
    return human

# --------- Composer ---------

TRAIT_TO_DIR = {
    "Background": "Background",
    "Skins": "Skins",
    "Back": "Back",
    "Outfit": "Outfit",
    "Head": "Head",
    "Faces": "Faces",
    "Accessories": "Accessories",
}

# Bottom -> Top order for compositing
LAYER_STACK = [
    "Background",
    "Skins",
    "Back",
    "Outfit",
    "Head",
    "Faces",
    "Accessories",
]

IGNORED_TRAITS = {"Rarity"}


def find_filename_for_value(trait_type: str, human_value: str, project_root: Path) -> Optional[Path]:
    folder = project_root / TRAIT_TO_DIR[trait_type]
    if not folder.exists():
        return None
    for f in sorted(folder.iterdir()):
        if not f.is_file():
            continue
        if to_english_human(f.name) == human_value:
            return f
    return None


def compose_one(token_id: int, attrs: Dict[str, str], project_root: Path, out_dir: Path) -> None:
    # Resolve file paths for each trait by metadata value
    layer_files: Dict[str, Optional[Path]] = {}
    for trait in LAYER_STACK:
        val = attrs.get(trait)
        if not val:
            layer_files[trait] = None
            continue
        p = find_filename_for_value(trait, val, project_root)
        layer_files[trait] = p

    # Require at least Background to start canvas
    bg_path = layer_files.get("Background")
    if not bg_path or not bg_path.exists():
        raise RuntimeError(f"Token {token_id}: Background file not found for value '{attrs.get('Background')}'.")

    base = Image.open(bg_path).convert("RGBA")

    # Composite bottom->top
    for trait in LAYER_STACK:
        if trait == "Background":
            continue
        p = layer_files.get(trait)
        if p and p.exists():
            img = Image.open(p).convert("RGBA")
            # If sizes differ, paste centered on canvas size
            if img.size != base.size:
                layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
                # top-left paste (assume aligned). If needed, we could center:
                layer.paste(img, (0, 0))
                img = layer
            base = Image.alpha_composite(base, img)

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{token_id}.png"
    base.save(out_path)


def read_metadata_attrs(meta_path: Path) -> Dict[str, str]:
    with open(meta_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    attrs = {}
    for item in data.get("attributes", []):
        t = item.get("trait_type")
        v = item.get("value")
        if not t or t in IGNORED_TRAITS:
            continue
        attrs[t] = v
    return attrs


def main():
    root = Path(__file__).parent
    metadata_dir = root / "output" / "metadata"
    images_out = root / "output" / "images"

    if not metadata_dir.exists():
        raise SystemExit("No metadata directory found at output/metadata.")

    meta_files = sorted([p for p in metadata_dir.iterdir() if p.is_file() and p.suffix == ".json" and p.name != "rarity_summary.json"])
    if not meta_files:
        raise SystemExit("No metadata JSON files found in output/metadata.")

    print(f"Composing {len(meta_files)} images...")
    errors = 0
    for p in meta_files:
        try:
            token_id = int(p.stem)
        except ValueError:
            print(f"Skipping non-token file: {p.name}")
            continue
        try:
            attrs = read_metadata_attrs(p)
            compose_one(token_id, attrs, root, images_out)
        except Exception as e:
            errors += 1
            print(f"Error composing token {p.stem}: {e}")

    print(f"Done. Wrote PNGs to '{images_out}'. Errors: {errors}")


if __name__ == "__main__":
    main()
