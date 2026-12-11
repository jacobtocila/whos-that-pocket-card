"""Core game rules. Pure Python: no Streamlit, no network."""

import random
import time
from dataclasses import dataclass, field

MAX_GUESSES = 6
GUESS_POINTS = [1000, 700, 500, 350, 250, 150]   # card value when solved on guess 1, 2, 3...
STREAK_STEP = 0.1       # +10% per card already solved in a row...
STREAK_CAP = 2.0        # ...up to x2
STREAK_MIN = 200        # a solved card must score at least this to grow the streak (else it holds)
STREAK_BLUR = 0.1       # each card in the streak makes the image 10% harder (zoom + pixels)...
STREAK_BLUR_CAP = 2.0   # ...up to 2x as hard
# Paid hints and their price (Easy), cheapest first. Priced by how much they narrow things down;
# a card never drops below 0 points.
HINT_PRICES = {"Set": 75, "Stage": 75, "HP": 100, "Type": 125, "Generation": 150, "Attack": 250}
EX_SUFFIX = " ex"
PARTIAL_CREDIT = 0.75   # right Pokémon but missed (or added) the "ex": 75% of the points
MODES = ["Endless", "Daily"]
STAGES = {"Basic": "Basic", "Stage1": "Stage 1", "Stage2": "Stage 2"}

DIAMONDS = ["One Diamond", "Two Diamond", "Three Diamond", "Four Diamond"]
FULL_ART = ["One Star", "Two Star", "Three Star", "One Shiny", "Two Shiny", "Crown"]
ALL_RARITIES = DIAMONDS + FULL_ART


@dataclass(frozen=True)
class Difficulty:
    rarities: tuple[str, ...]
    zoom: tuple[float, ...]   # visible fraction of the art, one per guess
    pixel: tuple[int, ...]    # pixel block size, one per guess
    hint_scale: float = 1.0   # multiplies every hint price


DIFFICULTIES = {
    "Easy": Difficulty(tuple(DIAMONDS),
                       zoom=(0.25, 0.35, 0.5, 0.65, 0.8, 1.0),
                       pixel=(24, 16, 10, 6, 3, 1)),
    "Hard": Difficulty(tuple(FULL_ART),
                       zoom=(0.15, 0.22, 0.32, 0.45, 0.65, 1.0),
                       pixel=(32, 24, 16, 10, 5, 1),
                       hint_scale=1.5),
}


def split_ex(name: str) -> tuple[str, str]:
    """'Pikachu ex' -> ('Pikachu', ' ex'); 'Pikachu' -> ('Pikachu', '')."""
    if name.endswith(EX_SUFFIX):
        return name[: -len(EX_SUFFIX)], EX_SUFFIX
    return name, ""


def credit_for(guess: str, answer: str) -> float:
    """1.0 for the exact name, PARTIAL_CREDIT for 'Pikachu' vs 'Pikachu ex', else 0."""
    if guess.lower() == answer.lower():
        return 1.0
    if split_ex(guess)[0].lower() == split_ex(answer)[0].lower():
        return PARTIAL_CREDIT
    return 0.0


def shared_facts(answer: dict, guess: dict, guess_name: str) -> list[tuple[str, str]]:
    """Free hints a wrong guess earns: (label, what to show) for everything it has in common.

    A "facts" dict looks like:
    {"types": [...], "stage": "Stage1", "generation": 1, "family": "magnemite", "sets": {"A1"}}
    """
    shared = []
    if set(answer.get("types", [])) & set(guess.get("types", [])):
        shared.append(("Type", ", ".join(answer["types"])))
    if answer.get("stage") and answer.get("stage") == guess.get("stage"):
        shared.append(("Stage", STAGES.get(answer["stage"], answer["stage"])))
    if answer.get("generation") and answer.get("generation") == guess.get("generation"):
        shared.append(("Generation", f"Gen {answer['generation']}"))
    if answer.get("family") and answer.get("family") == guess.get("family"):
        shared.append(("Family", f"Same family as {guess_name}"))
    if answer.get("sets", set()) & guess.get("sets", set()):
        shared.append(("Set", answer["set_name"]))
    return shared


