"""Desktop workspace for developing Sony ARW photos."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache, partial
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageCms, ImageFilter, ImageOps, ImageTk

from develop import collect_sources, decode_raw, develop, write_output
from grade import LUT_SIZE, STYLES, build_luts

ROOT = Path(__file__).resolve().parent
THEMES = {
    "Studio": dict(base="#141419", panel="#1e1e26", control="#292933", border="#343440",
                   text="#f0eff6", muted="#aaa9bc", accent="#b4a2ff", hover="#c8bbff",
                   selection="#52436f", viewer="#101015", accent_text="#141419"),
    "Neon Circuit": dict(base="#090a11", panel="#131520", control="#1b1f30", border="#30364c",
                         text="#f0f2ff", muted="#a2aac3", accent="#c3ffdd", hover="#e0ffef",
                         selection="#273555", viewer="#0a0c17", accent_text="#0c2019"),
    "Darkroom": dict(base="#181411", panel="#251e19", control="#362a22", border="#503d2e",
                     text="#fcf0e2", muted="#c3ab95", accent="#f2b977", hover="#ffd39e",
                     selection="#684630", viewer="#100d0b", accent_text="#25160d"),
}
DEFAULT_THEME = "Studio"
FUTURISTIC_THEME = "Neon Circuit"
FONT = "TkDefaultFont"
LOOKS = ("Neutral", "Warm Golden", "Cool Editorial", "Teal & Amber", "Faded Film", "Black & White")
BALANCE = {"As shot": "camera", "Auto": "auto", "Daylight": "daylight"}


def theme_file():
    if sys.platform == "darwin":
        directory = Path.home() / "Library" / "Application Support"
    elif sys.platform == "win32":
        directory = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        directory = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return directory / "RX100 Studio" / "theme.txt"


def read_theme(path):
    try:
        name = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return DEFAULT_THEME
    return name if name in THEMES else DEFAULT_THEME


def themed(widget, **roles):
    widget.theme_roles = roles
    return widget


def apply_colors(widget, palette):
    if roles := getattr(widget, "theme_roles", None):
        widget.configure(**{option: palette[role] for option, role in roles.items()})
    for child in widget.winfo_children():
        apply_colors(child, palette)


def frame(parent, *, surface="panel", **kwargs):
    return themed(tk.Frame(parent, **kwargs), bg=surface)


def label(parent, text="", *, color="text", bg="panel", size=11, bold=False, **kwargs):
    widget = tk.Label(parent, text=text, font=(FONT, size, "bold" if bold else "normal"), **kwargs)
    return themed(widget, bg=bg, fg=color)


def button(parent, text, action, *, primary=False):
    return ttk.Button(parent, text=text, command=action, cursor="hand2",
                      style="Accent.TButton" if primary else "Studio.TButton")


@lru_cache(maxsize=1)
def preview_glow():
    image = Image.new("RGB", (96, 64))
    pixels = []
    for row in range(image.height):
        y = row / (image.height - 1)
        for column in range(image.width):
            x = column / (image.width - 1)
            violet = max(0, 1 - 3 * ((x - .25) ** 2 + (y - .85) ** 2)) ** 2
            blue = max(0, 1 - 3 * ((x - .82) ** 2 + (y - .18) ** 2)) ** 2
            pixels.append((round(10 + 21 * violet + 4 * blue),
                           round(12 + 9 * violet + 17 * blue),
                           round(23 + 39 * violet + 35 * blue)))
    image.putdata(pixels)
    return image


@lru_cache(maxsize=1)
def filters():
    return [None] + [ImageFilter.Color3DLUT(LUT_SIZE, table.ravel().tolist())
                     for _, _, table in build_luts()]


def make_preview(source, wb, ev):
    rgb = decode_raw(source, white_balance=wb, ev=ev, half_size=True)
    image = Image.fromarray(rgb)
    image.thumbnail((1800, 1400), Image.Resampling.LANCZOS)
    thumb = ImageOps.fit(image, (116, 64), Image.Resampling.LANCZOS)
    return image, [thumb if lut is None else thumb.filter(lut) for lut in filters()]


def export_photos(sources, destination, options, look):
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    write = partial(write_output, overwrite=False)
    failures = []
    for source in sources:
        directory = destination / source.stem
        try:
            if source.stem in {".", ".."}:
                raise ValueError("The filename cannot be used as an export folder.")
            if directory.exists() and any(directory.iterdir()):
                raise FileExistsError(f"{directory} already contains files.")
            if not look or options.looks:
                develop(source, directory, options, profile, write)
            else:
                name = f"{STYLES[look - 1][0]}.{options.format}"
                rgb = decode_raw(source, white_balance=options.white_balance, ev=options.ev,
                                 half_size=options.half_size)
                image = Image.fromarray(rgb).filter(filters()[look])
                kwargs = {"quality": 95, "subsampling": 0} if options.format == "jpg" else {}
                write(directory / name, lambda path: image.save(path, icc_profile=profile, **kwargs))
        except Exception as error:
            failures.append(f"{source.name}: {error}")
    return failures


class Workspace:
    def __init__(self, window):
        self.window = window
        window.title("RX100 Studio")
        window.geometry("1240x800")
        window.minsize(1000, 680)
        themed(window, bg="base")
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.sources = []
        self.source = None
        self.image = self.graded = self.viewer_photo = None
        self.preview_background = self.preview_background_size = None
        self.look = 0
        self.before = False
        self.preview_job = self.preview_delay = self.rendered_key = None
        self.export_job = None
        self.ev = tk.DoubleVar(value=0)
        self.wb = tk.StringVar(value="As shot")
        self.zoom = tk.StringVar(value="Fit")
        self.file_label = tk.StringVar(value="No photo selected")
        self.status = tk.StringVar(value="Ready")
        self.theme_path = theme_file()
        self.theme = tk.StringVar(window, value=read_theme(self.theme_path))
        self.style = ttk.Style(window)
        self.style.theme_use("clam")
        self.build()
        self.apply_theme()
        window.protocol("WM_DELETE_WINDOW", self.close)
        if window.tk.call("tk", "windowingsystem") == "aqua":
            window.bind("<Command-o>", lambda _: self.import_files())
        else:
            window.bind("<Control-o>", lambda _: self.import_files())
        sample = ROOT / "ex" / "_DSC7700.ARW"
        if sample.is_file():
            self.add_sources([sample])

    @property
    def palette(self):
        return THEMES[self.theme.get()]

    def change_theme(self, _event):
        self.apply_theme()
        try:
            write_output(self.theme_path,
                         lambda path: path.write_text(self.theme.get() + "\n", encoding="utf-8"),
                         overwrite=True)
        except OSError as error:
            messagebox.showwarning("Theme preference", f"The theme could not be saved.\n{error}",
                                   parent=self.window)

    def apply_theme(self):
        colors = self.palette
        style = self.style
        for name, background, foreground in (
            ("Studio.TButton", colors["control"], colors["text"]),
            ("Accent.TButton", colors["accent"], colors["accent_text"]),
        ):
            style.configure(name, background=background, foreground=foreground,
                            bordercolor=background, lightcolor=background,
                            darkcolor=background, padding=(11, 6))
            style.map(name, background=[("disabled", colors["control"]), ("active", colors["hover"])],
                      foreground=[("disabled", colors["muted"]), ("active", colors["accent_text"])])
        style.configure("Studio.TCombobox", fieldbackground=colors["control"],
                        background=colors["control"], foreground=colors["text"],
                        arrowcolor=colors["accent"], bordercolor=colors["border"],
                        lightcolor=colors["border"], darkcolor=colors["border"])
        style.map("Studio.TCombobox", fieldbackground=[("readonly", colors["control"])],
                  foreground=[("readonly", colors["text"])],
                  selectbackground=[("readonly", colors["selection"])],
                  selectforeground=[("readonly", colors["text"])])
        for orientation in ("Vertical", "Horizontal"):
            style.configure(f"Studio.{orientation}.TScrollbar", background=colors["control"],
                            troughcolor=colors["base"], arrowcolor=colors["muted"],
                            bordercolor=colors["border"], lightcolor=colors["border"],
                            darkcolor=colors["border"])
        apply_colors(self.window, colors)
        self.layout_theme()
        self.highlight_look()
        self.canvas.itemconfigure("preview-message", fill=colors["muted"])
        self.draw_preview_frame()

    def layout_theme(self):
        futuristic = self.theme.get() == FUTURISTIC_THEME
        gutter = 8 if futuristic else 0
        self.toolbar.pack_configure(padx=gutter, pady=(gutter, gutter or 1))
        self.footer.pack_configure(padx=gutter, pady=(gutter or 1, gutter))
        self.body.pack_configure(padx=gutter)
        for panel in self.panels:
            panel.configure(highlightthickness=int(futuristic),
                            highlightbackground=self.palette["border"],
                            highlightcolor=self.palette["border"])
        library, _, inspector = self.panels
        library.grid_configure(padx=(0, gutter or 1))
        inspector.grid_configure(padx=(gutter or 1, 0))
        library.configure(width=184 if futuristic else 205)
        inspector.configure(width=224 if futuristic else 244)
        self.exposure.configure(font=("TkFixedFont" if futuristic else FONT, 11))
        self.filename.configure(font=("TkFixedFont" if futuristic else FONT, 11))

    def combo(self, parent, variable, values, width=15):
        return ttk.Combobox(parent, textvariable=variable, values=values, width=width,
                            state="readonly", style="Studio.TCombobox")

    def build(self):
        top = frame(self.window, padx=16, pady=10)
        self.toolbar = top
        top.pack(fill="x", pady=(0, 1))
        label(top, "RX", bg="accent", color="accent_text", size=14, bold=True, padx=8, pady=4).pack(side="left")
        label(top, "RX100 Studio", size=16, bold=True).pack(side="left", padx=(10, 22))
        label(top, "Develop", color="accent", bold=True).pack(side="left")
        self.export_button = button(top, "Export…", self.export_dialog, primary=True)
        self.export_button.pack(side="right")
        button(top, "Import files…", self.import_files).pack(side="right", padx=8)
        picker = self.combo(top, self.theme, tuple(THEMES), 13)
        picker.pack(side="right", padx=(5, 6))
        picker.bind("<<ComboboxSelected>>", self.change_theme)
        label(top, "Theme", color="muted").pack(side="right")

        footer = frame(self.window, padx=14, pady=5)
        self.footer = footer
        footer.pack(side="bottom", fill="x", pady=(1, 0))
        label(footer, textvariable=self.status, color="muted", size=10).pack(side="left")
        label(footer, "Sony ARW  /  sRGB", color="muted", size=10).pack(side="right")

        body = frame(self.window, surface="base")
        self.body = body
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        library = frame(body, width=205)
        library.grid(row=0, column=0, sticky="nsew", padx=(0, 1))
        library.pack_propagate(False)
        self.heading(library, "Project")
        controls = frame(library)
        controls.pack(fill="x", padx=10, pady=(0, 10))
        button(controls, "Add folder…", self.import_folder).pack(fill="x")
        self.count = label(library, "0 photos", color="muted", anchor="w")
        self.count.pack(fill="x", padx=12, pady=(0, 7))
        listing = frame(library)
        listing.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.library = themed(
            tk.Listbox(listing, bd=0, highlightthickness=0, activestyle="none",
                       exportselection=False, font=(FONT, 12)),
            bg="panel", fg="text", selectbackground="selection", selectforeground="text",
        )
        self.library.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(listing, command=self.library.yview, style="Studio.Vertical.TScrollbar")
        scroll.pack(side="right", fill="y")
        self.library.configure(yscrollcommand=scroll.set)
        self.library.bind("<<ListboxSelect>>", self.select_photo)

        center = frame(body)
        center.grid(row=0, column=1, sticky="nsew")
        viewer = frame(center, padx=12, pady=8)
        viewer.pack(fill="x")
        label(viewer, "Preview", bold=True).pack(side="left")
        self.before_button = button(viewer, "Show neutral", self.toggle_before)
        self.before_button.pack(side="right", padx=(8, 0))
        zoom = self.combo(viewer, self.zoom, ("Fit", "50%", "100%", "200%"), 6)
        zoom.pack(side="right")
        zoom.bind("<<ComboboxSelected>>", lambda _: self.draw())
        self.canvas = themed(tk.Canvas(center, highlightthickness=0), bg="viewer")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<ButtonPress-1>", lambda event: self.canvas.scan_mark(event.x, event.y))
        self.canvas.bind("<B1-Motion>", lambda event: self.canvas.scan_dragto(event.x, event.y, gain=1))
        self.filename = label(center, textvariable=self.file_label, color="muted", anchor="w",
                              padx=12, pady=7)
        self.filename.pack(fill="x")
        self.build_looks(center)

        inspector = frame(body, width=244)
        self.panels = library, center, inspector
        inspector.grid(row=0, column=2, sticky="nsew", padx=(1, 0))
        inspector.pack_propagate(False)
        self.heading(inspector, "Adjustments")
        fields = frame(inspector, padx=14)
        fields.pack(fill="x")
        label(fields, "White balance", anchor="w").pack(fill="x", pady=(4, 7))
        wb = self.combo(fields, self.wb, tuple(BALANCE))
        wb.pack(fill="x")
        wb.bind("<<ComboboxSelected>>", lambda _: self.schedule_preview())
        row = frame(fields)
        row.pack(fill="x", pady=(20, 2))
        label(row, "Exposure").pack(side="left")
        self.exposure = label(row, "+0.00 EV", color="accent")
        self.exposure.pack(side="right")
        exposure = tk.Scale(fields, from_=-2, to=3, resolution=.05, orient="horizontal",
                            variable=self.ev, command=self.exposure_changed, showvalue=False,
                            highlightthickness=0, bd=0)
        themed(exposure, bg="panel", fg="text", troughcolor="control",
               activebackground="accent").pack(fill="x")
        button(fields, "Reset adjustments", self.reset).pack(fill="x", pady=(18, 0))

    def heading(self, parent, title):
        label(parent, title, bold=True, anchor="w", padx=12, pady=12).pack(fill="x")

    def build_looks(self, center):
        self.heading(center, "Looks")
        strip = themed(tk.Canvas(center, height=100, highlightthickness=0), bg="panel")
        strip.pack(fill="x")
        scroll = ttk.Scrollbar(center, orient="horizontal", command=strip.xview,
                               style="Studio.Horizontal.TScrollbar")
        scroll.pack(fill="x")
        strip.configure(xscrollcommand=scroll.set)
        cards = frame(strip, padx=10, pady=1)
        strip.create_window((0, 0), anchor="nw", window=cards)
        cards.bind("<Configure>", lambda _: strip.configure(scrollregion=strip.bbox("all")))
        self.cards = []
        for index, name in enumerate(LOOKS):
            card = frame(cards, surface="control", highlightthickness=1, width=120, height=92)
            card.pack(side="left", padx=(0, 8))
            card.pack_propagate(False)
            thumbnail = label(card, bg="control")
            thumbnail.pack(pady=(2, 0))
            title = label(card, name, bg="control", size=10)
            title.pack(side="bottom", pady=4)
            for widget in (card, thumbnail, title):
                widget.configure(cursor="hand2")
                widget.bind("<Button-1>", lambda _, selected=index: self.choose_look(selected))
            self.cards.append((card, thumbnail))
        self.choose_look(0)

    def import_files(self):
        paths = filedialog.askopenfilenames(parent=self.window, title="Import Sony RAW files",
                                            filetypes=[("Sony RAW", "*.arw *.ARW"), ("All files", "*")])
        if paths:
            self.add_sources([Path(path) for path in paths])

    def import_folder(self):
        path = filedialog.askdirectory(parent=self.window, title="Import folder")
        if path:
            self.add_sources([Path(path)], recursive=True)

    def add_sources(self, paths, recursive=False):
        try:
            sources = collect_sources(paths, recursive)
        except (ValueError, OSError) as error:
            messagebox.showerror("Import failed", str(error), parent=self.window)
            return
        first = len(self.sources)
        for source in sources:
            if source not in self.sources:
                self.sources.append(source)
                self.library.insert("end", f"  {source.name}")
        self.count.configure(text=f"{len(self.sources)} {'photo' if len(self.sources) == 1 else 'photos'}")
        if len(self.sources) > first:
            self.library.selection_clear(0, "end")
            self.library.selection_set(first)
            self.library.see(first)
            self.select_photo()

    def select_photo(self, _=None):
        indices = self.library.curselection()
        if not indices:
            return
        source = self.sources[indices[0]]
        if self.source == source:
            return
        self.source = source
        self.file_label.set(self.source.name)
        self.image = self.graded = None
        for _, thumbnail in self.cards:
            thumbnail.configure(image="")
            thumbnail.image = None
        self.draw()
        self.schedule_preview()

    def exposure_changed(self, _=None):
        self.exposure.configure(text=f"{self.ev.get():+.2f} EV")
        self.schedule_preview()

    def reset(self):
        self.ev.set(0)
        self.wb.set("As shot")
        self.exposure_changed()
        self.choose_look(0)

    def preview_key(self):
        return self.source, BALANCE[self.wb.get()], self.ev.get()

    def schedule_preview(self):
        if self.source is None:
            return
        if self.preview_delay is not None:
            self.window.after_cancel(self.preview_delay)
        self.preview_delay = self.window.after(180, self.start_preview)

    def start_preview(self):
        self.preview_delay = None
        key = self.preview_key()
        if self.preview_job is not None or (key == self.rendered_key and self.image is not None):
            return
        if self.export_job is None:
            self.status.set(f"Developing {self.source.name}…")
        self.preview_job = self.executor.submit(make_preview, *key)
        self.window.after(35, self.poll_preview, key)

    def poll_preview(self, key):
        if not self.preview_job.done():
            self.window.after(35, self.poll_preview, key)
            return
        job, self.preview_job = self.preview_job, None
        if key != self.preview_key():
            self.start_preview()
            return
        try:
            self.image, thumbs = job.result()
            self.rendered_key = key
        except Exception as error:
            self.canvas.delete("all")
            self.draw_preview_frame()
            self.canvas.create_text(self.canvas.winfo_width() // 2, self.canvas.winfo_height() // 2,
                                    text="Preview unavailable", fill=self.palette["muted"],
                                    tags=("preview-message",))
            self.status.set(f"Preview failed: {error}")
            return
        for (_, thumbnail), picture in zip(self.cards, thumbs):
            thumbnail.image = ImageTk.PhotoImage(picture)
            thumbnail.configure(image=thumbnail.image)
        self.update_grade()
        if self.export_job is None:
            self.status.set("Ready")

    def choose_look(self, index):
        self.look = index
        self.highlight_look()
        self.update_grade()

    def highlight_look(self):
        colors = self.palette
        for position, (card, _) in enumerate(self.cards):
            color = colors["accent"] if position == self.look else colors["border"]
            card.configure(highlightbackground=color, highlightcolor=color)

    def update_grade(self):
        if self.image is not None:
            self.graded = self.image.filter(filters()[self.look]) if self.look else self.image
        self.draw()

    def toggle_before(self):
        self.before = not self.before
        self.before_button.configure(text="Show edit" if self.before else "Show neutral")
        self.draw()

    def draw(self):
        self.canvas.delete("all")
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.canvas.configure(scrollregion=(0, 0, width, height))
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        image = self.image if self.before else self.graded
        if image is None:
            self.draw_preview_frame()
            prompt = "Developing preview…" if self.source else "Import a Sony ARW to get started"
            self.canvas.create_text(width // 2, height // 2, text=prompt, fill=self.palette["muted"],
                                    font=(FONT, 13), tags=("preview-message",))
            return
        if self.zoom.get() == "Fit":
            picture = ImageOps.contain(image, (max(1, width - 32), max(1, height - 32)),
                                       Image.Resampling.LANCZOS)
        else:
            scale = int(self.zoom.get().rstrip("%")) / 100
            picture = image.resize((max(1, round(image.width * scale)),
                                    max(1, round(image.height * scale))), Image.Resampling.LANCZOS)
        area_width, area_height = max(width, picture.width), max(height, picture.height)
        self.canvas.configure(scrollregion=(0, 0, area_width, area_height))
        self.viewer_photo = ImageTk.PhotoImage(picture)
        self.canvas.create_image(area_width // 2, area_height // 2, image=self.viewer_photo,
                                 tags=("photo",))
        self.canvas.xview_moveto((area_width - width) / (2 * area_width))
        self.canvas.yview_moveto((area_height - height) / (2 * area_height))
        self.draw_preview_frame()

    def draw_preview_frame(self):
        self.canvas.delete("preview-frame")
        if self.theme.get() != FUTURISTIC_THEME or self.zoom.get() != "Fit":
            self.preview_background = None
            return
        size = self.canvas.winfo_width(), self.canvas.winfo_height()
        if self.preview_background_size != size or self.preview_background is None:
            glow = preview_glow().resize(size, Image.Resampling.BILINEAR)
            self.preview_background = ImageTk.PhotoImage(glow, master=self.canvas)
            self.preview_background_size = size
        backdrop = self.canvas.create_image(0, 0, image=self.preview_background, anchor="nw",
                                            tags=("preview-frame",))
        self.canvas.tag_lower(backdrop)
        if bounds := self.canvas.bbox("photo"):
            self.canvas.create_rectangle(*bounds, outline=self.palette["border"],
                                         tags=("preview-frame",))

    def export_dialog(self):
        if self.source is None:
            messagebox.showinfo("Export", "Import a Sony ARW first.", parent=self.window)
            return
        if self.export_job is not None:
            return
        dialog = tk.Toplevel(self.window)
        dialog.title("Export photos")
        dialog.transient(self.window)
        dialog.configure(padx=18, pady=14)
        themed(dialog, bg="panel")
        dialog.resizable(False, False)
        dialog.grab_set()
        scope = tk.StringVar(dialog, "Current photo")
        mode = tk.StringVar(dialog, "Current look")
        format_var = tk.StringVar(dialog, "png" if self.look else "tiff")
        half = tk.BooleanVar(dialog, False)
        for title, variable, values in (
            ("Photos", scope, ("Current photo", "All imported photos")),
            ("Treatment", mode, ("Current look", "Neutral", "All looks + LUTs")),
            ("Format", format_var, ("tiff", "jpg", "png")),
        ):
            label(dialog, title, anchor="w").pack(fill="x", pady=(8, 4))
            self.combo(dialog, variable, values, 24).pack(fill="x")
        check = tk.Checkbutton(dialog, text="Half resolution", variable=half, highlightthickness=0)
        themed(check, bg="panel", fg="text", activebackground="panel",
               activeforeground="text", selectcolor="control").pack(anchor="w", pady=10)

        def submit():
            look = self.look if mode.get() == "Current look" else 0
            if look and format_var.get() == "tiff":
                messagebox.showinfo("Export format", "Choose PNG or JPEG for an individual color look.",
                                    parent=dialog)
                return
            sources = list(self.sources) if scope.get() == "All imported photos" else [self.source]
            if len({source.stem.casefold() for source in sources}) != len(sources):
                messagebox.showerror("Export failed", "Batch exports need unique photo filenames.",
                                     parent=dialog)
                return
            path = filedialog.askdirectory(parent=dialog, title="Select export folder")
            if not path:
                return
            options = SimpleNamespace(white_balance=BALANCE[self.wb.get()], ev=self.ev.get(),
                                      half_size=half.get(), format=format_var.get(),
                                      looks=mode.get() == "All looks + LUTs")
            dialog.destroy()
            self.status.set(f"Exporting {len(sources)} photo(s)…")
            self.export_button.configure(state="disabled")
            self.export_job = self.executor.submit(export_photos, sources, Path(path), options, look)
            self.window.after(75, self.poll_export, len(sources), path)

        button(dialog, "Choose folder and export…", submit, primary=True).pack(fill="x", pady=(4, 0))
        apply_colors(dialog, self.palette)

    def poll_export(self, count, path):
        if not self.export_job.done():
            self.window.after(75, self.poll_export, count, path)
            return
        job, self.export_job = self.export_job, None
        self.export_button.configure(state="normal")
        try:
            failures = job.result()
        except Exception as error:
            self.status.set("Export failed")
            messagebox.showerror("Export failed", str(error), parent=self.window)
            return
        self.status.set(f"Exported {count - len(failures)} of {count} photo(s) to {path}")
        if failures:
            messagebox.showerror("Export errors", "\n".join(failures), parent=self.window)

    def close(self):
        if self.export_job is not None and not self.export_job.done():
            self.status.set("Export in progress. Close the window after it finishes.")
            return
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.window.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    if sys.argv[1:] == ["--smoke-test"]:
        root.withdraw()
        workspace = Workspace(root)
        try:
            while workspace.preview_job is not None or workspace.preview_delay is not None:
                root.tk.dooneevent(0)
            if workspace.image is None or any(not thumbnail.image for _, thumbnail in workspace.cards):
                raise RuntimeError(f"Could not render the bundled RAW sample. {workspace.status.get()}")
        finally:
            workspace.close()
    else:
        Workspace(root)
        root.mainloop()
