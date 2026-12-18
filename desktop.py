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

import design_tokens as tokens
from lut_editor import LutEditor
from ui_components import (apply_colors, button, checkbutton, configure_styles, divider,
                           frame, heading, label, modal, scrollbar, select, themed)

ROOT = Path(__file__).resolve().parent
LOOKS = ("Neutral", "Warm Golden", "Cool Editorial", "Teal & Amber", "Faded Film", "Black & White")
BALANCE = {"As shot": "camera", "Auto": "auto", "Daylight": "daylight"}
EXPORT_FORMATS = {"TIFF · 16-bit": "tiff", "JPEG": "jpg", "PNG": "png"}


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
        return tokens.DEFAULT_THEME
    return name if name in tokens.THEMES else tokens.DEFAULT_THEME


@lru_cache(maxsize=1)
def filters():
    return [None] + [ImageFilter.Color3DLUT(LUT_SIZE, table.ravel().tolist())
                     for _, _, table in build_luts()]


def make_preview(source, wb, ev):
    rgb = decode_raw(source, white_balance=wb, ev=ev, half_size=True)
    image = Image.fromarray(rgb)
    image.thumbnail((1800, 1400), Image.Resampling.LANCZOS)
    thumb = ImageOps.fit(image, tokens.LOOK_THUMB, Image.Resampling.LANCZOS)
    return image, [thumb if lut is None else thumb.filter(lut) for lut in filters()]


def export_photos(sources, destination, options, look, custom=None):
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
                stem, lut = custom or (STYLES[look - 1][0], filters()[look])
                name = f"{stem}.{options.format}"
                rgb = decode_raw(source, white_balance=options.white_balance, ev=options.ev,
                                 half_size=options.half_size)
                image = Image.fromarray(rgb).filter(lut)
                kwargs = {"quality": 95, "subsampling": 0} if options.format == "jpg" else {}
                write(directory / name, lambda path: image.save(path, icc_profile=profile, **kwargs))
        except Exception as error:
            failures.append(f"{source.name}: {error}")
    return failures


