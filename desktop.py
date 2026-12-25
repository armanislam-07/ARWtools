"""Desktop workspace for developing Sony ARW photos."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from functools import lru_cache, partial
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk

from PIL import Image, ImageCms, ImageFilter, ImageOps, ImageTk

from develop import collect_sources, decode_raw, develop, write_output
from grade import LUT_SIZE, STYLES, build_luts

import design_tokens as tokens
from lut_editor import LutEditor
from preview import Preview, scope_canvas
from studio_style import rounded_thumbnail
from ui_components import (apply_colors, button, checkbutton, configure_styles, divider,
                           frame, heading, label, modal, scrollbar, select, slider, themed)

ROOT = Path(__file__).resolve().parent
LOOKS = ("Neutral", "Warm Golden", "Cool Editorial", "Teal & Amber", "Faded Film", "Black & White")
BALANCE = {"As shot": "camera", "Auto": "auto", "Daylight": "daylight"}
EXPORT_FORMATS = {"TIFF · 16-bit": "tiff", "JPEG": "jpg", "PNG": "png"}
PREVIEW_READY = "Ready    ·    Double-click to zoom     /     Space to compare     /     F for focus"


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


def embedded_thumbnail(source):
    """Use the camera JPEG for the project list without developing a full RAW."""
    import rawpy

    with rawpy.imread(str(source)) as raw:
        thumb = raw.extract_thumb()
        if thumb.format != rawpy.ThumbFormat.JPEG:
            return None
        with Image.open(BytesIO(thumb.data)) as jpeg:
            jpeg.draft("RGB", tokens.PROJECT_THUMB)
            image = ImageOps.exif_transpose(jpeg)
            return ImageOps.fit(image.convert("RGB"), tokens.PROJECT_THUMB, Image.Resampling.LANCZOS)


def capture_info(source):
    """Only read camera and exposure tags. EXIF is optional on a decodable RAW."""
    try:
        import tifffile

        with tifffile.TiffFile(source) as raw:
            tags = raw.pages[0].tags
            model = tags.valueof("Model", "")
            exif = tags.valueof("ExifTag", {})

        def rational(key):
            numerator, denominator = exif.get(key, (0, 1))
            return numerator / denominator if denominator else 0

        aperture = rational("FNumber")
        seconds = rational("ExposureTime")
        iso = exif.get("ISOSpeedRatings")
        focal = rational("FocalLength")
        shutter = f"1/{round(1 / seconds)} s" if 0 < seconds <= .5 else f"{seconds:g} s"
        return (model, f"ƒ/{aperture:g}" if aperture else "", shutter if seconds else "",
                f"ISO {iso}" if iso else "", f"{focal:g} mm" if focal else "")
    except Exception:
        # Some Sony variants can be developed by LibRaw but have no readable TIFF tags.
        return ()


def load_preview(source, wb, ev):
    return make_preview(source, wb, ev), capture_info(source)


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
        self.image = self.graded = None
        self.custom = {}
        self.look = 0
        self.comparison = "Edited"
        self.focus_mode = False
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
        self.draw()

    def build(self):
        self.build_toolbar()
        self.build_status()
        body = frame(self.window, surface="base")
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        self.project = self.build_project(body)
        center = frame(body)
        center.grid(row=0, column=1, sticky="nsew")
        self.inspector = self.build_inspector(body)
        self.build_viewer(center)
        self.layout_width = self.short = None
        self.window.bind("<Configure>", self.resize)

    def build_toolbar(self):
        top = frame(self.window, padx=tokens.TOOLBAR_PADDING[0], pady=tokens.TOOLBAR_PADDING[1])
        top.pack(fill="x")
        divider(self.window).pack(fill="x")
        mark = label(top)
        mark.studio_icon = ("aperture", "accent")
        mark.pack(side="left", padx=(0, tokens.SPACE[1]))
        label(top, "RX100 Studio", kind="page").pack(side="left")
        frame(top, surface="divider", width=tokens.BORDER, height=tokens.SPACE[6]).pack(
            side="left", padx=tokens.SPACE[4])
        self.import_button = button(top, "Import files", self.import_files, icon="import")
        self.import_button.pack(side="left")
        self.folder_button = button(top, "Add folder", self.import_folder, compact=True, icon="folder")
        self.folder_button.pack(side="left", padx=tokens.SPACE[2])
        self.export_button = button(top, "Export", self.export_dialog, primary=True, icon="export")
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
        label(footer, "Sony ARW    /    sRGB", kind="metadata", color="muted").pack(side="right")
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
        row = frame(project)
        row.pack(fill="x", padx=tokens.PANEL_INSET, pady=tokens.SPACE[3])
        label(row, "PROJECT", kind="eyebrow", color="muted").pack(side="left")
        self.count = label(row, "0 photos", kind="caption", color="secondary")
        self.count.pack(side="right")
        navigator = frame(project)
        navigator.pack(side="bottom", fill="x")
        divider(navigator).pack(fill="x")
        header = frame(navigator)
        header.pack(fill="x", padx=tokens.PANEL_INSET, pady=tokens.SPACE[2])
        label(header, "NAVIGATOR", kind="eyebrow", color="muted").pack(side="left")
        label(header, textvariable=self.zoom, kind="metadata", color="secondary").pack(side="right")
        self.navigator = scope_canvas(navigator)
        self.navigator.configure(height=tokens.NAVIGATOR_HEIGHT)
        self.navigator.pack(fill="x", padx=tokens.PANEL_INSET, pady=(0, tokens.SPACE[3]))
        listing = frame(project, highlightthickness=tokens.FOCUS_BORDER)
        listing.theme_roles["highlightbackground"] = "panel"
        listing.pack(fill="both", expand=True, padx=tokens.SPACE[2], pady=(0, tokens.SPACE[2]))
        listing.rowconfigure(0, weight=1)
        listing.columnconfigure(0, weight=1)
        self.library = ttk.Treeview(listing, show="tree", selectmode="browse", style="Project.Treeview")
        self.library.column("#0", width=1, minwidth=1, stretch=True)
        self.project_photos = {}
        self.pending_thumbs = deque()
        self.thumb_job = None
        self.blank_thumb = tk.PhotoImage(master=self.window, width=tokens.PROJECT_THUMB[0],
                                         height=tokens.PROJECT_THUMB[1])
        self.library.bind("<FocusIn>", lambda _: listing.configure(highlightbackground=self.palette["focus"]))
        self.library.bind("<FocusOut>", lambda _: listing.configure(highlightbackground=self.palette["panel"]))
        self.library.grid(row=0, column=0, sticky="nsew")
        vertical = scrollbar(listing, self.library.yview)
        horizontal = scrollbar(listing, self.library.xview, "horizontal")
        self.library.configure(
            yscrollcommand=lambda first, last: self.show_scrollbar(
                vertical, first, last, row=0, column=1, sticky="ns"),
            xscrollcommand=lambda first, last: self.show_scrollbar(horizontal, first, last),
        )
        self.library.bind("<<TreeviewSelect>>", self.select_photo)
        return project

    @staticmethod
    def show_scrollbar(bar, first, last, *, row=1, column=0, sticky="ew"):
        bar.set(first, last)
        if float(first) == 0 and float(last) == 1:
            bar.grid_remove()
        else:
            bar.grid(row=row, column=column, sticky=sticky)

    def build_viewer(self, center):
        viewer = frame(center, padx=tokens.SPACE[3], pady=tokens.SPACE[2])
        viewer.pack(fill="x")
        label(viewer, textvariable=self.file_label, kind="label", anchor="w", width=1).pack(
            side="left", fill="x", expand=True)
        zoom = select(viewer, self.zoom, ("Fit", "50%", "100%", "200%"), tokens.ZOOM_CHARS)
        self.before_button = button(viewer, "Show neutral", partial(self.compare, "Neutral"), compact=True)
        self.pair_button = button(viewer, "Pair", partial(self.compare, "Pair"), compact=True, icon="pair")
        self.focus_button = button(viewer, "Focus", self.toggle_focus, compact=True, icon="focus")
        self.focus_button.pack(side="right", padx=(tokens.SPACE[1], 0))
        self.pair_button.pack(side="right", padx=(tokens.SPACE[1], 0))
        self.before_button.pack(side="right", padx=(tokens.SPACE[2], 0))
        zoom.pack(side="right")
        zoom.bind("<<ComboboxSelected>>", lambda _: self.draw(recenter=True))
        self.preview = Preview(center, self.navigator, self.histogram, self.zoom, self.before_button.invoke)
        self.canvas = self.preview.canvas
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<Motion>", self.sample_rgb)
        self.canvas.bind("<Leave>", lambda _: self.sample_rgb())
        self.canvas.bind("<f>", lambda _: self.toggle_focus())
        self.window.bind("<Escape>", lambda _: self.toggle_focus() if self.focus_mode else None)
        self.filmstrip = frame(center)
        self.filmstrip.pack(fill="x")
        self.build_looks(self.filmstrip)

    def toggle_focus(self):
        if self.window.grab_current() is not None:
            return
        self.focus_mode = not self.focus_mode
        if self.focus_mode:
            self.project.grid_remove()
            self.inspector.grid_remove()
            self.filmstrip.pack_forget()
        else:
            self.project.grid()
            self.inspector.grid()
            self.filmstrip.pack(fill="x")
        self.focus_button.configure(text="  Exit focus" if self.focus_mode else "  Focus",
                                    style="Active.Tool.TButton" if self.focus_mode else "Tool.TButton")
        self.canvas.focus_set()
        return "break"

    def build_inspector(self, body):
        inspector = frame(body, width=tokens.INSPECTOR_WIDTH[1])
        inspector.grid(row=0, column=2, sticky="nsew", padx=(tokens.BORDER, 0))
        inspector.pack_propagate(False)
        header = frame(inspector)
        header.pack(fill="x", padx=tokens.PANEL_INSET, pady=tokens.SPACE[3])
        label(header, "HISTOGRAM", kind="eyebrow", color="muted").pack(side="left")
        label(header, "RGB", kind="metadata", color="secondary").pack(side="right")
        self.histogram = scope_canvas(inspector)
        self.histogram.pack(fill="x", padx=tokens.PANEL_INSET)
        readout = frame(inspector)
        readout.pack(fill="x", padx=tokens.PANEL_INSET, pady=tokens.SPACE[2])
        self.rgb = []
        for i, channel in enumerate("RGB"):
            field = frame(readout)
            field.grid(row=0, column=i, sticky=("w", "", "e")[i])
            readout.columnconfigure(i, weight=1)
            label(field, channel, kind="eyebrow", color="channel_" + channel).pack(side="left")
            value = label(field, "—", kind="metadata", color="secondary", width=3, anchor="e")
            value.pack(side="left")
            self.rgb.append(value)
        divider(inspector).pack(fill="x")
        heading(inspector, "Adjustments")
        fields = frame(inspector, padx=tokens.PANEL_INSET)
        fields.pack(fill="x")
        label(fields, "White balance", anchor="w").pack(fill="x", pady=(0, tokens.SPACE[2]))
        wb = select(fields, self.wb, tuple(BALANCE))
        wb.pack(fill="x")
        wb.bind("<<ComboboxSelected>>", lambda _: self.schedule_preview())
        row = frame(fields)
        row.pack(fill="x", pady=(tokens.SPACE[5], 0))
        label(row, "Exposure").pack(side="left")
        self.exposure = label(row, "+0.00 EV", kind="metadata", color="accent")
        self.exposure.pack(side="right")
        self.ev_slider = slider(fields, self.ev, -2, 3, .05, self.exposure_changed)
        self.ev_slider.pack(fill="x", pady=(tokens.SPACE[2], tokens.SPACE[1]))
        limits = frame(fields)
        limits.pack(fill="x")
        label(limits, "−2", kind="metadata", color="muted").pack(side="left")
        label(limits, "0", kind="metadata", color="muted").place(relx=.4, rely=.5, anchor="center")
        label(limits, "+3", kind="metadata", color="muted").pack(side="right")
        self.reset_button = button(fields, "Reset adjustments", self.reset, icon="reset")
        self.reset_button.pack(fill="x", pady=tokens.SPACE[4])

        self.info = frame(inspector)
        divider(self.info).pack(fill="x")
        self.info_heading = label(self.info, "CAPTURE", kind="eyebrow", color="muted", anchor="w")
        self.info_heading.pack(fill="x", padx=tokens.PANEL_INSET, pady=tokens.SPACE[3])
        self.details = details = frame(self.info)
        details.pack(fill="x", padx=tokens.PANEL_INSET, pady=(0, tokens.SPACE[3]))
        self.camera = label(details, kind="label", anchor="w", width=1)
        self.camera.pack(fill="x", pady=(0, tokens.SPACE[2]))
        values = frame(details)
        values.pack(fill="x")
        self.capture_fields = []
        for i in range(4):
            value = label(values, kind="metadata", color="secondary", anchor="w")
            values.columnconfigure(i % 2, weight=1)
            value.grid(row=i // 2, column=i % 2, sticky="ew", pady=tokens.BORDER)
            self.capture_fields.append(value)
        return inspector

    def set_info(self, info):
        if not any(info):
            self.info.pack_forget()
            return
        self.camera.configure(text=info[0])
        for field, text in zip(self.capture_fields, info[1:]):
            field.configure(text=text or "—")
        self.info.pack(side="bottom", fill="x")

    def sample_rgb(self, event=None):
        pixel = self.preview.sample(event.x, event.y) if event else None
        for value, channel in zip(self.rgb, pixel or ("—",) * 3):
            value.configure(text=channel)

    def resize(self, event):
        if event.widget is not self.window:
            return
        short = event.height < tokens.COMPACT_HEIGHT
        if self.short != short:
            self.short = short
            self.histogram.configure(height=tokens.SHORT_HISTOGRAM if short else tokens.SCOPE_HEIGHT)
            if short:
                self.info_heading.pack_forget()
                self.details.pack_configure(pady=tokens.SPACE[2])
            else:
                self.info_heading.pack(before=self.details, fill="x", padx=tokens.PANEL_INSET, pady=tokens.SPACE[3])
                self.details.pack_configure(pady=(0, tokens.SPACE[4]))
        width_class = int(event.width >= tokens.COMPACT_WIDTH)
        if self.layout_width == width_class:
            return
        self.layout_width = width_class
        padding = tokens.CONTROL_PADDING if width_class else tokens.TOOL_PADDING
        self.import_button.configure(text="  Import files" if width_class else "  Import", padding=padding)
        self.folder_button.configure(text="  Add folder" if width_class else "  Folder", padding=padding)
        self.export_button.configure(padding=padding)
        self.project.configure(width=tokens.RAIL_WIDTH[width_class])
        self.inspector.configure(width=tokens.INSPECTOR_WIDTH[width_class])
        self.draw()

    def build_looks(self, center):
        header = frame(center)
        header.pack(fill="x", padx=tokens.SPACE[3], pady=tokens.SPACE[2])
        label(header, "LOOKS", kind="eyebrow", color="muted").pack(side="left")
        self.active_look = label(header, "", color="accent", anchor="w", width=1)
        self.active_look.pack(side="left", fill="x", expand=True, padx=tokens.SPACE[3])
        self.create_button = button(header, "Create LUT", self.create_lut, compact=True, icon="plus")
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
        self.strip.bind("<Configure>", lambda _: self.show_look(self.cards[self.look]))

    def add_card(self, name):
        index = len(self.cards)
        card = button(self.card_row, name, lambda: self.focus_look(index),
                      image=self.placeholder, compound="top", width=0)
        card.image = None
        card.pack(side="left", padx=(tokens.LOOK_GAP if index else 0, 0))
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
        if self.export_job is None:
            self.set_status(f"Saved and applied {path.name}", "success")

    def custom_thumbnail(self, index):
        thumb = ImageOps.fit(self.image, tokens.LOOK_THUMB, Image.Resampling.LANCZOS)
        card = self.cards[index]
        card.image = ImageTk.PhotoImage(rounded_thumbnail(thumb.filter(self.custom[index][3])), master=self.window)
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
        text_font = font.Font(root=self.window, font=tokens.TYPE["body"].tk)
        longest = self.library.column("#0", "minwidth")
        for source in sources:
            if source not in self.sources:
                self.sources.append(source)
                self.library.insert("", "end", iid=str(len(self.sources) - 1),
                                    text=f"  {source.name}", image=self.blank_thumb)
                row_width = text_font.measure("  " + source.name) + tokens.PROJECT_THUMB[0] + tokens.SPACE[4]
                longest = max(longest, row_width)
        self.library.column("#0", minwidth=longest, width=longest)
        self.count.configure(text=f"{len(self.sources)} {'photo' if len(self.sources) == 1 else 'photos'}")
        if len(self.sources) > first:
            self.library.selection_set(str(first))
            self.library.focus(str(first))
            self.library.see(str(first))
            self.select_photo()
            self.pending_thumbs.extend(range(first + 1, len(self.sources)))
            if self.thumb_job is None:
                self.next_thumbnail()

    def set_thumbnail(self, index, picture):
        photo = ImageTk.PhotoImage(rounded_thumbnail(picture), master=self.window)
        self.project_photos[index] = photo
        self.library.item(str(index), image=photo)

    def next_thumbnail(self):
        # Submit only one at a time so interactive previews and export can go first.
        while self.pending_thumbs:
            index = self.pending_thumbs.popleft()
            if index not in self.project_photos:
                self.thumb_job = self.executor.submit(embedded_thumbnail, self.sources[index])
                self.window.after(tokens.MOTION_MS["preview_poll"], self.poll_thumbnail, index)
                break

    def poll_thumbnail(self, index):
        if not self.thumb_job.done():
            self.window.after(tokens.MOTION_MS["preview_poll"], self.poll_thumbnail, index)
            return
        job, self.thumb_job = self.thumb_job, None
        # Missing or malformed embedded JPEGs must not affect the actual RAW preview.
        if index not in self.project_photos and job.exception() is None:
            picture = job.result()
            if picture is not None:
                self.set_thumbnail(index, picture)
        self.next_thumbnail()

    def select_photo(self, _=None):
        indices = self.library.selection()
        if not indices:
            return
        source = self.sources[int(indices[0])]
        if self.source == source:
            return
        self.source = source
        self.file_label.set(self.source.name)
        self.preview_error = None
        if self.export_job is None:
            self.export_button.state(["!disabled"])
        self.clear_preview()
        self.schedule_preview()

    def clear_preview(self):
        self.image = self.graded = None
        self.comparison = "Edited"
        self.set_info(())
        for card in self.cards:
            card.configure(image=self.placeholder)
            card.image = None
        self.draw(recenter=True)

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
                self.set_status(PREVIEW_READY)
            return
        self.preview_error = None
        if self.image is None:
            self.draw()
        if self.export_job is None:
            self.set_status(f"Developing {self.source.name}…", "secondary")
        self.preview_job = self.executor.submit(load_preview, *key)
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
            (self.image, thumbs), info = job.result()
            self.rendered_key = key
        except Exception as error:
            detail = error.args[0] if error.args else None
            self.preview_error = (detail.decode("utf-8", errors="replace")
                                  if isinstance(detail, bytes) else str(error) or type(error).__name__)
            self.clear_preview()
            if self.export_job is None:
                self.set_status("Preview failed", "danger")
            return
        self.create_button.state(["!disabled"])
        self.set_info(info)
        photo = ImageOps.fit(self.image, tokens.PROJECT_THUMB, Image.Resampling.LANCZOS)
        self.set_thumbnail(self.sources.index(self.source), photo)
        for index in self.custom:
            self.custom_thumbnail(index)
        for card, picture in zip(self.cards, thumbs):
            card.image = ImageTk.PhotoImage(rounded_thumbnail(picture), master=self.window)
            card.configure(image=card.image)
        self.update_grade()
        if self.export_job is None:
            self.set_status(PREVIEW_READY)

    def choose_look(self, index):
        self.look = index
        if not index or self.comparison == "Neutral":
            self.comparison = "Edited"
        self.highlight_look()
        self.window.after_idle(self.show_look, self.cards[index])
        self.update_grade()

    def highlight_look(self):
        self.active_look.configure(text=self.cards[self.look].cget("text"))
        for position, card in enumerate(self.cards):
            selected = position == self.look
            card.configure(style="Selected.Look.TButton" if selected else "Look.TButton",
                           takefocus=selected)

    def update_grade(self):
        if self.image is not None:
            lut = self.custom[self.look][3] if self.look in self.custom else filters()[self.look]
            self.graded = self.image.filter(lut) if lut else self.image
        self.draw()

    def compare(self, mode):
        self.comparison = "Edited" if mode == self.comparison else mode
        self.draw()

    def draw(self, *, recenter=False):
        ready = self.graded is not None and not self.preview_error
        neutral = self.comparison == "Neutral"
        self.before_button.configure(text=("Show edit" if neutral else "Show neutral") if self.layout_width
                                     else ("Edit" if neutral else "Neutral"))
        self.pair_button.configure(text="  Single" if self.comparison == "Pair" else "  Pair")
        for control, mode in ((self.before_button, "Neutral"), (self.pair_button, "Pair")):
            selected = ready and self.comparison == mode
            control.configure(style="Active.Tool.TButton" if selected else "Tool.TButton")
            control.state(["!disabled"] if ready and self.look else ["disabled"])
        images = ()
        if ready:
            if self.comparison == "Pair":
                images = (self.image, self.graded)
            else:
                images = (self.image if neutral else self.graded,)
        name = "Edited" if self.look in self.custom else LOOKS[self.look]
        self.preview.show(images, name, self.palette, recenter)
        self.sample_rgb()
        if not ready:
            self.draw_preview_message(self.canvas.winfo_width(), self.canvas.winfo_height())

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
        label(dialog, f"White balance   {self.wb.get()}     ·     {self.ev.get():+.2f} EV",
              color="secondary", anchor="w").pack(fill="x", pady=(tokens.SPACE[1], tokens.SPACE[3]))
        all_photos = f"All imported photos ({len(self.sources)})"
        current = f"Current · {self.cards[self.look].cget('text')}" if self.look else "Neutral"
        scope = tk.StringVar(dialog, "Current photo")
        mode = tk.StringVar(dialog, current)
        format_var = tk.StringVar(dialog)
        half = tk.BooleanVar(dialog, False)

        def field(title, variable, choices):
            label(dialog, title, kind="label", anchor="w").pack(
                fill="x", pady=(tokens.SPACE[2], tokens.SPACE[1]))
            control = select(dialog, variable, choices, tokens.DIALOG_CHARS)
            control.pack(fill="x")
            return control

        photos = field("Photos", scope, ("Current photo", all_photos)
                       if len(self.sources) > 1 else ("Current photo",))
        treatments = ("Neutral", "All looks + LUTs")
        treatment = field("Treatment", mode, (current, *treatments) if self.look else treatments)
        formats = field("Format", format_var, tuple(EXPORT_FORMATS))
        checkbutton(dialog, "Half resolution", half).pack(anchor="w", pady=tokens.SPACE[3])

        summary = label(dialog, color="secondary", anchor="w", justify="left",
                        wraplength=tokens.DIALOG_TEXT_WIDTH)
        summary.pack(fill="x", pady=(0, tokens.SPACE[3]))

        def update_formats(_event=None):
            choices = ("PNG", "JPEG") if self.look and mode.get() == current else tuple(EXPORT_FORMATS)
            if mode.get() == "All looks + LUTs":
                detail = "Neutral in the chosen format, five preset PNGs, a comparison sheet and five LUTs per photo."
            elif self.look and mode.get() == current:
                detail = "Exports the selected look, even when the preview shows Neutral."
            else:
                detail = "Exports white balance and exposure adjustments without a color look."
            summary.configure(text=detail)
            formats.configure(values=choices)
            if format_var.get() not in choices:
                format_var.set(choices[0])

        treatment.bind("<<ComboboxSelected>>", update_formats)
        update_formats()

        def submit():
            sources = self.sources.copy() if scope.get() == all_photos else [self.source]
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
            look = self.look if mode.get() == current else 0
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
