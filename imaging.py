"""Crop the art window out of a card, hide spoiler banners, and zoom/pixelate it."""

import json
from io import BytesIO
from pathlib import Path

from PIL import Image

# Written by crop_tool.py. Boxes for regular (1-4 diamond) cards, as fractions of the
# whole card (left, top, right, bottom): {"art": [...], "evolves": [...], ...}
BOXES_FILE = Path("art_boxes.json")
DEFAULT_BOX = (0.075, 0.11, 0.925, 0.495)
LAYERS = {
    "art": "Art window",
    "evolves": "Evolves text",          # "Evolves from Magnemite"
    "evolves_pic": "Evolves picture",   # little Magnemite portrait
    "mega": "Mega text",                # "The Mega-Evolved form of Blaziken"
}


def load_boxes() -> dict[str, list[float]]:
    if not BOXES_FILE.exists():
        return {}
    try:
        boxes = json.loads(BOXES_FILE.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError:
        return {}   # empty or broken file: treat as nothing saved yet
    return {layer: box for layer, box in boxes.items() if layer in LAYERS}  # ignores old formats


def save_boxes(boxes: dict[str, list[float]]) -> None:
    BOXES_FILE.write_text(json.dumps(boxes, indent=2))


def banners_on(card: dict) -> list[str]:
    """Which spoiler boxes this card needs smudged."""
    banners = []
    if card.get("evolveFrom"):
        banners += ["evolves", "evolves_pic"]
    if card.get("name", "").startswith("Mega "):
        banners.append("mega")
    return banners


def _to_pixels(box, size) -> tuple[int, int, int, int]:
    w, h = size
    left, top, right, bottom = box
    return int(left * w), int(top * h), int(right * w), int(bottom * h)


def smudge(img: Image.Image, box) -> None:
    """Smear a region into a few blurry colours, so any text in it is unreadable."""
    region_box = _to_pixels(box, img.size)
    region = img.crop(region_box)
    tiny = region.resize((max(1, region.width // 60), max(1, region.height // 30)), Image.BILINEAR)
    img.paste(tiny.resize(region.size, Image.BICUBIC), region_box[:2])


def crop_art(card_bytes: bytes, card: dict | None = None) -> Image.Image:
    """Art window of a card, with spoiler banners smudged."""
    img = Image.open(BytesIO(card_bytes)).convert("RGB")
    boxes = load_boxes()
    for banner in banners_on(card or {}):
        if banner in boxes:
            smudge(img, boxes[banner])
    return img.crop(_to_pixels(boxes.get("art", DEFAULT_BOX), img.size))


def reveal(art: Image.Image, zoom: float, pixel: int, focus: tuple[float, float],
           width: int = 480) -> Image.Image:
    """Show `zoom` of the art around `focus`, pixelated into `pixel`-sized blocks."""
    w, h = art.size
    crop_w, crop_h = w * zoom, h * zoom

    # Centre on the focus point, but keep the crop inside the art.
    left = min(max(focus[0] * w - crop_w / 2, 0), w - crop_w)
    top = min(max(focus[1] * h - crop_h / 2, 0), h - crop_h)
    view = art.crop((int(left), int(top), int(left + crop_w), int(top + crop_h)))
    view = view.resize((width, int(width * h / w)), Image.LANCZOS)

    if pixel > 1:
        small = view.resize((view.width // pixel, view.height // pixel), Image.BILINEAR)
        view = small.resize(view.size, Image.NEAREST)
    return view


def thumbnail(card_bytes: bytes, size: int = 64) -> bytes:
    """Small PNG of the art for the guess dropdown."""
    art = crop_art(card_bytes)
    art.thumbnail((size, size))
    out = BytesIO()
    art.save(out, format="PNG")
    return out.getvalue()