@dataclass
class Round:
    card: dict                      # full English card detail from the API
    focus: tuple[float, float]      # where the zoom is centred (0-1 across the art)
    facts: dict = field(default_factory=dict)            # the answer's facts (see shared_facts)
    hint_scale: float = 1.0                              # from the difficulty
    notes: dict[str, str] = field(default_factory=dict)  # text for free hints
    guesses: list[str] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)     # hint labels shown, in order
    paid: set[str] = field(default_factory=set)         # the ones that cost points
    revealed: set[int] = field(default_factory=set)     # letter positions shown in the blanks
    gave_up: bool = False
    started: float = field(default_factory=time.monotonic)
    finished: float | None = None

    @property
    def answer(self) -> str:
        return self.card["name"]

    @property
    def won(self) -> bool:
        return self.credit > 0

    @property
    def credit(self) -> float:
        """1.0 = exact name, PARTIAL_CREDIT = right Pokémon but ex mixed up, 0 = not solved."""
        return max((credit_for(g, self.answer) for g in self.guesses), default=0.0)

    @property
    def over(self) -> bool:
        return self.won or self.gave_up or len(self.guesses) >= MAX_GUESSES

    @property
    def wrong_guesses(self) -> list[str]:
        return [g for g in self.guesses if credit_for(g, self.answer) == 0]

    @property
    def stage(self) -> int:
        """0 = most zoomed/pixelated, MAX_GUESSES - 1 = the full, clear art."""
        return MAX_GUESSES - 1 if self.over else len(self.guesses)

    @property
    def elapsed(self) -> float:
        end = self.finished or time.monotonic()
        return end - self.started

    @property
    def score(self) -> int:
        """Card points before the streak multiplier. Never below 0."""
        if not self.won:
            return 0
        spent = sum(self.hint_price(label) for label in self.paid)
        return round(max(0, GUESS_POINTS[len(self.guesses) - 1] - spent) * self.credit)

    def _finish(self) -> None:
        if self.over and self.finished is None:
            self.finished = time.monotonic()

    def guess(self, name: str, guess_facts: dict | None = None) -> list[str]:
        """Make a guess. Returns a message for each free hint it earned."""
        if self.over or name in self.guesses:
            return []
        self.guesses.append(name)

        # Wordle-style: letters in the right spot get revealed.
        answer_base, _ = split_ex(self.answer)
        guess_base, _ = split_ex(name)
        for i, (a, g) in enumerate(zip(answer_base.lower(), guess_base.lower())):
            if a == g:
                self.revealed.add(i)

        self._finish()

        # Free hints: anything a wrong guess has in common with the answer gets revealed.
        messages = []
        if not self.over and guess_facts:
            for label, text in shared_facts(self.facts, guess_facts, name):
                if label not in self.hints:
                    self.hints.append(label)
                    self.notes[label] = text
                    messages.append(f"Free hint! {label}: {text}")
        return messages

    def give_up(self) -> None:
        self.gave_up = True
        self._finish()

    def masked_name(self) -> str:
        """'_ _ k _ _ _ _   ex' style blanks."""
        base, suffix = split_ex(self.answer)
        show_all = self.over
        parts = []
        for i, ch in enumerate(base):
            if ch == " ":
                parts.append(" ")
            elif not ch.isalnum() or show_all or i in self.revealed:
                parts.append(ch)
            else:
                parts.append("_")
        return " ".join(parts) + ("   ex" if suffix else "")

    # --- hints ---------------------------------------------------------

    def hint_price(self, label: str) -> int:
        return int(HINT_PRICES[label] * self.hint_scale / 25 + 0.5) * 25   # nearest 25

    def available_hints(self) -> list[str]:
        """Paid hints not shown yet (free hints already earned are left out)."""
        return [] if self.over else [label for label in HINT_PRICES if label not in self.hints]

    def take_hint(self, label: str) -> None:
        if label in self.available_hints():
            self.hints.append(label)
            self.paid.add(label)

    def hint_values(self) -> list[tuple[str, str]]:
        card = self.card
        attacks = card.get("attacks") or []
        values = {
            "Type": ", ".join(card.get("types") or []) or "?",
            "HP": str(card.get("hp", "?")),
            "Attack": attacks[0]["name"] if attacks else "(no attacks)",
            "Set": card.get("set", {}).get("name", "?"),
            "Stage": STAGES.get(card.get("stage"), card.get("stage") or "?"),
            "Generation": f"Gen {self.facts['generation']}" if self.facts.get("generation") else "?",
        }
        values.update(self.notes)   # free hints show what they matched on
        return [(label, values[label]) for label in self.hints]


