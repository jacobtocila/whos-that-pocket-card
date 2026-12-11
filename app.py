"""Streamlit UI. Run with:  streamlit run app.py"""

import base64
import json
import os
import random
from datetime import date, datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components
from rapidfuzz import fuzz, process, utils

import api
import game
import imaging
import leaderboard
import pokedex
import requests

LANGUAGES = {
    "English": "en", "Français": "fr", "Deutsch": "de", "Italiano": "it", "Español": "es",
    "Português (BR)": "pt-br", "日本語": "ja", "한국어": "ko", "中文 (繁體)": "zh-tw",
}

TITLE = "Who's that Pocket Card?"
st.set_page_config(page_title=TITLE, layout="wide")

# Background presets: name -> {theme: (page, sidebar)}. Each has a dark and a light version
# so text stays readable in both of Streamlit's modes. None = Streamlit's own colours.
BACKGROUNDS = {
    "Default": None,
    "Midnight": {"dark": ("#0f1626", "#151e33"), "light": ("#eef2fb", "#dfe6f6")},
    "Ocean":    {"dark": ("#0b1d26", "#102a36"), "light": ("#eaf6fa", "#d6edf4")},
    "Forest":   {"dark": ("#0f1f17", "#162a20"), "light": ("#edf6ef", "#dbeddf")},
    "Plum":     {"dark": ("#1d1024", "#28162f"), "light": ("#f6eef9", "#ecdcf2")},
    "Ember":    {"dark": ("#211211", "#2d1816"), "light": ("#fbefec", "#f5ddd7")},
    "Slate":    {"dark": ("#1b1f24", "#23292f"), "light": ("#f0f2f4", "#e2e6ea")},
}

CSS = """
<style>
  .block-container { padding-top: 2.5rem; padding-bottom: 1rem; }
  section[data-testid="stSidebar"] .block-container { padding-top: 1.5rem; }
  section[data-testid="stSidebar"] [data-testid="stMetricValue"] { font-size: 1.7rem; }
  .st-key-keyboard { display: none; }   /* hidden helper script */
</style>
"""


def apply_background(name: str) -> None:
    preset = BACKGROUNDS.get(name)
    if preset:
        page, sidebar = preset[st.context.theme.type or "dark"]
        st.markdown(f"""<style>
          .stApp, header[data-testid="stHeader"] {{ background-color: {page}; }}
          section[data-testid="stSidebar"] {{ background-color: {sidebar}; }}
        </style>""", unsafe_allow_html=True)

BEST_FILE = Path("best_scores.json")
# Set POCKET_CARD_PUBLIC=1 when hosting for others: hides the bulk "Download data" button.
PUBLIC = os.environ.get("POCKET_CARD_PUBLIC") == "1"
_guess_box = components.declare_component("guess_box", path=str(Path(__file__).parent / "guess_box"))

SCORING_HELP = f"""
**Scoring**
- A card is worth {" / ".join(map(str, game.GUESS_POINTS))} points when solved on guess 1 to {game.MAX_GUESSES}.
- **Paid hints:** pick any from the hint menu: {", ".join(f"{h.lower()} {p}" for h, p in game.HINT_PRICES.items())} points
  (×1.5 on Hard). A card never drops below 0 points.
- **Streak:** a correct guess never breaks it, but only cards worth {game.STREAK_MIN}+ points grow it. Each one adds {game.STREAK_STEP:.0%} to the next card's points, up to ×{game.STREAK_CAP:g}.
- **But it gets harder:** each card in your streak also zooms in further and pixelates more,
  up to {game.STREAK_BLUR_CAP:g}× as hard. Long endless runs get tough.
- **Free hints:** a wrong guess that has something in common with the answer reveals it:
  type, stage, generation, evolution family or set.
- **Endless:** keep solving cards until you miss one. **Daily:** one card a day, the same for everyone.
- Guess using the **English** card name, whatever the revealed card language.
- **Close enough:** naming the right Pokémon but missing (or adding) the "ex" still solves the card,
  for {game.PARTIAL_CREDIT:.0%} of the points.
- You get **{game.MAX_GUESSES}** guesses. The image gets clearer after each miss.
- Endless mode: miss a card or give up and the run ends. Giving up scores 0 for that card.

**Difficulty**
- **Easy**: ◇ to ◇◇◇◇ cards.
- **Hard**: ☆ / shiny / crown full-art cards, starting more zoomed in and pixelated.
- Each difficulty keeps its own best score and longest streak. Switching difficulty starts a new run.
- **Leaderboard:** when a run (or your daily card) ends, enter a name to post your score.
  Daily has no streak bonus and no extra zoom.

**Credits**
- Card data and art: [TCGdex](https://tcgdex.dev).
- Mystery Dungeon portraits: the [PMDCollab](https://sprites.pmdcollab.org) artists.
- Game sprites: [PokeAPI](https://github.com/PokeAPI/sprites).
"""


