"""Set the art window and spoiler boxes for regular (1-4 diamond) cards.  Run:  python crop_tool.py

- Pick which box to edit (✓ = saved in art_boxes.json, · = still the starting guess):
  Art window, Evolves text, Evolves picture, Mega text.
- Drag an edge/corner to resize, drag inside to move. Arrow keys nudge 1px, Shift+arrows resize.
- R: another random card (one that has the banner, when editing a banner box).
- N: jump to the next box that isn't saved yet.
- S / Save: write the box to art_boxes.json. The game uses it from the next round.
The preview shows exactly what the game will see: banners smudged, art cropped.
"""

import random
import tkinter as tk
from io import BytesIO

from PIL import Image, ImageTk

import api
import game
import imaging

DISPLAY_HEIGHT = 760   # how tall the card is drawn on screen
GRAB = 8               # how close (px) you need to be to grab an edge
PREVIEW_WIDTH = 360
COLOURS = {"art": "#ff2d55", "evolves": "#ffcc00", "evolves_pic": "#ff9500", "mega": "#34c8ff"}
STARTING_BOXES = {     # first guesses for boxes nobody has saved yet
    "art": list(imaging.DEFAULT_BOX),
    "evolves": [0.13, 0.11, 0.55, 0.135],
    "evolves_pic": [0.075, 0.11, 0.13, 0.15],
    "mega": [0.55, 0.11, 0.925, 0.17],
}


