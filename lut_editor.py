"""Interactive sRGB LUT builder."""
from functools import partial
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

from PIL import Image, ImageFilter, ImageOps, ImageTk

import design_tokens as tokens
from develop import write_output
from grade import LUT_SIZE, STYLES, color_grid, custom_lut, save_cube
from ui_components import apply_colors, button, divider, frame, label, modal, select, themed


class LutEditor:
    def __init__(self, parent, trigger, palette, image, looks, base, settings, on_save):
        self.dialog, self.dismiss = modal(parent, "Create New LUT", trigger)
        dialog = self.dialog
        dialog.resizable(True, True)
        dialog.minsize(*tokens.WINDOW_MINIMUM)
        width, height = [min(limit, max(minimum, current)) for limit, minimum, current in zip(
            tokens.LUT_EDITOR_SIZE, tokens.WINDOW_MINIMUM, (parent.winfo_width(), parent.winfo_height()))]
        dialog.geometry(f"{width}x{height}+{max(0, parent.winfo_rootx() + (parent.winfo_width()-width)//2)}"
                        f"+{max(0, parent.winfo_rooty() + (parent.winfo_height()-height)//2)}")
        self.image, self.palette, self.on_save = image, palette, on_save
        self.grid = color_grid()
        self.base = tk.StringVar(dialog, base)
        self.mode = "Pair" if image.height > image.width else "Split"
        self.split = .5
        self.pending = None
        self.values = {}
        space = tokens.SPACE
        top = frame(dialog)
        top.pack(fill="x", pady=(0, space[4]))
        label(top, "Create New LUT", kind="page").pack(side="left")
        label(top, f"sRGB   /   {LUT_SIZE}³   /   .cube", color="secondary", kind="metadata").pack(side="right")
        bottom = frame(dialog)
        bottom.pack(side="bottom", fill="x", pady=(space[4], 0))
        button(bottom, "Save & apply…", self.save, primary=True).pack(side="right")
        button(bottom, "Cancel", self.dismiss).pack(side="right", padx=space[2])
        label(bottom, "Exposure and white balance stay with the photo.", color="secondary").pack(side="left")
        divider(dialog).pack(side="bottom", fill="x", pady=(space[4], 0))
        rail = frame(dialog, width=tokens.LUT_RAIL_WIDTH)
        rail.pack(side="right", fill="y", padx=(space[5], 0))
        rail.pack_propagate(False)
        header = frame(rail)
        header.pack(fill="x")
        label(header, "Starting look", kind="section").pack(side="left")
        button(header, "Reset", self.reset, width=0).pack(side="right")
        self.looks = looks
        picker = select(rail, self.base, looks)
        picker.pack(fill="x", pady=space[2])
        picker.bind("<<ComboboxSelected>>", self.schedule)
        for key, title, low, default in (
                ("strength", "Strength", 0, 100), ("contrast", "Contrast", -100, 0),
                ("fade", "Fade", 0, 0), ("saturation", "Saturation", -100, 0),
                ("warmth", "Warmth", -100, 0), ("tint", "Tint", -100, 0)):
            if key in ("contrast", "saturation"):
                divider(rail).pack(fill="x", pady=space[2])
            row = frame(rail)
            row.pack(fill="x", expand=True)
            label(row, title, kind="label").pack(side="left")
            value = tk.IntVar(dialog, settings.get(key, default))
            self.values[key] = value
            readout = label(row, kind="mono", color="accent")
            readout.pack(side="right")
            def update(*_, var=value, field=readout, name=key):
                n = var.get()
                field.configure(text=f"{n}%" if name == "strength" else f"{n:+d}" if n else "0")
            update()
            value.trace_add("write", update)
            scale = tk.Scale(rail, from_=low, to=100, variable=value, orient="horizontal",
                             command=self.schedule, showvalue=False, takefocus=True,
                             highlightthickness=tokens.FOCUS_BORDER, bd=0)
            themed(scale, bg="panel", troughcolor="control", activebackground="accent",
                   highlightbackground="panel", highlightcolor="focus").pack(fill="x")
        bar = frame(dialog)
        bar.pack(fill="x", pady=(0, space[2]))
        label(bar, "Preview", kind="section").pack(side="left")
        self.buttons = {}
        for name in ("Edited", "Pair", "Split", "Neutral"):
            control = button(bar, name, partial(self.compare, name), width=0)
            control.pack(side="right", padx=(space[1], 0))
            self.buttons[name] = control
        self.canvas = themed(tk.Canvas(dialog, width=1, height=1, takefocus=True,
                                       highlightthickness=tokens.FOCUS_BORDER),
                             bg="viewer", highlightbackground="viewer", highlightcolor="focus")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.schedule)
        for event in ("<Button-1>", "<B1-Motion>"):
            self.canvas.bind(event, self.drag)
        for key, step in (("Left", -.05), ("Right", .05)):
            self.canvas.bind(f"<{key}>", lambda _, delta=step: self.move(self.split + delta))
        apply_colors(dialog, palette)
        self.compare(self.mode)
        dialog.bind("<Destroy>", self.cleanup)
        picker.focus_set()

    def cleanup(self, event):
        if event.widget is self.dialog and self.pending is not None:
            self.dialog.after_cancel(self.pending)

    def reset(self):
        for key, value in self.values.items():
            value.set(100 if key == "strength" else 0)
        self.schedule()

    def settings(self):
        return {key: value.get() for key, value in self.values.items()}

    def table(self):
        index = self.looks.index(self.base.get())
        style = STYLES[index - 1][2] if index else None
        return custom_lut(self.grid, style, **self.settings())

    def schedule(self, *_):
        if self.pending is None:
            self.pending = self.dialog.after(tokens.LUT_REFRESH_MS, self.render)

    def render(self):
        self.pending = None
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if min(w, h) <= 2 * tokens.FOCUS_BORDER:
            return
        bounds = w - 2 * tokens.FOCUS_BORDER, h - 2 * tokens.FOCUS_BORDER
        if self.mode == "Pair":
            bounds = (bounds[0] - tokens.SPACE[2]) // 2, bounds[1] - tokens.SPACE[6]
        if min(bounds) < 1:
            return
        if getattr(self, "bounds", None) != bounds:
            self.bounds = bounds
            self.original = ImageOps.contain(self.image, bounds, Image.Resampling.LANCZOS)
        self.x = (w - self.original.width) // 2
        self.y = (h - self.original.height) // 2
        self.edited = self.original.filter(ImageFilter.Color3DLUT(LUT_SIZE, self.table().ravel()))
        self.paint()

    def compare(self, mode):
        self.mode = mode
        for name, control in self.buttons.items():
            control.configure(style="Primary.TButton" if name == mode else "Studio.TButton")
        self.canvas.configure(cursor="sb_h_double_arrow" if mode == "Split" else "")
        self.schedule()

    def drag(self, event):
        self.canvas.focus_set()
        if hasattr(self, "original"):
            self.move((event.x - self.x) / self.original.width)

    def move(self, fraction):
        if self.mode == "Split":
            self.split = min(1, max(0, fraction))
            self.paint()

    def paint(self):
        if not hasattr(self, "edited"):
            return
        canvas = self.canvas
        canvas.delete("all")
        mode = self.mode
        if mode == "Pair":
            self.pair = []
            gap = tokens.SPACE[2]
            y = self.y - tokens.SPACE[3]
            for offset, (title, picture) in enumerate((("Neutral", self.original), ("Edited", self.edited))):
                x = self.x + (offset - .5) * (picture.width + gap)
                self.pair.append(ImageTk.PhotoImage(picture, master=canvas))
                canvas.create_image(x, y, image=self.pair[-1], anchor="nw")
                canvas.create_text(x + picture.width / 2, y + picture.height + tokens.SPACE[3],
                                   text=title, font=tokens.TYPE["label"].tk,
                                   fill=self.palette["accent" if offset else "secondary"])
            return
        picture = self.original if mode == "Neutral" else self.edited
        if mode == "Split":
            cut = round(self.split * picture.width)
            picture = picture.copy()
            picture.paste(self.original.crop((0, 0, cut, picture.height)), (0, 0))
        self.photo = ImageTk.PhotoImage(picture, master=canvas)
        canvas.create_image(self.x, self.y, image=self.photo, anchor="nw")
        if mode == "Split":
            x, y = self.x + cut, self.y + picture.height // 2
            canvas.create_line(x, self.y, x, self.y + picture.height,
                               fill=self.palette["text"], width=tokens.FOCUS_BORDER)
            r = tokens.ICON_SIZE
            canvas.create_oval(x-r, y-r, x+r, y+r, fill=self.palette["panel"], outline=self.palette["text"])
            canvas.create_text(x, y, text="↔", fill=self.palette["text"], font=tokens.TYPE["section"].tk)

    def save(self):
        path = filedialog.asksaveasfilename(parent=self.dialog, title="Save LUT",
            initialfile=self.base.get() + " Custom.cube", defaultextension=".cube",
            filetypes=[("3D LUT", "*.cube")])
        if not path:
            return
        destination = Path(path)
        table = self.table()
        try:
            write_output(destination, partial(save_cube, label=destination.stem, table=table), overwrite=True)
        except OSError as error:
            messagebox.showerror("Could not save LUT", str(error), parent=self.dialog)
            return
        self.dismiss()
        self.on_save(destination, self.base.get(), self.settings(), ImageFilter.Color3DLUT(LUT_SIZE, table.ravel()))