# --- cached data --------------------------------------------------------

@st.cache_data(show_spinner="Loading card list…")
def load_cards() -> list[dict]:
    return api.card_list()


@st.cache_data(show_spinner="Loading Pokédex…")
def species_ids() -> dict[str, int]:
    return pokedex.species_ids()


TRAINER_ICON = "style"   # Material Symbols icon (same set Streamlit uses) for non-Pokémon cards


@st.cache_data
def card_names(cards: list[dict]) -> dict[str, str]:
    """Every card name -> one card id (Pokémon, trainers, items...)."""
    index = {}
    for card in cards:
        index.setdefault(card["name"], card["id"])
    return index


@st.cache_data
def sets_by_name(cards: list[dict]) -> dict[str, set[str]]:
    """Card name -> ids of every set it appears in ('A1-001' is in set 'A1')."""
    sets = {}
    for card in cards:
        sets.setdefault(card["name"], set()).add(card["id"].rsplit("-", 1)[0])
    return sets


@st.cache_data(show_spinner=False)
def picture(name: str, source: str) -> str | None:
    """Guess-list picture as a data URI, falling back to HOME. None = show the trainer icon."""
    data = pokedex.picture(name, source, species_ids()) or pokedex.picture(name, "HOME", species_ids())
    return "data:image/png;base64," + base64.b64encode(data).decode() if data else None


def family_root(name: str) -> str | None:
    """Follow 'evolves from' back to the Basic: 'Magnezone' -> 'magnemite'."""
    names = card_names(load_cards())
    for _ in range(4):
        detail = api.card_detail(names[name]) if name in names else None
        if not detail or detail.get("category") != "Pokemon":
            return None
        if not detail.get("evolveFrom"):
            return pokedex.base_species(name)
        name = detail["evolveFrom"]
    return None


def facts_for(name: str, detail: dict, sets: set[str]) -> dict:
    """What free hints compare (see game.shared_facts)."""
    dex = pokedex.dex_number(name, species_ids()) if detail.get("category") == "Pokemon" else None
    return {
        "types": detail.get("types") or [],
        "stage": detail.get("stage"),
        "generation": pokedex.generation(dex),
        "family": family_root(name),
        "sets": sets,
        "set_name": detail.get("set", {}).get("name", "?"),
    }


@st.cache_resource(show_spinner="Fetching card art…")
def card_art(card_id: str, lang: str, boxes_json: str):
    """`boxes_json` is only here so the cache refreshes when you re-save art_boxes.json."""
    return imaging.crop_art(api.card_image(card_id, lang), api.card_detail(card_id))


@st.cache_data(show_spinner=False)
def full_card(card_id: str, lang: str) -> tuple[bytes, str]:
    return api.card_image_in(card_id, lang)


# --- keyboard + prefetch ----------------------------------------------------

def keyboard_helpers() -> None:
    """Enter presses the primary button (Next card / New run); new guess boxes get focus.

    Streamlit buttons have no keyboard shortcuts, so a tiny script sets this up on the page
    itself, once. It watches for new guess boxes (one per round) and puts the cursor in them.
    """
    with st.container(key="keyboard"):
        st.iframe("""<script>
          const page = window.parent;
          if (!page.pocketCardKeys) {
            page.pocketCardKeys = true;
            const doc = page.document;

            doc.addEventListener("keydown", (e) => {
              if (e.key !== "Enter" || e.target.closest("input, textarea")) return;
              const button = doc.querySelector('[data-testid="stBaseButton-primary"]');
              if (button) { e.preventDefault(); button.click(); }
            });

            const focusBox = (frame) => {
              try {
                frame.focus();
                frame.contentWindow.focus();
                frame.contentDocument.getElementById("query").focus();
              } catch (err) { /* box not ready yet */ }
            };
            const watch = (frame) => frame.addEventListener("load", () => {
              if ((frame.src || "").includes("guess_box")) setTimeout(() => focusBox(frame), 50);
            });
            new page.MutationObserver((changes) => changes.forEach((change) =>
              change.addedNodes.forEach((node) => {
                if (node.tagName === "IFRAME") watch(node);
                else if (node.querySelectorAll) node.querySelectorAll("iframe").forEach(watch);
              })
            )).observe(doc.body, { childList: true, subtree: true });

            const box = doc.querySelector('iframe[src*="guess_box"]');
            if (box) focusBox(box);
          }
        </script>""", height=1)