class CropTool:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.cards = api.card_list()
        self.layer = tk.StringVar(value="art")
        self.boxes = self.saved_or_default()   # working copy: layer -> box
        self.card = None
        self.drag = None   # (edges being dragged, start x, start y, start box)

        top = tk.Frame(root)
        top.pack(fill="x", pady=4)
        self.layer_buttons = {}
        for layer in imaging.LAYERS:
            button = tk.Radiobutton(top, value=layer, variable=self.layer, fg=COLOURS[layer],
                                    command=self.change_layer)
            button.pack(side="left", padx=4)
            self.layer_buttons[layer] = button
        tk.Button(top, text="Save (S)", command=self.save).pack(side="right", padx=4)
        tk.Button(top, text="Next unsaved (N)", command=self.next_unsaved).pack(side="right", padx=4)
        tk.Button(top, text="Random card (R)", command=self.load_random).pack(side="right", padx=4)

        main = tk.Frame(root)
        main.pack()
        self.canvas = tk.Canvas(main, highlightthickness=0, cursor="crosshair")
        self.canvas.pack(side="left")
        self.preview = tk.Label(main)
        self.preview.pack(side="left", padx=12, anchor="n")

        self.output = tk.Label(root, font=("Consolas", 13))
        self.output.pack(anchor="w", padx=10, pady=4)

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", lambda e: self.update_preview())
        self.canvas.bind("<Motion>", self.on_hover)
        root.bind("r", lambda e: self.load_random())
        root.bind("n", lambda e: self.next_unsaved())
        root.bind("s", lambda e: self.save())
        for key, d in {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}.items():
            root.bind(f"<{key}>", lambda e, d=d: self.nudge(*d, resize=False))
            root.bind(f"<Shift-{key}>", lambda e, d=d: self.nudge(*d, resize=True))

        self.refresh_labels()
        self.load_random()

    # --- saved state -----------------------------------------------------------

    @staticmethod
    def saved_or_default() -> dict[str, list[float]]:
        saved = imaging.load_boxes()
        return {layer: list(saved.get(layer, STARTING_BOXES[layer])) for layer in imaging.LAYERS}

    def refresh_labels(self) -> None:
        saved = imaging.load_boxes()
        for layer, label in imaging.LAYERS.items():
            self.layer_buttons[layer].config(text=f"{label} {'✓' if layer in saved else '·'}")

    # --- switching -------------------------------------------------------------

    def change_layer(self) -> None:
        if self.card and self.fits(self.card):
            self.redraw()
        else:
            self.load_random()

    def next_unsaved(self) -> None:
        """Go to the next box (after the current one) that isn't in art_boxes.json."""
        layers = list(imaging.LAYERS)
        start = layers.index(self.layer.get())
        saved = imaging.load_boxes()
        for layer in layers[start + 1:] + layers[:start + 1]:
            if layer not in saved:
                self.layer.set(layer)
                self.change_layer()
                return
        self.output.config(text="Everything is saved.")

    # --- loading ---------------------------------------------------------------

    def fits(self, card: dict) -> bool:
        """A regular Pokémon card that has the banner we're editing (if any)."""
        layer = self.layer.get()
        return (card.get("rarity") in game.DIAMONDS
                and card.get("category") == "Pokemon"
                and (layer == "art" or layer in imaging.banners_on(card)))

    def random_card(self) -> dict | None:
        self.root.title("Crop tool: looking for a card…")
        self.root.update()
        for _ in range(400):
            card = api.card_detail(random.choice(self.cards)["id"])
            if card and self.fits(card):
                return card
        return None

    def load_random(self) -> None:
        card = self.random_card()
        if card is None:
            self.root.title(f"Crop tool: no card with a {imaging.LAYERS[self.layer.get()]} found")
            self.output.config(text="No matching card. Press N to skip, or try R again.")
            return
        self.card = card
        self.card_img = Image.open(BytesIO(api.card_image(card["id"]))).convert("RGB")
        scale = DISPLAY_HEIGHT / self.card_img.height
        self.w, self.h = int(self.card_img.width * scale), DISPLAY_HEIGHT

        self.photo = ImageTk.PhotoImage(self.card_img.resize((self.w, self.h), Image.LANCZOS))
        self.canvas.config(width=self.w, height=self.h)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        self.root.title(f"Crop tool: {card['name']} ({card['id']}, {card['rarity']})")
        self.redraw()
        self.update_preview()

    # --- mouse -----------------------------------------------------------------

    @property
    def box(self) -> list[float]:
        return self.boxes[self.layer.get()]

    def edges_at(self, x: float, y: float) -> str:
        """Which edges are under the mouse: any of 'l', 't', 'r', 'b', or 'move', or ''."""
        left, top, right, bottom = (v * s for v, s in zip(self.box, (self.w, self.h, self.w, self.h)))
        in_x = left - GRAB < x < right + GRAB
        in_y = top - GRAB < y < bottom + GRAB
        edges = ""
        if in_y and abs(x - left) < GRAB:
            edges += "l"
        if in_y and abs(x - right) < GRAB:
            edges += "r"
        if in_x and abs(y - top) < GRAB:
            edges += "t"
        if in_x and abs(y - bottom) < GRAB:
            edges += "b"
        if not edges and left < x < right and top < y < bottom:
            return "move"
        return edges

    def on_hover(self, event) -> None:
        edges = self.edges_at(event.x, event.y)
        cursors = {"l": "sb_h_double_arrow", "r": "sb_h_double_arrow",
                   "t": "sb_v_double_arrow", "b": "sb_v_double_arrow", "move": "fleur"}
        cursor = "sizing" if len(edges) == 2 and edges != "move" else cursors.get(edges, "crosshair")
        self.canvas.config(cursor=cursor)

    def on_press(self, event) -> None:
        self.drag = (self.edges_at(event.x, event.y), event.x, event.y, self.box.copy())

    def on_drag(self, event) -> None:
        if not self.drag or not self.drag[0]:
            return
        edges, x0, y0, start = self.drag
        self.apply(edges, (event.x - x0) / self.w, (event.y - y0) / self.h, start)

    def nudge(self, dx: int, dy: int, resize: bool) -> None:
        self.apply("rb" if resize else "move", dx / self.w, dy / self.h, self.box.copy())
        self.update_preview()

    def apply(self, edges: str, dx: float, dy: float, start: list[float]) -> None:
        left, top, right, bottom = start
        if edges == "move":
            dx = min(max(dx, -left), 1 - right)    # keep the box on the card
            dy = min(max(dy, -top), 1 - bottom)
            left, right, top, bottom = left + dx, right + dx, top + dy, bottom + dy
        else:
            min_size = 0.01
            if "l" in edges:
                left = min(max(left + dx, 0), right - min_size)
            if "r" in edges:
                right = max(min(right + dx, 1), left + min_size)
            if "t" in edges:
                top = min(max(top + dy, 0), bottom - min_size)
            if "b" in edges:
                bottom = max(min(bottom + dy, 1), top + min_size)
        self.boxes[self.layer.get()] = [left, top, right, bottom]
        self.redraw()

    # --- drawing ---------------------------------------------------------------

    def redraw(self) -> None:
        self.canvas.delete("box")
        active = self.layer.get()
        for layer in imaging.LAYERS:
            if layer != active and layer != "art" and layer not in imaging.banners_on(self.card):
                continue   # don't show banner boxes on cards without that banner
            x1, y1, x2, y2 = (v * s for v, s in zip(self.boxes[layer], (self.w, self.h, self.w, self.h)))
            colour = COLOURS[layer]
            if layer == active:
                self.canvas.create_rectangle(x1, y1, x2, y2, outline=colour, width=2, tags="box")
                for x, y in [(x1, y1), (x2, y1), (x1, y2), (x2, y2)]:
                    self.canvas.create_rectangle(x - 4, y - 4, x + 4, y + 4, fill=colour,
                                                 outline="white", tags="box")
            else:
                self.canvas.create_rectangle(x1, y1, x2, y2, outline=colour, dash=(4, 3), tags="box")
        self.output.config(text=self.box_text())

    def update_preview(self) -> None:
        """What the game will see: banners smudged, then the art box cropped."""
        img = self.card_img.copy()
        for banner in imaging.banners_on(self.card):
            imaging.smudge(img, self.boxes[banner])
        w, h = img.size
        left, top, right, bottom = self.boxes["art"]
        art = img.crop((int(left * w), int(top * h), int(right * w), int(bottom * h)))
        art.thumbnail((PREVIEW_WIDTH, PREVIEW_WIDTH * 2))
        self.preview_photo = ImageTk.PhotoImage(art)
        self.preview.config(image=self.preview_photo)

    def box_text(self) -> str:
        values = ", ".join(f"{v:.3f}" for v in self.box)
        return f"{imaging.LAYERS[self.layer.get()]}: ({values})"

    def save(self) -> None:
        boxes = imaging.load_boxes()
        boxes[self.layer.get()] = [round(v, 4) for v in self.box]
        imaging.save_boxes(boxes)
        self.refresh_labels()
        self.output.config(text=self.box_text() + "   ✓ saved")


if __name__ == "__main__":
    root = tk.Tk()
    CropTool(root)
    root.mainloop()
