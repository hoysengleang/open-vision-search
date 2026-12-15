"""Rebuild the example catalogue from CC0 photos on Wikimedia Commons.

    python scripts/fetch_example_photos.py

The photos are already committed under openvisionsearch/demo/catalogue/, and
ship inside the package, so you only need
this to change the selection or to check where an image came from. For each
file the script asks Commons for its licence and refuses anything that is not
CC0 or public domain. It then downloads Wikimedia's 960px rendition, resizes it
to 640px, drops all metadata, and writes the manifest and ATTRIBUTION.md.

Product names, brands, and prices are invented. The photos are real.
"""

# The catalogue table quotes Commons file names verbatim, and many are long.
# ruff: noqa: E501

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = (
    "OpenVisionSearch-example-catalogue/0.1 "
    "(https://github.com/hoysengleang/open-vision-search)"
)
ALLOWED_LICENCES = {"CC0", "Public domain"}
MAX_SIDE = 640

# (Commons file, product id, title, category, brand, price, in stock, colour).
# A product listed twice gets both photos.
CATALOGUE = [
    ("Keds Champion sneaker, woman's, 1916 - Bata Shoe Museum - DSC00729.JPG",
     "SHOE-CANVAS-LACEUP", "Canvas Lace-Up Sneaker", "shoes", "Heritage Works", 64, True, "cream"),
    ("Keds basketball sneakers, 1929 - Bata Shoe Museum - DSC00724.JPG",
     "SHOE-CANVAS-HIGHTOP", "Canvas High-Top Sneaker", "shoes", "Heritage Works", 72, True, "cream"),
    ("A pair of kids sneakers.jpg",
     "SHOE-KIDS-STRAP", "Kids Strap Sneaker", "shoes", "Little Steps", 38, True, "white"),
    ("Ash and orange sneakers.jpg",
     "SHOE-RUNNER-ASH", "Ash Knit Runner", "shoes", "Stride", 95, False, "grey"),
    ("Brown leather boots on a wood floor (Unsplash).jpg",
     "SHOE-DERBY-BROWN", "Brown Leather Derby", "shoes", "Oak & Last", 120, True, "brown"),
    ("Leather boots.jpg",
     "BOOT-WORK-BROWN", "Worn-In Leather Boot", "shoes", "Oak & Last", 150, True, "brown"),
    ("1935-45 Prada handbag, tooled and gilded leather 01.jpg",
     "BAG-TOOLED-TAN", "Tooled Leather Handbag, Tan", "bags", "Atelier Rossa", 180, True, "tan"),
    ("Tooled leather handbag by N. Raddi, late 1930s-early 1940s 03.jpg",
     "BAG-TOOLED-NAVY", "Tooled Leather Handbag, Navy", "bags", "Atelier Rossa", 190, False, "navy"),
    ("Quechua backpack - B.jpg",
     "PACK-TRAIL-GREY", "Trail Daypack", "bags", "Ridgeline", 85, True, "grey"),
    ("Ubuntu backpack.jpg",
     "PACK-CITY-GREY", "City Laptop Backpack", "bags", "Ridgeline", 70, True, "grey"),
    ("Cadisen C8173 automatic wristwatch 2.jpg",
     "WATCH-DRESS-MESH", "Automatic Dress Watch, Mesh Strap", "watches", "Meridian", 210, True, "silver"),
    ("Cadisen C8173 automatic wristwatch.jpg",
     "WATCH-DRESS-LEATHER", "Automatic Dress Watch, Leather Strap", "watches", "Meridian", 195, True, "blue"),
    ("Fortis Flieger GMT (edited).jpg",
     "WATCH-PILOT-GMT", "Pilot GMT Watch", "watches", "Meridian", 340, True, "black"),
    ("Chameri Quartz watch.jpg",
     "WATCH-QUARTZ-MESH", "Slim Quartz Watch", "watches", "Meridian", 120, True, "silver"),
    ("Fashion-wristwatch-time-watch (24217032812).jpg",
     "WATCH-CHRONO-WHITE", "Chronograph, White Dial", "watches", "Meridian", 280, False, "white"),
    ("Black coffee in a retro mug (44381116112).jpg",
     "MUG-ENAMEL-BLUE", "Enamel Camp Mug, Blue", "kitchen", "Hearth & Co", 16, True, "blue"),
    ("Coffee Mug (Unsplash).jpg",
     "MUG-ENAMEL-WHITE", "Enamel Camp Mug, White", "kitchen", "Hearth & Co", 14, True, "white"),
    ("Teapot, Josiah Wedgwood and Sons, c. 1840, blue jasperware - Chazen Museum of Art - DSC01980.JPG",
     "TEAPOT-JASPER-BLUE", "Jasperware Teapot, Blue", "kitchen", "Hearth & Co", 95, True, "blue"),
    ("Teapot, Wedgwood, c. 1780-1785 - Nelson-Atkins Museum of Art - DSC08780.JPG",
     "TEAPOT-JASPER-CANE", "Jasperware Teapot, Cane", "kitchen", "Hearth & Co", 95, False, "yellow"),
    ("Yixing teapot, China, Qing dynasty, c. 1765-1835, stoneware with painted slip - Royal Ontario Museum - DSC03859.JPG",
     "TEAPOT-CLAY", "Unglazed Clay Teapot", "kitchen", "Hearth & Co", 60, True, "brown"),
    ("HK Ikea furniture wooden chairs seats August 2024 002.jpg",
     "CHAIR-DINING-RED", "Painted Dining Chair", "furniture", "Nordhaus", 89, True, "red"),
    ("Antique Wooden Chair from Bharat.jpg",
     "CHAIR-CARVED-OAK", "Carved Oak Armchair", "furniture", "Nordhaus", 640, False, "brown"),
    ("Type 1227 desk lamp, Anglepoise, designed by George Carwardine, manufactured by Herbert Terry and Sons, 1935 - Design Museum, Kensington - London - DSC01571.jpg",
     "LAMP-BALANCE-BRASS", "Balance-Arm Desk Lamp, Brass", "lighting", "Lumen", 160, True, "brass"),
    ("Equipoise desk-lamp prototype, designed and manufactured by George Carwardine, 1932 - Design Museum, Kensington - London - DSC01574.jpg",
     "LAMP-BALANCE-BLACK", "Balance-Arm Desk Lamp, Black", "lighting", "Lumen", 150, True, "black"),
    ("Type 1228 desk lamp, designed by Kenneth Grange, made by Anglepoise, 2004 - Design Museum, Kensington - London - DSC01568.jpg",
     "LAMP-BALANCE-BLUE", "Balance-Arm Desk Lamp, Blue", "lighting", "Lumen", 155, True, "blue"),
    ("Black desk lamp.jpg",
     "LAMP-CLAMP-STEEL", "Steel Clamp Lamp", "lighting", "Lumen", 45, True, "black"),
    ("Headphone-dynamic-color.png",
     "AUDIO-OVEREAR-RED", "Over-Ear Headphones, Red", "audio", "Soundry", 130, True, "red"),
    ("Porta Pro Koss Headphones.jpg",
     "AUDIO-ONEAR-FOLD", "Folding On-Ear Headphones", "audio", "Soundry", 60, True, "silver"),
    ("High Impedance Radio Engineering Headphones.jpg",
     "AUDIO-VINTAGE", "Vintage Studio Headphones", "audio", "Soundry", 85, False, "black"),
    ("2014-365-233 The Basic Brownie Camera (14809795240).jpg",
     "CAM-BOX", "Box Camera", "cameras", "Aperture", 75, True, "black"),
    ("MOSKVA-4 KMZ camera 1.JPG",
     "CAM-FOLDING", "Folding Medium-Format Camera", "cameras", "Aperture", 220, True, "black"),
    ("Gorizont Russian camera 1967.JPG",
     "CAM-PANORAMIC", "Panoramic Film Camera", "cameras", "Aperture", 260, False, "silver"),
    ("Lytro light field camera - front.jpg",
     "CAM-LIGHTFIELD-RED", "Light-Field Camera, Red", "cameras", "Aperture", 199, True, "red"),
    ("Lytro light field camera - front and back.jpg",
     "CAM-LIGHTFIELD-RED", "Light-Field Camera, Red", "cameras", "Aperture", 199, True, "red"),
    ("Owala Water Bottle.jpg",
     "BOTTLE-PINK", "Insulated Bottle, Pink", "kitchen", "Hearth & Co", 34, True, "pink"),
    ("Metal Water Bottles.jpeg",
     "BOTTLE-STEEL-PAIR", "Steel Bottle Set", "kitchen", "Hearth & Co", 40, True, "silver"),
    ("Ceramic Vase (15428781445).jpg",
     "VASE-BLUE-WHITE-TALL", "Blue and White Vase, Tall", "home", "Kiln & Co", 110, True, "blue"),
    ("Ceramic Vase (15405728946).jpg",
     "VASE-BLUE-WHITE-SLIM", "Blue and White Vase, Slim", "home", "Kiln & Co", 95, True, "blue"),
]  # fmt: skip