def prefetch(cards: list[dict], source: str) -> None:
    """Download every card's details and every guess-list picture into the disk cache."""
    ids = species_ids()
    jobs = [(api.card_detail, card["id"]) for card in cards]
    for name, card_id in card_names(cards).items():
        if pokedex.dex_number(name, ids) is not None:
            jobs.append((lambda n: pokedex.picture(n, source, ids), name))

    bar = st.progress(0.0, text="Downloading…")
    failed = 0
    with ThreadPoolExecutor(max_workers=8) as pool:   # a few at a time, to be polite to the APIs
        futures = [pool.submit(func, arg) for func, arg in jobs]
        for done, future in enumerate(as_completed(futures), 1):
            if future.exception():
                failed += 1
            bar.progress(done / len(jobs), text=f"Downloading… {done}/{len(jobs)}")
    bar.empty()
    st.success(f"Cached {len(jobs) - failed} files." + (f" {failed} failed." if failed else ""))


# --- actions --------------------------------------------------------------

def network_error(err: Exception) -> None:
    """Friendly message instead of a traceback when an API or image host is down."""
    st.error("Couldn't reach the card servers. Check your connection and try again.")
    st.caption(f"Details: {type(err).__name__}")
    st.button("Try again", type="primary")
    st.stop()


def start_round() -> None:
    """Pick a card that fits the mode/difficulty: random for Endless, the date's card for Daily."""
    run = st.session_state.run
    cards = load_cards()
    rng = random.Random(f"daily-{date.today().isoformat()}") if run.mode == "Daily" else random.Random()
    try:
        with st.spinner("Shuffling the deck…"):
            for _ in range(500):
                card = rng.choice(cards)
                if card["id"] in run.seen:
                    continue
                detail = api.card_detail(card["id"])
                if detail and run.accepts(detail):
                    facts = facts_for(detail["name"], detail, {detail["set"]["id"]})
                    run.start_round(detail, facts, rng)
                    return
    except requests.RequestException as err:
        network_error(err)
    st.error("Couldn't find a card for this difficulty. Check the rarity names in game.py.")
    st.stop()


def new_run() -> None:
    mode = st.session_state.get("mode") or "Endless"
    if mode == "Daily":
        # One daily run per day per session: switching back shows the same card and result.
        daily_runs = st.session_state.setdefault("daily_runs", {})
        today = date.today().isoformat()
        if today not in daily_runs:
            daily_runs[today] = game.Run(difficulty="Easy", mode="Daily")
            st.session_state.run = daily_runs[today]
            start_round()
        st.session_state.run = daily_runs[today]
        return
    difficulty = st.session_state.get("difficulty", "Easy")
    st.session_state.run = game.Run(difficulty=difficulty)
    start_round()


def load_best() -> dict[str, dict[str, int]]:
    """{"Easy": {"score": 3830, "streak": 5}, "Hard": {...}}"""
    if not BEST_FILE.exists():
        return {}
    best = json.loads(BEST_FILE.read_text())
    # Older files stored just the score: {"Easy": 3830}
    return {d: v if isinstance(v, dict) else {"score": v, "streak": 0} for d, v in best.items()}


def save_best() -> None:
    run = st.session_state.run
    if run.mode == "Daily":
        return   # records are for Endless runs
    best = load_best()
    record = best.setdefault(run.difficulty, {"score": 0, "streak": 0})
    if run.score > record["score"] or run.streak > record["streak"]:
        record["score"] = max(record["score"], run.score)
        record["streak"] = max(record["streak"], run.streak)
        BEST_FILE.write_text(json.dumps(best, indent=2))


def submit_guess(name: str) -> None:
    try:
        card_id = card_names(load_cards()).get(name)
        detail = (api.card_detail(card_id) if card_id else None) or {}
    except requests.RequestException:
        detail = {}   # still count the guess; just no free hints
    facts = facts_for(name, detail, sets_by_name(load_cards()).get(name, set()))
    st.session_state.toasts = st.session_state.run.guess(name, facts)
    save_best()


def post_score() -> None:
    """Leaderboard form callback."""
    run = st.session_state.run
    name = st.session_state.get("player_name", "")
    if run.mode == "Daily":
        detail = f"{len(run.round.guesses)} guess{'' if len(run.round.guesses) == 1 else 'es'}"
    else:
        detail = f"{run.streak} streak, {len(run.history)} cards"
    board = leaderboard.board_name(run.mode, run.difficulty)
    run.posted = leaderboard.add(board, name, run.score, detail) or -1


