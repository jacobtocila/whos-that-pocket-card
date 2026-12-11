# Who's that Pocket Card?

A guessing game for **Pokémon TCG Pocket** card art, built with Python and Streamlit.

You get a zoomed-in, pixelated crop of a card's illustration. Each wrong guess zooms out and sharpens the picture. Name the Pokémon in 6 guesses or fewer, build a streak, and see how far you can go in endless mode.

<!-- Add a screenshot: save one as docs/screenshot.png and uncomment the line below -->
<!-- ![Gameplay screenshot](docs/screenshot.png) -->

## Features

- **Endless and Daily modes.** Endless keeps going until you miss a card or give up. Daily is one card a day, the same for everyone.
- **Close enough counts.** Naming the right Pokémon but mixing up the "ex" (e.g. "Pikachu" for "Pikachu ex") solves the card for 75% of the points.
- **Leaderboard.** Post your score with a name when a run or your daily card ends.
- **Progressive reveal.** The art starts zoomed in and pixelated, then gets clearer with every wrong guess.
- **Wordle-style name blanks.** Letters in the right position are revealed as you guess (`_ _ k _ _ _ _   ex`).
- **Live guess box.** Fuzzy-matched suggestions (via [rapidfuzz](https://github.com/rapidfuzz/RapidFuzz)) appear as you type, with small Pokémon pictures.
- **Keyboard only.** Arrow keys or Tab to move, Enter to guess, Enter again for the next card.
- **Hints.** Buy the hints you want from a menu, or earn them for free with smart wrong guesses.
- **Two difficulties.** Easy uses regular 1–4 diamond cards. Hard uses full-art star, shiny and crown cards, with harsher zoom and pricier hints.
- **Gets harder over time.** The longer your streak, the more zoomed in and pixelated each new card starts.
- **Artist credit.** Each revealed card shows who illustrated it.
- **Settings.** Revealed-card language, guess-list picture style (Mystery Dungeon portraits, Black/White sprites or HOME renders) and background colour presets for light and dark mode.
- **Offline-friendly cache.** Everything downloaded is saved locally, and a one-click download fetches card data and pictures in advance.

## Requirements

- Python 3.10 or newer (3.11–3.13 recommended; very new versions may not have Streamlit packages yet)
- An internet connection the first time each card or picture loads

## Installation

Clone the repo and set up a virtual environment.

**macOS / Linux**

```bash
git clone https://github.com/<your-username>/whos-that-pocket-card.git
cd whos-that-pocket-card
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/<your-username>/whos-that-pocket-card.git
cd whos-that-pocket-card
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

> If PowerShell refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then try again.

## Running the game

With the virtual environment active:

```bash
streamlit run app.py
```

Streamlit opens the game in your browser (usually at http://localhost:8501).

The first launch downloads the card list and Pokédex, so it takes a moment. To make later rounds instant, open **Settings (gear icon) → Download data** once.

## How to play

1. Look at the cropped, pixelated art.
2. Type a Pokémon's **English** card name into the guess box and press **Enter** (or click a suggestion).
3. A wrong guess sharpens the image, reveals any correctly placed letters, and may earn free hints.
4. Solve it within 6 guesses to move on to the next card. Missing a card, or giving up, ends the run.

### Keyboard controls

| Key | Action |
|---|---|
| Type | Search card names |
| ↑ / ↓ or Tab / Shift+Tab | Move through suggestions |
| Enter | Guess the highlighted name |
| Esc | Clear the guess box |
| Enter (after a round) | Next card / New run |

## Scoring

**Card value by guess number**

| Solved on guess | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| Points | 1000 | 700 | 500 | 350 | 250 | 150 |

**Paid hints** (choose any from the hint menu)

| Hint | Easy | Hard |
|---|---|---|
| Set | 75 | 125 |
| Stage | 75 | 125 |
| HP | 100 | 150 |
| Type | 125 | 200 |
| Generation | 150 | 225 |
| Attack | 250 | 375 |

- A card never drops below 0 points.
- **Free hints.** A wrong guess that shares something with the answer (type, stage, generation, evolution family or set) reveals it for free.
- **Streak multiplier.** Each card in your streak adds +10% to the next card's points, up to ×2. A clean one-shot is worth 1000, or up to 2000 with a full streak.
- **Streak growth.** Only cards worth at least 200 points grow the streak. A lower-scoring correct guess keeps your streak where it is.
- **Close enough:** "Pikachu" for "Pikachu ex" (or the other way round) solves the card for 75% of its points.
- **Daily mode:** Easy rules, no streak multiplier, no extra zoom.
- **Records.** Easy and Hard each keep their own best score and longest streak (saved in `best_scores.json`).

All of these numbers are constants at the top of `game.py`, and the in-game info panel updates automatically if you change them.

## Hosting for other players

Everything (game logic, scoring, the leaderboard) runs on the computer hosting the app, so players can only post a name, never a made-up score.

- Set `POCKET_CARD_PUBLIC=1` before `streamlit run app.py` to hide the bulk **Download data** button from visitors.
- The leaderboard lives in `leaderboard.json` on the host. Only the host can edit it directly.
- `best_scores.json` and `leaderboard.json` are shared by everyone using that server, and Daily progress is kept per browser session.

## Tuning the art crop (`crop_tool.py`)

The game crops the illustration out of each card using boxes stored in `art_boxes.json`. It also smudges out the "Evolves from…" and "Mega-Evolved form of…" banners, so they can't give the answer away. To adjust these boxes:

```bash
python crop_tool.py
```

- Pick a box to edit: **Art window**, **Evolves text**, **Evolves picture** or **Mega text** (✓ = saved).
- Drag edges or corners to resize, or drag inside the box to move it. Arrow keys nudge it 1px, and Shift + arrows resize.
- **R** loads another random card to check that the box fits, **N** jumps to the next unsaved box, and **S** saves.
- The preview on the right shows exactly what the game will crop.

The crop tool uses tkinter, which ships with most Python installs. On some Linux distros you may need `sudo apt install python3-tk`.

## Project structure

```
whos-that-pocket-card/
├── app.py              # Streamlit UI: layout, settings, guess handling
├── game.py             # Game rules: rounds, runs, scoring, hints, streaks
├── api.py              # TCGdex client with a disk cache
├── imaging.py          # Cropping, banner smudging, zoom + pixelate
├── pokedex.py          # Pokédex numbers and guess-list pictures
├── leaderboard.py      # Top-10 boards saved to leaderboard.json
├── crop_tool.py        # Desktop tool for setting art_boxes.json
├── guess_box/
│   └── index.html      # Custom Streamlit component: live, keyboard-friendly guess box
├── requirements.txt
└── README.md
```

Files created while you play (worth adding to `.gitignore`):

```
.cache/              # Downloaded API responses and images
best_scores.json     # Best score + longest streak per difficulty
leaderboard.json     # Top 10 per board (Endless · Easy, Endless · Hard, Daily · <date>)
.venv/               # Virtual environment
__pycache__/
```

Keep `art_boxes.json` in the repo if you've tuned it, so others get your crop settings.

## Data sources and credits

- **Card data and art:** [TCGdex](https://tcgdex.dev), a free, open Pokémon TCG API with TCG Pocket support.
- **Mystery Dungeon-style portraits:** the artists of [PMDCollab SpriteCollab](https://sprites.pmdcollab.org). These portraits are fan-made, so please keep this credit.
- **Game sprites and HOME renders:** [PokeAPI/sprites](https://github.com/PokeAPI/sprites).
- **Pokédex numbers:** [PokeAPI](https://pokeapi.co).

## Disclaimer

This is an unofficial fan project, made for fun and learning. It is not affiliated with, endorsed by, or connected to Nintendo, Creatures Inc., GAME FREAK inc., The Pokémon Company or DeNA. Pokémon and all related names, characters and card artwork are trademarks and © of their respective owners. Card images are loaded from TCGdex at runtime and are not distributed with this repository.

## License

<!-- Pick a license (MIT is a common choice for small projects) and add a LICENSE file. -->
TBD