@dataclass
class Run:
    """Endless: keep going until you miss a card or give up. Daily: one card, no streak bonuses."""
    difficulty: str = "Easy"
    mode: str = "Endless"
    score: int = 0
    streak: int = 0
    round: Round | None = None
    history: list[Round] = field(default_factory=list)   # finished rounds, for stats
    last_points: int = 0          # points the last solved card added (with multiplier)
    last_multiplier: float = 1.0
    seen: set[str] = field(default_factory=set)   # card ids already played this run
    posted: int = 0               # leaderboard place once posted (-1 = posted, not top 10)

    @property
    def game_over(self) -> bool:
        if self.round is None or not self.round.over:
            return False
        return self.mode == "Daily" or not self.round.won

    @property
    def multiplier(self) -> float:
        """Streak bonus for the next solved card (none in Daily)."""
        if self.mode == "Daily":
            return 1.0
        return min(1 + STREAK_STEP * self.streak, STREAK_CAP)

    @property
    def settings(self) -> Difficulty:
        return DIFFICULTIES[self.difficulty]

    @property
    def blur(self) -> float:
        """How much harder the image is than normal, from the streak (1.0 = normal)."""
        if self.mode == "Daily":
            return 1.0
        return min(1 + STREAK_BLUR * self.streak, STREAK_BLUR_CAP)

    def view(self) -> tuple[float, int]:
        """(zoom, pixel size) for the current guess, made harder by the streak."""
        stage = self.round.stage
        zoom, pixel = self.settings.zoom[stage], self.settings.pixel[stage]
        if self.round.over:
            return zoom, pixel
        return zoom / self.blur, max(1, round(pixel * self.blur))

    def accepts(self, card: dict) -> bool:
        return card.get("category") == "Pokemon" and card.get("rarity") in self.settings.rarities

    def start_round(self, card: dict, facts: dict, rng: random.Random | None = None) -> None:
        """`rng` lets Daily pick the same zoom spot for everyone."""
        rng = rng or random.Random()
        focus = (rng.uniform(0.3, 0.7), rng.uniform(0.3, 0.7))
        self.seen.add(card["id"])
        self.round = Round(card=card, focus=focus, facts=facts, hint_scale=self.settings.hint_scale)

    def _settle(self) -> None:
        if self.round.over and not any(r is self.round for r in self.history):
            self.history.append(self.round)
            if self.round.won:
                self.last_multiplier = self.multiplier
                self.last_points = round(self.round.score * self.last_multiplier)
                self.score += self.last_points
                if self.round.score >= STREAK_MIN:   # lower-scoring solves keep the streak as is
                    self.streak += 1

    def guess(self, name: str, guess_facts: dict | None = None) -> list[str]:
        messages = self.round.guess(name, guess_facts)
        self._settle()
        return messages

    def give_up(self) -> None:
        self.round.give_up()
        self._settle()

    def stats(self) -> dict[str, str]:
        solved = [r for r in self.history if r.won]
        stats = {
            "Cards seen": str(len(self.history)),
            "Solved": str(len(solved)),
            "Hints bought": str(sum(len(r.paid) for r in self.history)),
        }
        if solved:
            stats["Avg guesses"] = str(round(sum(len(r.guesses) for r in solved) / len(solved)))
            stats["Fastest"] = format_time(min(r.elapsed for r in solved))
        return stats


def format_time(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}m {secs}s" if minutes else f"{secs}s"