def time_until_tomorrow() -> str:
    now = datetime.now()
    left = datetime.combine(now.date() + timedelta(days=1), datetime.min.time()) - now
    hours, rest = divmod(int(left.total_seconds()), 3600)
    return f"{hours}h {rest // 60}m"


def buy_hint(key: str) -> None:
    st.session_state.run.round.take_hint(st.session_state[key])
    st.session_state[key] = None   # reset the menu


def give_up() -> None:
    st.session_state.run.give_up()


@st.dialog("Give up?")
def confirm_give_up() -> None:
    st.write("This shows the answer, scores 0 for this card and ends your run.")
    keep_col, quit_col = st.columns(2)
    if keep_col.button("Keep playing (Enter)", type="primary", width="stretch"):
        st.rerun()
    if quit_col.button("Yes, give up", width="stretch"):
        give_up()
        st.rerun()


# --- page -----------------------------------------------------------------

if "run" not in st.session_state:
    new_run()

run: game.Run = st.session_state.run
rnd = run.round
cards = load_cards()
names_index = card_names(cards)

for message in st.session_state.pop("toasts", []):
    st.toast(message)

st.markdown(CSS, unsafe_allow_html=True)

with st.sidebar:
    record = load_best().get(run.difficulty, {"score": 0, "streak": 0}) if run.mode == "Endless" else None
    score_col, streak_col = st.columns(2)
    score_col.metric("Score", run.score)
    streak_col.metric("Streak", run.streak)
    if record:
        best_col, best_streak_col = st.columns(2)
        best_col.metric("Best score", record["score"], help=f"Best {run.difficulty} run")
        best_streak_col.metric("Longest streak", record["streak"], help=f"Longest {run.difficulty} streak")
    if run.mode == "Endless":
        st.radio("Difficulty", list(game.DIFFICULTIES), key="difficulty", horizontal=True,
                 on_change=new_run)
        st.button("New run", on_click=new_run, width="stretch")
    else:
        st.caption(f"Daily card for {date.today():%B %d}. Easy rules, no streak bonus. "
                   f"Next card in {time_until_tomorrow()}.")
    with st.expander("Run stats"):
        for label, value in run.stats().items():
            st.write(f"{label}: **{value}**")

title_col, mode_col, board_col, settings_col, help_col = st.columns(
    [9, 3, 1, 1, 1], vertical_alignment="center")
title_col.title(TITLE)
mode_col.segmented_control("Mode", game.MODES, key="mode", default="Endless",
                           label_visibility="collapsed", on_change=new_run, width="stretch")
with board_col.popover("", icon=":material/leaderboard:", help="Leaderboard"):
    board = leaderboard.board_name(run.mode, run.difficulty)
    st.markdown(f"**{board}**")
    entries = leaderboard.top(board)
    if entries:
        st.dataframe(
            [{"#": i, "Name": e["name"], "Score": e["score"], "": e["detail"]}
             for i, e in enumerate(entries, 1)],
            hide_index=True, width="stretch",
        )
    else:
        st.caption("No scores yet. Be the first!")
with settings_col.popover("", icon=":material/settings:", help="Settings"):
    lang = LANGUAGES[st.selectbox("Revealed card language", list(LANGUAGES), key="lang",
                                  help="Language of the full card shown after each round. "
                                       "The art itself is the same in every language.")]
    if lang != "en":
        st.caption("Guesses still use the English card names.")
    source = st.selectbox("Guess list pictures", list(pokedex.PICTURE_SOURCES), key="source")
    background = st.selectbox("Background", list(BACKGROUNDS), key="background")
    st.divider()
    st.caption("Cache all card details and guess-list pictures for the chosen source. "
               "Full card art still downloads as you play.")
    if not PUBLIC and st.button("Download data", width="stretch"):
        prefetch(cards, source)
with help_col.popover("", icon=":material/info:", help="How to play"):
    st.markdown(SCORING_HELP)

apply_background(background)

art_col, play_col = st.columns([1, 1], gap="large")

with art_col:
    if rnd.over:
        try:
            image, shown_lang = full_card(rnd.card["id"], lang)
        except requests.RequestException as err:
            network_error(err)
        st.image(image, width=340)
        if shown_lang != lang:
            st.caption("TCGdex has no art in that language for this card, so it's shown in English.")
    else:
        boxes_json = json.dumps(imaging.load_boxes())
        try:
            art = card_art(rnd.card["id"], lang, boxes_json)
        except requests.RequestException as err:
            network_error(err)
        zoom, pixel = run.view()
        st.image(imaging.reveal(art, zoom, pixel, rnd.focus), width="stretch")

