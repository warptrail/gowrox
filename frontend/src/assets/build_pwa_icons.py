#!/usr/bin/env python3
from pathlib import Path
from datetime import datetime, timezone
from PIL import Image
import json

ASSETS_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = ASSETS_DIR.parents[1]
PUBLIC_ICONS_DIR = FRONTEND_DIR / "public" / "icons"
MANIFEST_PATH = FRONTEND_DIR / "public" / "manifest.webmanifest"

SOURCE_IMAGE = ASSETS_DIR / "gowrox_icon.png"

ICON_SIZES = [192, 512]


def main():
    if not SOURCE_IMAGE.exists():
        raise FileNotFoundError(f"Missing source image: {SOURCE_IMAGE}")

    PUBLIC_ICONS_DIR.mkdir(parents=True, exist_ok=True)

    with Image.open(SOURCE_IMAGE) as img:
        img = img.convert("RGBA")

        for size in ICON_SIZES:
            out = PUBLIC_ICONS_DIR / f"icon-{size}.png"
            resized = img.resize((size, size), Image.Resampling.LANCZOS)
            resized.save(out)
            print(f"wrote {out}")

    cache_token = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    for icon in manifest.get("icons", []):
        src = icon.get("src", "")
        clean_src = src.split("?", 1)[0]
        icon["src"] = f"{clean_src}?v={cache_token}"

    MANIFEST_PATH.write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"updated manifest cache token: {cache_token}")


if __name__ == "__main__":
    main()
