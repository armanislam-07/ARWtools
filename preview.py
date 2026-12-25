"""Shared viewport for the RAW workspace, navigator and neutral comparison."""
from dataclasses import dataclass
from math import sqrt
import tkinter as tk

from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageTk

import design_tokens as tokens
from ui_components import themed


@dataclass(frozen=True)
class Viewport:
    size: tuple[int, int]       # Screen pixels per pane
    box: tuple[float, ...]      # Visible region in preview pixels
    scale: float

    @classmethod
    def fit(cls, size, bounds, zoom, center):
        width, height = size
        available = tuple(max(1, extent) for extent in bounds)
        if zoom == "Fit":
            scale = min(available[0] / width, available[1] / height)
            return cls(tuple(max(1, round(n * scale)) for n in size), (0, 0, width, height), scale)
        scale = int(zoom.rstrip("%")) / 100
        output = tuple(min(limit, max(1, round(n * scale))) for n, limit in zip(size, available))
        w, h = (min(n, shown / scale) for n, shown in zip(size, output))
        # Align to display pixels so odd pane widths don't blur a 100% crop.
        x = min(width - w, max(0, round((center[0] - w / 2) * scale) / scale))
        y = min(height - h, max(0, round((center[1] - h / 2) * scale) / scale))
        return cls(output, (x, y, x + w, y + h), scale)

    @property
    def center(self):
        x, y, right, bottom = self.box
        return (x + right) / 2, (y + bottom) / 2


def rgb_histogram(image, size, palette):
    """Render channel overlaps using one common count scale for all 768 bins."""
    width, height = size
    bins = image.histogram()
    peak = max(1, max(bins))
    mask = Image.new("L", size)
    for channel in range(3):
        layer = Image.new("L", size)
        points = [(0, height)]
        for i, count in enumerate(bins[channel * 256:(channel + 1) * 256]):
            points.append((round(i * (width - 1) / 255), height - round(height * sqrt(count / peak))))
        points.append((width - 1, height))
        ImageDraw.Draw(layer).polygon(points, fill=1 << channel)
        mask = ImageChops.add(mask, layer)
    filled = mask.point(lambda v: 255 if v else 0)
    mask.putpalette(bytes.fromhex("".join(color[1:] for color in tokens.HISTOGRAM_COLORS)))
    chart = Image.new("RGB", size, palette["viewer"])
    guides = ImageDraw.Draw(chart)
    for i in (1, 2, 3):
        x = i * width // 4
        guides.line((x, 0, x, height), fill=palette["divider"])
    chart.paste(mask.convert("RGB"), mask=filled)
    return chart


def scope_canvas(parent):
    return themed(tk.Canvas(parent, width=1, height=tokens.SCOPE_HEIGHT,
                            highlightthickness=0, bd=0), bg="viewer")