with play_col:
    st.markdown(f"### `{rnd.masked_name()}`")
    if not rnd.over:
        st.caption(f"Guess {len(rnd.guesses) + 1} of {game.MAX_GUESSES}")

    if rnd.wrong_guesses:
        st.write("Wrong: " + ", ".join(rnd.wrong_guesses))

    if rnd.hint_values():
        st.info("  ·  ".join(f"**{label}:** {value}" for label, value in rnd.hint_values()))

    if not rnd.over:
        hint_col, give_up_col = st.columns([3, 1], vertical_alignment="bottom")
        hints = rnd.available_hints()
        hint_key = f"hint-{rnd.started}"
        hint_col.selectbox(
            "Hint", hints, index=None, key=hint_key, label_visibility="collapsed",
            placeholder="Get a hint…" if hints else "No hints left",
            format_func=lambda label: f"Hint: {label.lower()} (-{rnd.hint_price(label)} points)",
            on_change=buy_hint, args=(hint_key,), disabled=not hints,
        )
        if give_up_col.button("Give up", width="stretch"):
            confirm_give_up()

        # Live guess box. Its last value tells us the query; picks are handled once (by seq).
        box_key = f"guess-{rnd.started}"
        value = st.session_state.get(box_key) or {}
        query = value.get("query", "")
        matches = []
        if query:
            results = process.extract(
                query, list(names_index), scorer=fuzz.WRatio,
                processor=utils.default_process, limit=6, score_cutoff=60,
            )
            matches = [{"name": name, "img": picture(name, source), "icon": TRAINER_ICON,
                        "used": name in rnd.guesses} for name, _score, _idx in results]
        value = _guess_box(matches=matches, query=query, key=box_key, default=None) or {}

        pick, seq = value.get("pick"), value.get("seq")
        if pick and st.session_state.get("handled") != (box_key, seq):
            st.session_state.handled = (box_key, seq)
            submit_guess(pick)
            st.rerun()
    else:
        took = game.format_time(rnd.elapsed)
        if rnd.won and run.mode == "Daily":
            n = len(rnd.guesses)
            close = f" (close enough: {game.PARTIAL_CREDIT:.0%} credit)" if rnd.credit < 1 else ""
            st.success(f"**{rnd.answer}!**{close} +{rnd.score} points · "
                       f"{n} guess{'' if n == 1 else 'es'} · {took}")
            st.caption(f"Next daily card in {time_until_tomorrow()}.")
        elif rnd.won:
            n = len(rnd.guesses)
            bonus = []
            if rnd.credit < 1:
                bonus.append(f"close enough, {game.PARTIAL_CREDIT:.0%} credit")
            if run.last_multiplier > 1:
                bonus.append(f"streak ×{run.last_multiplier:.1f}")
            if rnd.score < game.STREAK_MIN:
                bonus.append(f"streak held, cards under {game.STREAK_MIN} points don't grow it")
            extra = f" ({', '.join(bonus)})" if bonus else ""
            st.success(f"**{rnd.answer}!** +{run.last_points} points{extra} · "
                       f"{n} guess{'' if n == 1 else 'es'} · {took}")
            st.button("Next card (Enter)", on_click=start_round, type="primary")
        else:
            reason = "You gave up" if rnd.gave_up else "Out of guesses"
            st.error(f"{reason}. It was **{rnd.answer}** · {took}")
            if run.mode == "Daily":
                st.caption(f"Next daily card in {time_until_tomorrow()}.")
            else:
                st.warning(f"Run over! Final score **{run.score}**, streak **{run.streak}**.")
                st.write("  ·  ".join(f"{label}: **{value}**" for label, value in run.stats().items()))
                st.button("New run  (Enter)", on_click=new_run, type="primary", key="new-run-main")

        # Post to the leaderboard once a run (or the daily card) is done.
        if run.game_over and run.score > 0:
            posted = run.posted
            if posted:
                st.caption(f"Posted! You're #{posted} on the leaderboard." if posted > 0
                           else "Posted, but it didn't make the top 10 this time.")
            else:
                with st.form("post-score", border=False):
                    name_col, post_col = st.columns([3, 1], vertical_alignment="bottom")
                    name_col.text_input("Name for the leaderboard", key="player_name",
                                        max_chars=leaderboard.NAME_LENGTH, placeholder="Your name")
                    post_col.form_submit_button("Post score", on_click=post_score, width="stretch")

        artist = rnd.card.get("illustrator")
        if artist:
            set_name = rnd.card.get("set", {}).get("name", "?")
            st.markdown(f"**Art by {artist}**  \nfrom *{set_name}*")

keyboard_helpers()
