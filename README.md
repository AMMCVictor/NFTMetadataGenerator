# CriptoSouls Metadata Generator

This tool scans first-level folders as NFT trait types and files inside them as trait values, then generates ERC-721/1155-style metadata JSON files.

- Each folder in the project root is a trait type. Example: `Background/`, `Faces/`, `Skins/`, `Head/`, `Outfit/`, `Accessories/`, `Back/`.
- Each file inside those folders is a trait value. Filenames are converted to English-friendly titles automatically.
- Output JSONs are written to `output/metadata/{tokenId}.json`.
- Images are not composed by this tool; only metadata is generated.

## Requirements
- Python 3.8+
- No external libraries required (standard library only)

## Configuration
Configure the collection in `config.json`:

```json
{
  "collection_name": "CriptoSouls",
  "description": "CriptoSouls is a generative collection built from layered traits.",
  "edition_size": 20,
  "image_base_uri": "",
  "external_url_base": "",
  "seed": 42,
  "exclude_folders": ["output"],
  "output_dir": "output/metadata",
  "unique_combinations": true
}
```

- `collection_name`: Base name for tokens. Metadata `name` will be `"<collection_name> #<id>"`.
- `description`: Shared description for all tokens.
- `edition_size`: How many metadata files to create.
- `image_base_uri`: If set, the `image` field will be `<image_base_uri>/<tokenId>.png` (e.g., IPFS base URI).
- `external_url_base`: Optional external URL prefix per token.
- `seed`: Random seed for reproducibility.
- `exclude_folders`: Folders to ignore when scanning traits (keep `output` here so it's not treated as a trait).
- `output_dir`: Where to write generated metadata.
- `unique_combinations`: Try to avoid duplicate trait combos. If the trait space is too small, you may get fewer than `edition_size`.

## Trait Detection Rules
- Only first-level subfolders are treated as trait types.
- Hidden files/folders (starting with `.`) are ignored.
- All files inside a trait folder are considered distinct values.
- Filenames are converted to readable English using simple rules and a small PT->EN map; adjust names if you want different output labels.

## Running on Windows (PowerShell)
1. Open PowerShell in the project folder: `c:\Users\Victor\Documents\Criptosouls beetter`
2. Run the generator:
   ```powershell
   python .\generator.py
   ```
3. Check the output: `output/metadata/1.json`, `2.json`, ...

If Python is not on PATH, use `py -3 .\generator.py` or specify the full path to Python.

## Customization
- To change how filenames become labels, edit `to_english_human()` in `generator.py`.
- To exclude or rename trait folders, move/rename directories or update `exclude_folders`.
- To make deterministic outputs, keep the same `seed`.

## Example
If you have:
```
Background/Background-blue.png
Faces/XD.png
Skins/Human.png
```
A token might have attributes like:
```json
[
  { "trait_type": "Background", "value": "Background Blue" },
  { "trait_type": "Faces", "value": "XD" },
  { "trait_type": "Skins", "value": "Human" }
]
```

## Notes
- If the trait combination space (product of counts per folder) is smaller than `edition_size`, duplicates will be filtered but you will get fewer items; the script will warn you.
- This tool does not verify image compatibility or layering order; it only handles metadata.

## PNG Composer
You can compose final PNGs from the generated metadata.

Layer order (top → bottom):
- Accessories (top)
- Faces
- Head
- Outfit
- Back
- Skins
- Background (bottom)

The compositor applies layers bottom → top internally: Background → Skins → Back → Outfit → Head → Faces → Accessories.

Install Pillow and run:

```powershell
py -3 -m pip install -r .\requirements.txt
py -3 .\compose_pngs.py
```

Outputs will be written to `output/images/{tokenId}.png`.

Troubleshooting:
- The composer resolves the correct file by matching the humanized attribute `value` to filenames using the same rules as the generator. If you renamed files, ensure their names still map to the same humanized values.
- Background is required; other traits may be omitted according to your generation rules.