def commons_info(file_names: list[str]) -> dict[str, dict]:
    info: dict[str, dict] = {}
    for start in range(0, len(file_names), 20):
        chunk = file_names[start : start + 20]
        query = urllib.parse.urlencode(
            {
                "action": "query",
                "format": "json",
                "prop": "imageinfo",
                "iiprop": "url|extmetadata",
                "iiextmetadatafilter": "LicenseShortName|Artist",
                "iiurlwidth": 960,
                "titles": "|".join(f"File:{name}" for name in chunk),
            }
        )
        body = json.loads(_get(f"{API}?{query}"))
        renamed = {n["to"]: n["from"] for n in body["query"].get("normalized", [])}
        for page in body["query"]["pages"].values():
            if "imageinfo" not in page:
                raise SystemExit(f"Not found on Commons: {page['title']}")
            image_info = page["imageinfo"][0]
            metadata = image_info["extmetadata"]
            title = renamed.get(page["title"], page["title"]).removeprefix("File:")
            info[title] = {
                "licence": metadata.get("LicenseShortName", {}).get("value", ""),
                "artist": re.sub(
                    r"<[^>]+>", "", metadata.get("Artist", {}).get("value", "")
                ).strip()
                or "Unknown",
                "image_url": image_info.get("thumburl") or image_info["url"],
                "page_url": image_info["descriptionurl"],
            }
        time.sleep(1)
    return info


