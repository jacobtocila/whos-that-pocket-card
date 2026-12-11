"""Tiny TCGdex client with a disk cache, so each URL is downloaded only once."""

import hashlib
import json
import time
from pathlib import Path

import requests

API = "https://api.tcgdex.net/v2"
CACHE_DIR = Path(".cache")
CACHE_DIR.mkdir(exist_ok=True)
ONE_DAY = 24 * 60 * 60


def _get(url: str, max_age: float | None = None) -> bytes | None:
    """Fetch a URL, using the cached copy if we have one (and it isn't too old)."""
    path = CACHE_DIR / hashlib.sha1(url.encode()).hexdigest()
    if path.exists():
        fresh = max_age is None or time.time() - path.stat().st_mtime < max_age
        if fresh:
            return path.read_bytes()

    resp = requests.get(url, timeout=15)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    path.write_bytes(resp.content)
    return resp.content


def get_bytes(url: str) -> bytes | None:
    """Any URL, cached forever (None if it doesn't exist)."""
    return _get(url)


def get_json(endpoint: str, lang: str = "en", max_age: float | None = None) -> dict | None:
    data = _get(f"{API}/{lang}/{endpoint}", max_age)
    return json.loads(data) if data else None


def card_list() -> list[dict]:
    """Every TCG Pocket card that has art, e.g. {"id": "A1-094", "name": "Pikachu", ...}.

    Set lists are re-checked daily so new sets show up.
    """
    series = get_json("series/tcgp", max_age=ONE_DAY)
    cards = []
    for card_set in series["sets"]:
        set_data = get_json(f"sets/{card_set['id']}", max_age=ONE_DAY)
        cards += [c for c in set_data["cards"] if c.get("image")]
    return cards


def card_detail(card_id: str, lang: str = "en") -> dict | None:
    """Full card info: name, hp, types, attacks, set, category, image..."""
    return get_json(f"cards/{card_id}", lang)


def card_image_in(card_id: str, lang: str = "en", quality: str = "high",
                  ext: str = "png") -> tuple[bytes, str]:
    """(image bytes, language actually used). Tries `lang` first, then English.

    Image links look like https://assets.tcgdex.net/en/tcgp/A1/001, so the other languages
    are tried by swapping the language part, even if that language's card data is missing.
    """
    english = card_detail(card_id)["image"]
    if lang != "en":
        translated = card_detail(card_id, lang) or {}
        for base in (translated.get("image"), english.replace("/en/", f"/{lang}/", 1)):
            data = _get(f"{base}/{quality}.{ext}") if base else None
            if data:
                return data, lang
    return _get(f"{english}/{quality}.{ext}"), "en"


def card_image(card_id: str, lang: str = "en", quality: str = "high", ext: str = "png") -> bytes:
    """Card image bytes in the given language, falling back to English."""
    return card_image_in(card_id, lang, quality, ext)[0]
