"""Pokédex numbers and small pictures for the guess list (PMD portraits, game sprites)."""

import json
import re

import api
import game

SPECIES_URL = "https://pokeapi.co/api/v2/pokemon-species?limit=2000"
GENERATION_ENDS = [151, 251, 386, 493, 649, 721, 809, 905, 1025]   # last dex number of each gen
FORM_PREFIXES = ("Mega ", "Alolan ", "Galarian ", "Hisuian ", "Paldean ")

PMD = "https://raw.githubusercontent.com/PMDCollab/SpriteCollab/master/portrait/{dex:04d}/Normal.png"
POKEAPI = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/{path}{dex}.png"

# Setting label -> URL for a Pokédex number. Missing pictures fall back to HOME.
PICTURE_SOURCES = {
    "Mystery Dungeon portraits (PMDCollab)": PMD,
    "Black / White": POKEAPI.replace("{path}", "versions/generation-v/black-white/"),
    "HOME": POKEAPI.replace("{path}", "other/home/"),
}


def normalise(name: str) -> str:
    """'Mr. Mime' -> 'mrmime', 'Nidoran♀' -> 'nidoranf' (matches PokeAPI's 'nidoran-f')."""
    name = name.lower().replace("♀", "f").replace("♂", "m")
    return re.sub(r"[^a-z0-9]", "", name)


def species_ids() -> dict[str, int]:
    """normalised species name -> Pokédex number, from PokeAPI."""
    data = json.loads(api.get_bytes(SPECIES_URL))
    return {normalise(s["name"]): int(s["url"].rstrip("/").split("/")[-1]) for s in data["results"]}


def base_species(card_name: str) -> str:
    """'Mega Charizard Y ex' -> 'charizard', 'Alolan Raichu' -> 'raichu'."""
    name, _ = game.split_ex(card_name)
    for prefix in FORM_PREFIXES:
        name = name.removeprefix(prefix)
    if card_name.startswith("Mega "):
        name = re.sub(r" [XY]$", "", name)
    return normalise(name)


def dex_number(card_name: str, ids: dict[str, int]) -> int | None:
    return ids.get(base_species(card_name))


def generation(dex: int | None) -> int | None:
    if dex is None:
        return None
    return next((gen for gen, last in enumerate(GENERATION_ENDS, 1) if dex <= last), None)


def picture(card_name: str, source: str, ids: dict[str, int]) -> bytes | None:
    """Picture bytes for a Pokémon from the chosen source, or None if there isn't one."""
    template = PICTURE_SOURCES[source]
    dex = dex_number(card_name, ids)
    if dex is None:
        return None
    return api.get_bytes(template.format(dex=dex))