def _get(url: str) -> bytes:
    for attempt in range(6):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            return urllib.request.urlopen(request, timeout=30).read()
        except urllib.error.HTTPError as exc:
            if exc.code != 429:
                raise
            time.sleep(min(int(exc.headers.get("retry-after") or 5 * (attempt + 1)), 30))
    raise SystemExit(f"Rate limited by Wikimedia: {url}")


def build(output: Path) -> int:
    images_dir = output / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    info = commons_info([entry[0] for entry in CATALOGUE])

    products: dict[str, dict] = {}
    credits = []
    for (
        file_name,
        external_id,
        title,
        category,
        brand,
        price,
        in_stock,
        colour,
    ) in CATALOGUE:
        source = info[file_name]
        if source["licence"] not in ALLOWED_LICENCES:
            raise SystemExit(
                f"{file_name} is {source['licence']!r}, not CC0 or public domain"
            )

        product = products.setdefault(
            external_id,
            {
                "id": external_id,
                "title": title,
                "description": f"{title} from {brand}.",
                "category": category,
                "brand": brand,
                "price": float(price),
                "currency": "USD",
                "in_stock": in_stock,
                "attributes": {"color": colour},
                "images": [],
                "source_url": f"https://shop.example/products/{external_id.lower()}",
            },
        )
        relative = f"images/{external_id.lower()}-{len(product['images']) + 1}.jpg"
        image = ImageOps.exif_transpose(Image.open(BytesIO(_get(source["image_url"]))))
        image = image.convert("RGB")
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        # A fresh save carries no EXIF, GPS, or camera metadata.
        image.save(output / relative, format="JPEG", quality=84, optimize=True)
        product["images"].append(relative)
        credits.append((relative, file_name, source))
        print(f"{relative}  <-  {file_name}")
        time.sleep(1)

    (output / "catalogue.jsonl").write_text(
        "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in products.values()),
        encoding="utf-8",
    )
    _write_attribution(output, credits)
    return len(products)


def _write_attribution(output: Path, credits: list) -> None:
    lines = [
        "# Example catalogue: photo credits",
        "",
        "Every photo here comes from Wikimedia Commons and is dedicated to the",
        "public domain under CC0. Credit is not required, but we give it anyway.",
        "",
        "Product names, brands, prices and stock levels are made up for the demo.",
        "Any trademark or logo visible in a photo belongs to its owner and does",
        "not mean that owner endorses this project.",
        "",
        "Rebuild or audit this folder with `python scripts/fetch_example_photos.py`.",
        "",
        "| File | Original | Author | Licence |",
        "| --- | --- | --- | --- |",
    ]
    for relative, file_name, source in credits:
        author = source["artist"].replace("|", "/").replace("\n", " ")[:80]
        lines.append(
            f"| `{relative}` | [{file_name}]({source['page_url']}) | {author} | "
            f"{source['licence']} |"
        )
    (output / "ATTRIBUTION.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parent.parent
        / "openvisionsearch"
        / "demo"
        / "catalogue",
    )
    count = build(parser.parse_args().output)
    print(f"Wrote {count} products")


if __name__ == "__main__":
    main()
