"""Desktop workspace for developing Sony ARW photos."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache, partial
from pathlib import Path
from types import SimpleNamespace
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageCms, ImageFilter, ImageOps, ImageTk

from develop import collect_sources, decode_raw, develop, write_output
from grade import LUT_SIZE, STYLES, build_luts

ROOT = Path(__file__).resolve().parent
BG, PANEL, CONTROL = "#141419", "#1e1e26", "#292933"
BORDER, TEXT, MUTED, ACCENT = "#343440", "#f0eff6", "#aaa9bc", "#b4a2ff"
FONT = "TkDefaultFont"
LOOKS = ("Neutral", "Warm Golden", "Cool Editorial", "Teal & Amber", "Faded Film", "Black & White")
BALANCE = {"As shot": "camera", "Auto": "auto", "Daylight": "daylight"}


def label(parent, text="", *, color=TEXT, bg=PANEL, size=11, bold=False, **kwargs):
    return tk.Label(parent, text=text, bg=bg, fg=color,
                    font=(FONT, size, "bold" if bold else "normal"), **kwargs)


def button(parent, text, action, *, primary=False):
    return ttk.Button(parent, text=text, command=action, cursor="hand2",
                      style="Accent.TButton" if primary else "Studio.TButton")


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
        window.configure(bg=BG)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.sources = []
        self.source = None
        self.image = self.graded = self.viewer_photo = None
        self.look = 0
        self.before = False
        self.preview_job = self.preview_delay = self.rendered_key = None
        self.export_job = None
        self.ev = tk.DoubleVar(value=0)
        self.wb = tk.StringVar(value="As shot")
        self.zoom = tk.StringVar(value="Fit")
        self.file_label = tk.StringVar(value="No photo selected")
        self.status = tk.StringVar(value="Ready")
        self.configure_theme()
        self.build()
        window.protocol("WM_DELETE_WINDOW", self.close)
        if window.tk.call("tk", "windowingsystem") == "aqua":
            window.bind("<Command-o>", lambda _: self.import_files())
        else:
            window.bind("<Control-o>", lambda _: self.import_files())
        sample = ROOT / "ex" / "_DSC7700.ARW"
        if sample.is_file():
            self.add_sources([sample])

    def configure_theme(self):
        style = ttk.Style(self.window)
        style.theme_use("clam")
        for name, background, foreground in (
            ("Studio.TButton", CONTROL, TEXT),
            ("Accent.TButton", ACCENT, BG),
        ):
            style.configure(name, background=background, foreground=foreground,
                            bordercolor=background, lightcolor=background,
                            darkcolor=background, padding=(11, 6))
            style.map(name, background=[("active", "#c8bbff"), ("disabled", CONTROL)],
                      foreground=[("active", BG), ("disabled", MUTED)])
        style.configure("Studio.TCombobox", fieldbackground=CONTROL, background=CONTROL,
                        foreground=TEXT, arrowcolor=TEXT, bordercolor=BORDER)
        style.map("Studio.TCombobox", fieldbackground=[("readonly", CONTROL)],
                  foreground=[("readonly", TEXT)], selectbackground=[("readonly", CONTROL)],
                  selectforeground=[("readonly", TEXT)])
        self.window.option_add("*TCombobox*Listbox.background", CONTROL)
        self.window.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.window.option_add("*TCombobox*Listbox.selectBackground", "#52436f")

    def combo(self, parent, variable, values, width=15):
        return ttk.Combobox(parent, textvariable=variable, values=values, width=width,
                            state="readonly", style="Studio.TCombobox")

    def build(self):
        top = tk.Frame(self.window, bg=PANEL, padx=16, pady=10)
        top.pack(fill="x", pady=(0, 1))
        label(top, "RX", bg=ACCENT, color=BG, size=14, bold=True, padx=8, pady=4).pack(side="left")
        label(top, "RX100 Studio", size=16, bold=True).pack(side="left", padx=(10, 22))
        label(top, "Develop", color=ACCENT, bold=True).pack(side="left")
        self.export_button = button(top, "Export…", self.export_dialog, primary=True)
        self.export_button.pack(side="right")
        button(top, "Import files…", self.import_files).pack(side="right", padx=8)

        footer = tk.Frame(self.window, bg=PANEL, padx=14, pady=5)
        footer.pack(side="bottom", fill="x", pady=(1, 0))
        label(footer, textvariable=self.status, color=MUTED, size=10).pack(side="left")
        label(footer, "Sony ARW  /  sRGB", color=MUTED, size=10).pack(side="right")

        body = tk.Frame(self.window, bg=BG)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        library = tk.Frame(body, bg=PANEL, width=205)
        library.grid(row=0, column=0, sticky="nsew", padx=(0, 1))
        library.pack_propagate(False)
        self.heading(library, "Project")
        controls = tk.Frame(library, bg=PANEL)
        controls.pack(fill="x", padx=10, pady=(0, 10))
        button(controls, "Add folder…", self.import_folder).pack(fill="x")
        self.count = label(library, "0 photos", color=MUTED, anchor="w")
        self.count.pack(fill="x", padx=12, pady=(0, 7))
        listing = tk.Frame(library, bg=PANEL)
        listing.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.library = tk.Listbox(listing, bg=PANEL, fg=TEXT, selectbackground="#52436f",
                                  selectforeground=TEXT, bd=0, highlightthickness=0,
                                  activestyle="none", exportselection=False, font=(FONT, 12))
        self.library.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(listing, command=self.library.yview)
        scroll.pack(side="right", fill="y")
        self.library.configure(yscrollcommand=scroll.set)
        self.library.bind("<<ListboxSelect>>", self.select_photo)

        center = tk.Frame(body, bg=PANEL)
        center.grid(row=0, column=1, sticky="nsew")
        viewer = tk.Frame(center, bg=PANEL, padx=12, pady=8)
        viewer.pack(fill="x")
        label(viewer, "Preview", bold=True).pack(side="left")
        self.before_button = button(viewer, "Show neutral", self.toggle_before)
        self.before_button.pack(side="right", padx=(8, 0))
        zoom = self.combo(viewer, self.zoom, ("Fit", "50%", "100%", "200%"), 6)
        zoom.pack(side="right")
        zoom.bind("<<ComboboxSelected>>", lambda _: self.draw())
        self.canvas = tk.Canvas(center, bg="#101015", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<ButtonPress-1>", lambda event: self.canvas.scan_mark(event.x, event.y))
        self.canvas.bind("<B1-Motion>", lambda event: self.canvas.scan_dragto(event.x, event.y, gain=1))
        label(center, textvariable=self.file_label, color=MUTED, anchor="w", padx=12,
              pady=7).pack(fill="x")
        self.build_looks(center)

        inspector = tk.Frame(body, bg=PANEL, width=244)
        inspector.grid(row=0, column=2, sticky="nsew", padx=(1, 0))
        inspector.pack_propagate(False)
        self.heading(inspector, "Adjustments")
        fields = tk.Frame(inspector, bg=PANEL, padx=14)
        fields.pack(fill="x")
        label(fields, "White balance", anchor="w").pack(fill="x", pady=(4, 7))
        wb = self.combo(fields, self.wb, tuple(BALANCE))
        wb.pack(fill="x")
        wb.bind("<<ComboboxSelected>>", lambda _: self.schedule_preview())
        row = tk.Frame(fields, bg=PANEL)
        row.pack(fill="x", pady=(20, 2))
        label(row, "Exposure").pack(side="left")
        self.exposure = label(row, "+0.00 EV", color=ACCENT)
        self.exposure.pack(side="right")
        tk.Scale(fields, from_=-2, to=3, resolution=.05, orient="horizontal", variable=self.ev,
                 command=self.exposure_changed, showvalue=False, bg=PANEL, fg=TEXT,
                 troughcolor=CONTROL, activebackground=ACCENT, highlightthickness=0,
                 bd=0).pack(fill="x")
        button(fields, "Reset adjustments", self.reset).pack(fill="x", pady=(18, 0))

    def heading(self, parent, title):
        label(parent, title, bold=True, anchor="w", padx=12, pady=12).pack(fill="x")

    def build_looks(self, center):
        self.heading(center, "Looks")
        strip = tk.Canvas(center, bg=PANEL, height=100, highlightthickness=0)
        strip.pack(fill="x")
        scroll = ttk.Scrollbar(center, orient="horizontal", command=strip.xview)
        scroll.pack(fill="x")
        strip.configure(xscrollcommand=scroll.set)
        cards = tk.Frame(strip, bg=PANEL, padx=10, pady=1)
        strip.create_window((0, 0), anchor="nw", window=cards)
        cards.bind("<Configure>", lambda _: strip.configure(scrollregion=strip.bbox("all")))
        self.cards = []
        for index, name in enumerate(LOOKS):
            card = tk.Frame(cards, bg=CONTROL, highlightthickness=1, width=120, height=92)
            card.pack(side="left", padx=(0, 8))
            card.pack_propagate(False)
            thumbnail = label(card, bg=CONTROL)
            thumbnail.pack(pady=(2, 0))
            title = label(card, name, bg=CONTROL, size=10)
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
            self.canvas.create_text(self.canvas.winfo_width() // 2, self.canvas.winfo_height() // 2,
                                    text="Preview unavailable", fill=MUTED)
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
        for position, (card, _) in enumerate(self.cards):
            color = ACCENT if position == index else BORDER
            card.configure(highlightbackground=color, highlightcolor=color)
        self.update_grade()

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
            prompt = "Developing preview…" if self.source else "Import a Sony ARW to get started"
            self.canvas.create_text(width // 2, height // 2, text=prompt, fill=MUTED, font=(FONT, 13))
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
        self.canvas.create_image(area_width // 2, area_height // 2, image=self.viewer_photo)
        self.canvas.xview_moveto((area_width - width) / (2 * area_width))
        self.canvas.yview_moveto((area_height - height) / (2 * area_height))

    def export_dialog(self):
        if self.source is None:
            messagebox.showinfo("Export", "Import a Sony ARW first.", parent=self.window)
            return
        if self.export_job is not None:
            return
        dialog = tk.Toplevel(self.window)
        dialog.title("Export photos")
        dialog.transient(self.window)
        dialog.configure(bg=PANEL, padx=18, pady=14)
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
        tk.Checkbutton(dialog, text="Half resolution", variable=half, bg=PANEL, fg=TEXT,
                       activebackground=PANEL, activeforeground=TEXT, selectcolor=CONTROL,
                       highlightthickness=0).pack(anchor="w", pady=10)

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
    Workspace(root)
    root.mainloop()