class Preview:
    def __init__(self, parent, navigator, histogram, zoom, toggle_before):
        self.navigator, self.histogram, self.zoom = navigator, histogram, zoom
        self.canvas = themed(tk.Canvas(parent, width=1, height=1, bd=0, takefocus=True,
                                      highlightthickness=tokens.FOCUS_BORDER),
                             bg="viewer", highlightbackground="viewer", highlightcolor="focus")
        self.canvas.pack(fill="both", expand=True)
        self.images = ()
        self.center = self.drag = None
        self.canvas.bind("<ButtonPress-1>", self.start_pan)
        self.canvas.bind("<B1-Motion>", self.pan)
        self.canvas.bind("<Double-Button-1>", self.toggle_zoom)
        self.canvas.bind("<space>", lambda _: toggle_before())
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.canvas.bind(f"<{key}>", lambda _, x=dx, y=dy: self.nudge(x, y))
        for event in ("<Button-1>", "<B1-Motion>"):
            navigator.bind(event, self.navigate)
        navigator.bind("<Configure>", self.draw_scopes)
        histogram.bind("<Configure>", self.draw_scopes)

    def show(self, images, name, palette, recenter=False):
        if recenter:
            self.center = None
        changed = (not self.images or not images or self.images[-1] is not images[-1]
                   or self.palette != palette)
        self.images, self.name, self.palette = images, name, palette
        if changed:
            self.draw_scopes()
        self.paint()

    def draw_scopes(self, _event=None):
        for canvas in (self.navigator, self.histogram):
            canvas.delete("all")
            canvas.photo = None
        self.navigator.configure(cursor="hand2" if self.images else "")
        if not self.images:
            return
        image = self.images[-1]
        for canvas in (self.navigator, self.histogram):
            w, h = canvas.winfo_width(), canvas.winfo_height()
            if min(w, h) <= 1:
                continue
            if canvas is self.navigator:
                picture = ImageOps.contain(image, (w, h), Image.Resampling.BILINEAR)
            else:
                picture = rgb_histogram(image, (w, h), self.palette)
            canvas.photo = ImageTk.PhotoImage(picture, master=canvas)
            canvas.create_image(w // 2, h // 2, image=canvas.photo, tags="scope")
        self.outline()

    def outline(self):
        nav = self.navigator
        nav.delete("viewport")
        bounds = nav.bbox("scope")
        if not bounds or not self.center:
            return
        width, height = self.images[-1].size
        if self.view.box == (0, 0, width, height):
            return
        x, y, right, bottom = bounds
        sx, sy = (right - x) / width, (bottom - y) / height
        left, top, end, base = self.view.box
        nav.create_rectangle(x + left * sx, y + top * sy, x + end * sx, y + base * sy,
                             outline=self.palette["accent"], width=tokens.FOCUS_BORDER, tags="viewport")

    def paint(self):
        canvas = self.canvas
        canvas.delete("all")
        self.photos = []
        if not self.images:
            canvas.configure(cursor="")
            return
        count = len(self.images)
        width, height = canvas.winfo_width(), canvas.winfo_height()
        pane = width // count
        caption = tokens.PAIR_CAPTION if count == 2 else 0
        inset = tokens.FOCUS_BORDER + (tokens.VIEWER_INSET // count if self.zoom.get() == "Fit" else 0)
        bounds = pane - 2 * inset, height - caption - 2 * inset
        size = self.images[-1].size
        center = self.center or (size[0] / 2, size[1] / 2)
        self.view = Viewport.fit(size, bounds, self.zoom.get(), center)
        self.center = self.view.center
        cropped = self.view.box != (0, 0, *size)
        canvas.configure(cursor="fleur" if cropped else "")
        for i, image in enumerate(self.images):
            x, y = pane * i + pane // 2, (height + caption) // 2
            if caption:
                canvas.create_text(x, caption // 2, text=self.name if i else "Neutral",
                                   font=tokens.TYPE["label"].tk,
                                   fill=self.palette["accent" if i else "secondary"])
            if self.zoom.get() == "100%":
                picture = image.crop(self.view.box)
            else:
                picture = image.resize(self.view.size, Image.Resampling.LANCZOS, box=self.view.box)
            self.photos.append(ImageTk.PhotoImage(picture, master=canvas))
            canvas.create_image(x, y, image=self.photos[-1], tags="photo")
        self.outline()

    def sample(self, x, y):
        """Read the sRGB preview pixel under the pointer, including either pane."""
        for image, item in zip(self.images, self.canvas.find_withtag("photo")):
            left, top, right, bottom = self.canvas.bbox(item)
            if left <= x < right and top <= y < bottom:
                x0, y0, x1, y1 = self.view.box
                return image.getpixel((int(x0 + (x - left) * (x1 - x0) / (right - left)),
                                       int(y0 + (y - top) * (y1 - y0) / (bottom - top))))
        return None

    def start_pan(self, event):
        self.canvas.focus_set()
        self.drag = (event.x, event.y, self.center) if self.images and self.zoom.get() != "Fit" else None

    def pan(self, event):
        if self.drag and self.images:
            x, y, (cx, cy) = self.drag
            self.center = cx + (x - event.x) / self.view.scale, cy + (y - event.y) / self.view.scale
            self.paint()

    def nudge(self, dx, dy):
        if self.images and self.zoom.get() != "Fit":
            step = tokens.PAN_STEP / self.view.scale
            self.center = self.center[0] + dx * step, self.center[1] + dy * step
            self.paint()
        return "break"

    def toggle_zoom(self, event):
        self.drag = None
        if not self.images:
            return
        if self.zoom.get() == "Fit":
            for item in self.canvas.find_withtag("photo"):
                x, y, right, bottom = self.canvas.bbox(item)
                if x <= event.x < right and y <= event.y < bottom:
                    self.center = (event.x - x) / self.view.scale, (event.y - y) / self.view.scale
                    self.zoom.set("100%")
                    break
        else:
            self.zoom.set("Fit")
        self.paint()

    def navigate(self, event):
        bounds = self.navigator.bbox("scope")
        if not bounds:
            return
        self.canvas.focus_set()
        x, y, right, bottom = bounds
        width, height = self.images[-1].size
        self.center = (event.x - x) * width / (right - x), (event.y - y) * height / (bottom - y)
        if self.zoom.get() == "Fit":
            self.zoom.set("100%")
        self.paint()