class Workspace:
    def __init__(self, window):
        self.window = window
        window.title("RX100 Studio")
        window.geometry("{}x{}".format(*tokens.WINDOW_DEFAULT))
        window.minsize(*tokens.WINDOW_MINIMUM)
        themed(window, bg="base")
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.sources = []
        self.source = None
        self.image = self.graded = self.viewer_photo = None
        self.custom = {}
        self.look = 0
        self.before = False
        self.preview_job = self.preview_delay = self.rendered_key = None
        self.preview_error = None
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
        modifier = "Command" if window.tk.call("tk", "windowingsystem") == "aqua" else "Control"
        window.bind(f"<{modifier}-o>", lambda _: self.run_shortcut(self.import_files))
        window.bind(f"<{modifier}-e>", lambda _: self.run_shortcut(self.export_dialog))
        sample = ROOT / "ex" / "_DSC7700.ARW"
        if sample.is_file():
            self.add_sources([sample])

    @property
    def palette(self):
        return tokens.THEMES[self.theme.get()]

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
        configure_styles(self.style, self.palette)
        apply_colors(self.window, self.palette)
        self.color_status()
        self.canvas.itemconfigure("preview-message", fill=self.palette[self.preview_role])
        self.canvas.itemconfigure("preview-detail", fill=self.palette["secondary"])

    def build(self):
        self.build_toolbar()
        self.build_status()
        body = frame(self.window, surface="base")
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        self.project = self.build_project(body)
        self.build_viewer(body)
        self.inspector = self.build_inspector(body)
        self.layout_width = None
        self.window.bind("<Configure>", self.resize)

    def build_toolbar(self):
        top = frame(self.window, padx=tokens.TOOLBAR_PADDING[0], pady=tokens.TOOLBAR_PADDING[1])
        top.pack(fill="x")
        divider(self.window).pack(fill="x")
        label(top, "RX100 Studio", kind="page").pack(side="left")
        button(top, "Import files…", self.import_files).pack(side="left", padx=tokens.SPACE[4])
        self.export_button = button(top, "Export…", self.export_dialog, primary=True)
        self.export_button.state(["disabled"])
        self.export_button.pack(side="right")
        picker = select(top, self.theme, tuple(tokens.THEMES), tokens.THEME_CHARS)
        picker.pack(side="right", padx=tokens.SPACE[3])
        picker.bind("<<ComboboxSelected>>", self.change_theme)
        label(top, "Theme", color="secondary").pack(side="right")

    def build_status(self):
        footer = frame(self.window, padx=tokens.STATUS_PADDING[0], pady=tokens.STATUS_PADDING[1])
        footer.pack(side="bottom", fill="x")
        divider(self.window).pack(side="bottom", fill="x")
        self.status_role = "muted"
        self.status_label = label(footer, textvariable=self.status, kind="caption", color="muted",
                                  anchor="w", width=1)
        label(footer, "Sony ARW / sRGB", kind="metadata", color="muted").pack(side="right")
        self.status_label.pack(side="left", fill="x", expand=True, padx=(0, tokens.SPACE[3]))

    def color_status(self):
        self.status_label.configure(fg=self.palette[self.status_role])

    def set_status(self, message, role="muted"):
        self.status_role = role
        self.status.set(message)
        self.color_status()

    def run_shortcut(self, action):
        if self.window.grab_current() is None:
            action()
        return "break"

    def build_project(self, body):
        project = frame(body, width=tokens.RAIL_WIDTH[1])
        project.grid(row=0, column=0, sticky="nsew", padx=(0, tokens.BORDER))
        project.pack_propagate(False)
        heading(project, "Project")
        button(project, "Add folder…", self.import_folder).pack(
            fill="x", padx=tokens.SPACE[3], pady=(0, tokens.SPACE[3]))
        self.count = label(project, "0 photos", kind="caption", color="muted", anchor="w")
        self.count.pack(fill="x", padx=tokens.SPACE[3], pady=(0, tokens.SPACE[2]))
        listing = frame(project)
        listing.pack(fill="both", expand=True, padx=tokens.SPACE[2], pady=(0, tokens.SPACE[2]))
        listing.rowconfigure(0, weight=1)
        listing.columnconfigure(0, weight=1)
        self.library = themed(
            tk.Listbox(listing, bd=0, highlightthickness=tokens.FOCUS_BORDER, activestyle="none",
                       exportselection=False, font=tokens.TYPE["body"].tk),
            bg="panel", fg="text", selectbackground="selection", selectforeground="text",
            highlightbackground="panel", highlightcolor="focus",
        )
        self.library.grid(row=0, column=0, sticky="nsew")
        vertical = scrollbar(listing, self.library.yview)
        horizontal = scrollbar(listing, self.library.xview, "horizontal")
        self.library.configure(
            yscrollcommand=lambda first, last: self.show_scrollbar(
                vertical, first, last, row=0, column=1, sticky="ns"),
            xscrollcommand=lambda first, last: self.show_scrollbar(horizontal, first, last),
        )
        self.library.bind("<<ListboxSelect>>", self.select_photo)
        return project

    @staticmethod
    def show_scrollbar(bar, first, last, *, row=1, column=0, sticky="ew"):
        bar.set(first, last)
        if float(first) == 0 and float(last) == 1:
            bar.grid_remove()
        else:
            bar.grid(row=row, column=column, sticky=sticky)

    def build_viewer(self, body):
        center = frame(body)
        center.grid(row=0, column=1, sticky="nsew")
        viewer = frame(center, padx=tokens.SPACE[3], pady=tokens.SPACE[2])
        viewer.pack(fill="x")
        label(viewer, "Preview", kind="section").pack(side="left")
        self.before_button = button(viewer, "Show neutral", self.toggle_before)
        self.before_button.state(["disabled"])
        self.before_button.pack(side="right", padx=(tokens.SPACE[2], 0))
        zoom = select(viewer, self.zoom, ("Fit", "50%", "100%", "200%"), tokens.ZOOM_CHARS)
        zoom.pack(side="right")
        zoom.bind("<<ComboboxSelected>>", lambda _: self.draw(recenter=True))
        self.preview_role = "muted"
        self.canvas = themed(tk.Canvas(center, width=1, height=1,
                                      highlightthickness=tokens.FOCUS_BORDER, takefocus=True),
                             bg="viewer", highlightbackground="viewer", highlightcolor="focus")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<ButtonPress-1>", self.start_pan)
        self.canvas.bind("<B1-Motion>", lambda event: self.canvas.scan_dragto(event.x, event.y, gain=1))
        for key, horizontal, step in (("Left", True, -1), ("Right", True, 1),
                                      ("Up", False, -1), ("Down", False, 1)):
            self.canvas.bind(f"<{key}>", lambda _, x=horizontal, delta=step: self.pan(x, delta))
        label(center, textvariable=self.file_label, kind="metadata", color="secondary",
              anchor="w", width=1, padx=tokens.SPACE[3], pady=tokens.SPACE[2]).pack(fill="x")
        divider(center).pack(fill="x")
        self.build_looks(center)

    def start_pan(self, event):
        self.canvas.focus_set()
        self.canvas.scan_mark(event.x, event.y)

    def pan(self, horizontal, step):
        view = self.canvas.xview_scroll if horizontal else self.canvas.yview_scroll
        view(step, "units")
        return "break"

    def build_inspector(self, body):
        inspector = frame(body, width=tokens.INSPECTOR_WIDTH[1])
        inspector.grid(row=0, column=2, sticky="nsew", padx=(tokens.BORDER, 0))
        inspector.pack_propagate(False)
        heading(inspector, "Adjustments")
        fields = frame(inspector, padx=tokens.SPACE[3])
        fields.pack(fill="x")
        label(fields, "White balance", kind="label", anchor="w").pack(fill="x", pady=(0, tokens.SPACE[2]))
        wb = select(fields, self.wb, tuple(BALANCE))
        wb.pack(fill="x")
        wb.bind("<<ComboboxSelected>>", lambda _: self.schedule_preview())
        divider(fields).pack(fill="x", pady=tokens.SPACE[4])
        row = frame(fields)
        row.pack(fill="x")
        label(row, "Exposure", kind="label").pack(side="left")
        self.exposure = label(row, "+0.00 EV", kind="mono", color="accent")
        self.exposure.pack(side="right")
        exposure = tk.Scale(fields, from_=-2, to=3, resolution=.05, orient="horizontal",
                            variable=self.ev, command=self.exposure_changed, showvalue=False,
                            highlightthickness=tokens.FOCUS_BORDER, bd=0, takefocus=True)
        themed(exposure, bg="panel", fg="text", troughcolor="control", activebackground="accent",
               highlightbackground="panel", highlightcolor="focus").pack(fill="x", pady=tokens.SPACE[2])
        button(fields, "Reset adjustments", self.reset).pack(fill="x", pady=(tokens.SPACE[3], 0))
        return inspector

    def resize(self, event):
        if event.widget is not self.window:
            return
        width_class = int(event.width >= tokens.COMPACT_WIDTH)
        if self.layout_width == width_class:
            return
        self.layout_width = width_class
        self.project.configure(width=tokens.RAIL_WIDTH[width_class])
        self.inspector.configure(width=tokens.INSPECTOR_WIDTH[width_class])

    def build_looks(self, center):
        header = frame(center)
        header.pack(fill="x", padx=tokens.SPACE[3], pady=tokens.SPACE[2])
        label(header, "Looks", kind="section").pack(side="left")
        self.create_button = button(header, "Create New LUT…", self.create_lut)
        self.create_button.pack(side="right")
        self.create_button.state(["disabled"])
        shelf = frame(center)
        shelf.pack(fill="x", padx=tokens.SPACE[3], pady=(0, tokens.SPACE[2]))
        shelf.columnconfigure(0, weight=1)
        self.strip = themed(tk.Canvas(shelf, width=1, height=tokens.LOOK_HEIGHT,
                                     highlightthickness=0), bg="panel")
        self.strip.grid(row=0, column=0, sticky="ew")
        scroll = scrollbar(shelf, self.strip.xview, "horizontal")
        self.strip.configure(xscrollcommand=lambda first, last: self.show_scrollbar(scroll, first, last))
        self.card_row = cards = frame(self.strip)
        self.strip.create_window((0, 0), anchor="nw", window=cards)
        cards.bind("<Configure>", self.size_looks)
        self.cards = []
        self.placeholder = tk.PhotoImage(master=self.window, width=tokens.LOOK_THUMB[0],
                                         height=tokens.LOOK_THUMB[1])
        for name in LOOKS:
            self.add_card(name)
        self.highlight_look()

    def add_card(self, name):
        index = len(self.cards)
        card = button(self.card_row, name, lambda: self.focus_look(index),
                      image=self.placeholder, compound="top")
        card.image = None
        card.pack(side="left", padx=(0, tokens.SPACE[2]))
        card.bind("<FocusIn>", lambda _: self.show_look(card))
        card.bind("<Left>", lambda _: self.focus_look((index - 1) % len(self.cards)))
        card.bind("<Right>", lambda _: self.focus_look((index + 1) % len(self.cards)))
        card.bind("<Home>", lambda _: self.focus_look(0))
        card.bind("<End>", lambda _: self.focus_look(len(self.cards) - 1))
        self.cards.append(card)

    def create_lut(self):
        if self.image is None or self.window.grab_current() is not None:
            return
        if self.look in self.custom:
            _, base, settings, _ = self.custom[self.look]
        else:
            base, settings = LOOKS[self.look], {}
        LutEditor(self.window, self.create_button, self.palette, self.image,
                  LOOKS, base, settings, self.apply_lut)

    def apply_lut(self, path, base, settings, lut):
        index = next((i for i, item in self.custom.items() if item[0] == path), len(self.cards))
        if index == len(self.cards):
            self.add_card(path.stem)
        self.custom[index] = path, base, settings, lut
        self.custom_thumbnail(index)
        self.choose_look(index)
        self.window.after_idle(self.show_look, self.cards[index])
        if self.export_job is None:
            self.set_status(f"Saved and applied {path.name}", "success")

    def custom_thumbnail(self, index):
        thumb = ImageOps.fit(self.image, tokens.LOOK_THUMB, Image.Resampling.LANCZOS)
        card = self.cards[index]
        card.image = ImageTk.PhotoImage(thumb.filter(self.custom[index][3]), master=self.window)
        card.configure(image=card.image)

    def size_looks(self, event):
        self.strip.configure(height=max(tokens.LOOK_HEIGHT, event.height),
                             scrollregion=self.strip.bbox("all"))

    def focus_look(self, index):
        self.choose_look(index)
        self.cards[index].focus_set()
        return "break"

    def show_look(self, card):
        start = self.strip.canvasx(0)
        width = self.strip.winfo_width()
        x = card.winfo_x()
        end = x + card.winfo_width()
        total = self.strip.bbox("all")[2]
        if x < start:
            self.strip.xview_moveto(x / total)
        elif end > start + width:
            self.strip.xview_moveto((end - width) / total)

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
        self.preview_error = None
        if self.export_job is None:
            self.export_button.state(["!disabled"])
        self.before_button.state(["disabled"])
        for card in self.cards:
            card.configure(image=self.placeholder)
            card.image = None
        self.draw(recenter=True)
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
        self.create_button.state(["disabled"])
        if self.preview_delay is not None:
            self.window.after_cancel(self.preview_delay)
        self.preview_delay = self.window.after(tokens.MOTION_MS["preview_debounce"], self.start_preview)

    def start_preview(self):
        self.preview_delay = None
        key = self.preview_key()
        if self.preview_job is not None:
            return
        if key == self.rendered_key and self.image is not None and not self.preview_error:
            self.create_button.state(["!disabled"])
            if self.export_job is None:
                self.set_status("Ready")
            return
        self.preview_error = None
        if self.image is None:
            self.draw()
        if self.export_job is None:
            self.set_status(f"Developing {self.source.name}…", "secondary")
        self.preview_job = self.executor.submit(make_preview, *key)
        self.window.after(tokens.MOTION_MS["preview_poll"], self.poll_preview, key)

    def poll_preview(self, key):
        if not self.preview_job.done():
            self.window.after(tokens.MOTION_MS["preview_poll"], self.poll_preview, key)
            return
        job, self.preview_job = self.preview_job, None
        if key != self.preview_key():
            if self.preview_delay is None:
                self.start_preview()
            return
        try:
            self.image, thumbs = job.result()
            self.rendered_key = key
        except Exception as error:
            detail = error.args[0] if error.args else None
            self.preview_error = (detail.decode("utf-8", errors="replace")
                                  if isinstance(detail, bytes) else str(error) or type(error).__name__)
            self.before_button.state(["disabled"])
            self.draw()
            if self.export_job is None:
                self.set_status("Preview failed", "danger")
            return
        self.create_button.state(["!disabled"])
        for index in self.custom:
            self.custom_thumbnail(index)
        for card, picture in zip(self.cards, thumbs):
            card.image = ImageTk.PhotoImage(picture, master=self.window)
            card.configure(image=card.image)
        self.update_grade()
        if self.export_job is None:
            self.set_status("Ready")

    def choose_look(self, index):
        self.look = index
        self.before = False
        self.before_button.configure(text="Show neutral")
        self.highlight_look()
        self.update_grade()

    def highlight_look(self):
        for position, card in enumerate(self.cards):
            selected = position == self.look
            card.configure(style="Selected.Look.TButton" if selected else "Look.TButton",
                           takefocus=selected)

    def update_grade(self):
        if self.image is not None:
            lut = self.custom[self.look][3] if self.look in self.custom else filters()[self.look]
            self.graded = self.image.filter(lut) if lut else self.image
        comparable = self.image is not None and self.look and not self.preview_error
        self.before_button.state(["!disabled"] if comparable else ["disabled"])
        self.draw()

    def toggle_before(self):
        self.before = not self.before
        self.before_button.configure(text="Show edit" if self.before else "Show neutral")
        self.draw()

    def draw(self, *, recenter=False):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        previous = self.canvas.bbox("photo")
        center = self.canvas.canvasx(width / 2), self.canvas.canvasy(height / 2)
        self.canvas.delete("all")
        self.canvas.configure(scrollregion=(0, 0, width, height))
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        image = self.image if self.before else self.graded
        if self.preview_error or image is None:
            self.draw_preview_message(width, height)
            return
        if self.zoom.get() == "Fit":
            inset = 2 * (tokens.VIEWER_INSET + tokens.FOCUS_BORDER)
            picture = ImageOps.contain(image, (max(1, width - inset), max(1, height - inset)),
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
        x, y = area_width / 2, area_height / 2
        if previous and not recenter and self.zoom.get() != "Fit":
            left, top, right, bottom = self.canvas.bbox("photo")
            x = left + (center[0] - previous[0]) * (right - left) / (previous[2] - previous[0])
            y = top + (center[1] - previous[1]) * (bottom - top) / (previous[3] - previous[1])
        self.canvas.xview_moveto((x - width / 2) / area_width)
        self.canvas.yview_moveto((y - height / 2) / area_height)

    def draw_preview_message(self, width, height):
        if self.preview_error:
            title, detail = "Preview unavailable", self.preview_error
            self.preview_role = "danger"
        elif self.source:
            title, detail = "Developing preview…", self.source.name
            self.preview_role = "secondary"
        else:
            title, detail = "No photo selected", "Import a Sony ARW file or add a folder to get started."
            self.preview_role = "secondary"
        self.canvas.create_text(width // 2, height // 2 - tokens.SPACE[3], text=title,
                                fill=self.palette[self.preview_role], font=tokens.TYPE["section"].tk,
                                tags=("preview-message",))
        self.canvas.create_text(width // 2, height // 2 + tokens.SPACE[2], text=detail,
                                width=max(1, width - 2 * tokens.VIEWER_INSET), justify="center",
                                anchor="n", fill=self.palette["secondary"],
                                font=tokens.TYPE["body"].tk, tags=("preview-detail",))

    def export_dialog(self):
        if self.source is None or self.export_job is not None or self.window.grab_current() is not None:
            return
        dialog, dismiss = modal(self.window, "Export photos", self.export_button)
        label(dialog, "Export photos", kind="page", anchor="w").pack(fill="x")
        label(dialog, "Applies the current white balance and exposure to each exported photo.",
              color="secondary", anchor="w", wraplength=tokens.DIALOG_TEXT_WIDTH,
              justify="left").pack(fill="x", pady=(tokens.SPACE[1], tokens.SPACE[3]))
        scope = tk.StringVar(dialog, "Current photo")
        mode = tk.StringVar(dialog, "Current look")
        format_var = tk.StringVar(dialog)
        half = tk.BooleanVar(dialog, False)

        def field(title, variable, choices):
            label(dialog, title, kind="label", anchor="w").pack(
                fill="x", pady=(tokens.SPACE[2], tokens.SPACE[1]))
            control = select(dialog, variable, choices, tokens.DIALOG_CHARS)
            control.pack(fill="x")
            return control

        photos = field("Photos", scope, ("Current photo", "All imported photos")
                       if len(self.sources) > 1 else ("Current photo",))
        treatment = field("Treatment", mode, ("Current look", "Neutral", "All looks + LUTs"))
        formats = field("Format", format_var, tuple(EXPORT_FORMATS))
        checkbutton(dialog, "Half resolution", half).pack(anchor="w", pady=tokens.SPACE[3])

        def update_formats(_event=None):
            choices = ("PNG", "JPEG") if self.look and mode.get() == "Current look" else tuple(EXPORT_FORMATS)
            formats.configure(values=choices)
            if format_var.get() not in choices:
                format_var.set(choices[0])

        treatment.bind("<<ComboboxSelected>>", update_formats)
        update_formats()

        def submit():
            sources = self.sources.copy() if scope.get() == "All imported photos" else [self.source]
            if len({source.stem.casefold() for source in sources}) != len(sources):
                messagebox.showerror("Export failed", "Export photos with duplicate filenames separately.",
                                     parent=dialog)
                return
            path = filedialog.askdirectory(parent=dialog, title="Select export folder")
            if not path:
                return
            options = SimpleNamespace(white_balance=BALANCE[self.wb.get()], ev=self.ev.get(),
                                      half_size=half.get(), format=EXPORT_FORMATS[format_var.get()],
                                      looks=mode.get() == "All looks + LUTs")
            look = self.look if mode.get() == "Current look" else 0
            dismiss()
            self.set_status(f"Exporting {len(sources)} photo(s)…", "secondary")
            self.export_button.state(["disabled"])
            custom = None
            if look in self.custom:
                file, _, _, lut = self.custom[look]
                custom = file.stem, lut
            self.export_job = self.executor.submit(export_photos, sources, Path(path), options, look, custom)
            self.window.after(tokens.MOTION_MS["export_poll"], self.poll_export, len(sources), Path(path))

        divider(dialog).pack(fill="x", pady=(0, tokens.SPACE[3]))
        actions = frame(dialog)
        actions.pack(fill="x")
        button(actions, "Choose folder…", submit, primary=True).pack(side="right")
        button(actions, "Cancel", dismiss).pack(side="right", padx=(0, tokens.SPACE[2]))
        apply_colors(dialog, self.palette)
        photos.focus_set()

    def poll_export(self, count, path):
        if not self.export_job.done():
            self.window.after(tokens.MOTION_MS["export_poll"], self.poll_export, count, path)
            return
        job, self.export_job = self.export_job, None
        self.export_button.state(["!disabled"])
        try:
            failures = job.result()
        except Exception as error:
            self.set_status("Export failed", "danger")
            messagebox.showerror("Export failed", str(error), parent=self.window)
            return
        completed = count - len(failures)
        if completed:
            role = "warning" if failures else "success"
            self.set_status(f"Exported {completed} of {count} photo(s) to {path.name or path}", role)
        else:
            self.set_status("Export failed", "danger")
        if failures:
            messagebox.showerror("Export errors", "\n".join(failures), parent=self.window)

    def close(self):
        if self.export_job is not None and not self.export_job.done():
            self.set_status("Export in progress. Close the window after it finishes.", "warning")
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
            if workspace.image is None or any(not card.image for card in workspace.cards):
                raise RuntimeError(f"Could not render the bundled RAW sample. {workspace.status.get()}")
        finally:
            workspace.close()
    else:
        Workspace(root)
        root.mainloop()
