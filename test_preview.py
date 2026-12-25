"""Viewport math and desktop interaction regressions."""
from concurrent.futures import Future
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image, ImageColor

import design_tokens as tokens
from desktop import LOOKS, ROOT, Workspace, capture_info, embedded_thumbnail
from preview import Viewport, rgb_histogram


class PreviewTests(unittest.TestCase):
    def test_sample_capture_and_project_thumbnail(self):
        sample = ROOT / "ex" / "_DSC7700.ARW"
        self.assertEqual(capture_info(sample), ("DSC-RX100M7", "ƒ/4.5", "1/160 s", "ISO 160", "9 mm"))
        self.assertEqual(embedded_thumbnail(sample).size, tokens.PROJECT_THUMB)
        with patch("tifffile.TiffFile", side_effect=ValueError("No EXIF")):
            self.assertEqual(capture_info(sample), ())

    def test_fit_preserves_both_orientations(self):
        for size, expected in [((1200, 800), (300, 200)), ((800, 1200), (160, 240))]:
            view = Viewport.fit(size, (300, 240), "Fit", (0, 0))
            self.assertEqual(view.size, expected)
            self.assertEqual(view.box, (0, 0, *size))

    def test_zoom_clamps_to_image_and_keeps_native_pixels_aligned(self):
        view = Viewport.fit((900, 600), (201, 101), "100%", (450, 300))
        self.assertTrue(all(float(n).is_integer() for n in view.box))
        for zoom, box in [("50%", (0, 400, 400, 600)), ("200%", (0, 550, 100, 600))]:
            view = Viewport.fit((900, 600), (200, 100), zoom, (-150, 900))
            self.assertEqual(view.box, box)
            self.assertEqual(Viewport.fit((900, 600), (200, 100), zoom, view.center), view)

    def test_histogram_uses_rgb_order_and_combines_overlaps(self):
        palette = tokens.THEMES["Studio"]
        for pixel, expected in [((10, 40, 90), {10: 1, 40: 2, 90: 4}), ((50, 50, 50), {50: 7})]:
            photo = Image.new("RGB", (5, 5), pixel)
            graph = rgb_histogram(photo, (256, 100), palette)
            for x, channel in expected.items():
                color = ImageColor.getrgb(tokens.HISTOGRAM_COLORS[channel])
                self.assertEqual(graph.getpixel((x, 10)), color)
            self.assertEqual(graph.getpixel((120, 10)), ImageColor.getrgb(palette["viewer"]))


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        with patch.object(Workspace, "add_sources"):
            self.app = Workspace(self.root)
        self.addCleanup(self.app.close)
        self.root.geometry("840x600")
        self.root.update()

    def load(self):
        app = self.app
        app.source = Path("sample.ARW")
        app.sources = [app.source]
        app.export_button.state(["!disabled"])
        app.image = Image.new("RGB", (1100, 800), (95, 37, 110))
        app.choose_look(3)
        self.root.update()

    def test_focus_restores_panels_and_comparison(self):
        self.load()
        app = self.app
        app.pair_button.invoke()
        width = app.canvas.winfo_width()
        app.canvas.focus_force()
        self.root.update()
        app.canvas.event_generate("<f>")
        self.root.update()
        self.assertGreater(app.canvas.winfo_width(), width)
        for panel in (app.project, app.inspector, app.filmstrip):
            self.assertFalse(panel.winfo_ismapped())
        app.canvas.event_generate("<Escape>")
        self.root.update()
        self.assertEqual(app.canvas.winfo_width(), width)
        self.assertEqual(app.comparison, "Pair")
        self.assertIs(self.root.focus_get(), app.canvas)
        self.assertTrue(app.filmstrip.winfo_ismapped())

    def test_picker_reads_correct_pane_and_clears_in_gutter(self):
        self.load()
        app = self.app
        app.pair_button.invoke()
        for image, item in zip((app.image, app.graded), app.canvas.find_withtag("photo")):
            x, y, right, bottom = app.canvas.bbox(item)
            app.canvas.event_generate("<Motion>", x=(x + right) // 2, y=(y + bottom) // 2)
            self.assertEqual(tuple(int(field["text"]) for field in app.rgb), image.getpixel((0, 0)))
        app.canvas.event_generate("<Motion>", x=0, y=0)
        self.assertEqual([field["text"] for field in app.rgb], ["—"] * 3)

    def test_exposure_steps_and_lut_controls(self):
        self.load()
        app = self.app
        with patch.object(app, "schedule_preview"):
            app.ev_slider.focus_force()
            self.root.update()
            app.ev_slider.event_generate("<Right>")
            self.assertEqual(app.ev.get(), .05)
            app.ev_slider.set(.83)
            self.assertEqual(app.ev.get(), .85)
            self.assertEqual(app.exposure["text"], "+0.85 EV")
            app.ev_slider.event_generate("<Home>")
            self.assertEqual(app.ev.get(), -2)
            app.reset()
            self.assertEqual(app.ev.get(), 0)
        app.create_lut()
        self.root.update()
        dialog = self.root.grab_current()
        controls = [w for row in dialog.winfo_children() for w in row.winfo_children()
                    if isinstance(w, ttk.Scale)]
        self.assertEqual(len(controls), 6)
        controls[1].set(18.7)
        self.assertEqual(controls[1].get(), 19)
        dialog.focus_force()
        self.root.update()
        dialog.event_generate("<Escape>")
        self.root.update()
        self.assertIsNone(self.root.grab_current())

    def test_project_selection_and_thumbnail_failure(self):
        app = self.app
        paths = [Path("first.ARW"), Path("second.ARW")]
        with patch("desktop.collect_sources", return_value=paths), patch.object(app, "schedule_preview"), \
             patch("desktop.embedded_thumbnail", side_effect=ValueError("No JPEG")):
            app.add_sources(paths)
            self.assertEqual(app.source, paths[0])
            app.library.focus_force()
            self.root.update()
            app.library.event_generate("<Down>")
            self.root.update()
            self.assertEqual(app.source, paths[1])
            while app.thumb_job:
                self.root.tk.dooneevent(0)
            self.assertFalse(app.project_photos)
            self.assertEqual(app.library.selection(), ("1",))

    def test_pair_navigation_keyboard_and_themes(self):
        self.load()
        app = self.app
        app.pair_button.invoke()
        for theme in tokens.THEMES:
            app.theme.set(theme)
            app.apply_theme()
            self.root.update()
            self.assertEqual(len(app.canvas.find_withtag("photo")), 2)
            self.assertEqual(app.histogram.cget("background"), app.palette["viewer"])
            self.assertEqual(app.reset_button.winfo_height(), app.reset_button.winfo_reqheight())
        x, y, right, bottom = app.navigator.bbox("scope")
        app.navigator.event_generate("<Button-1>", x=(x + right) // 2, y=(y + bottom) // 2)
        self.assertEqual(app.zoom.get(), "100%")
        self.assertTrue(app.navigator.find_withtag("viewport"))
        cx, cy = app.preview.center
        app.canvas.focus_force()
        self.root.update()
        app.canvas.event_generate("<Right>")
        self.assertGreater(app.preview.center[0], cx)
        self.assertEqual(app.preview.center[1], cy)
        app.canvas.event_generate("<space>")
        self.assertEqual(app.comparison, "Neutral")
        self.assertIs(app.preview.images[0], app.image)
        app.canvas.event_generate("<space>")
        self.assertIs(app.preview.images[0], app.graded)
        app.preview.toggle_zoom(SimpleNamespace(x=100, y=100))
        self.assertEqual(app.zoom.get(), "Fit")
        self.assertFalse(app.navigator.find_withtag("viewport"))
        app.focus_look(3)
        self.root.update()
        app.cards[3].event_generate("<End>")
        self.root.update()
        self.assertEqual(app.look, len(LOOKS) - 1)
        last = app.cards[-1]
        self.assertLessEqual(last.winfo_x() + last.winfo_width(), app.strip.canvasx(app.strip.winfo_width()))
        app.reset_button.invoke()
        self.root.update()
        self.assertEqual(app.strip.xview()[0], 0)
        self.assertTrue(app.pair_button.instate(["disabled"]))

    def test_empty_loading_and_failed_preview_clear_comparison(self):
        app = self.app
        self.assertEqual(app.canvas.itemcget("preview-message", "text"), "No photo selected")
        self.load()
        app.pair_button.invoke()
        app.clear_preview()
        self.assertEqual(app.canvas.itemcget("preview-message", "text"), "Developing preview…")
        app.preview_job = Future()
        app.preview_job.set_exception(ValueError("Bad RAW"))
        app.poll_preview(app.preview_key())
        self.assertEqual(app.canvas.itemcget("preview-detail", "text"), "Bad RAW")
        self.assertTrue(app.before_button.instate(["disabled"]))
        self.assertFalse(app.navigator.find_all())
        self.assertFalse(app.histogram.find_all())
        self.assertEqual(app.status_role, "danger")

    def test_export_names_edit_during_neutral_comparison_and_cancels(self):
        self.load()
        app = self.app
        app.before_button.invoke()
        app.export_dialog()
        self.root.update()
        dialog = self.root.grab_current()
        _, treatment, formats = [w for w in dialog.winfo_children() if isinstance(w, ttk.Combobox)]
        self.assertIn(LOOKS[app.look], treatment.get())
        self.assertEqual(formats["values"], ("PNG", "JPEG"))
        treatment.set("Neutral")
        treatment.event_generate("<<ComboboxSelected>>")
        self.assertIn("TIFF · 16-bit", formats["values"])
        dialog.focus_force()
        self.root.update()
        dialog.event_generate("<Escape>")
        self.root.update()
        self.assertIsNone(self.root.grab_current())
        self.assertEqual(self.root.focus_get(), app.export_button)
        self.assertIsNone(app.export_job)
        self.assertEqual(app.comparison, "Neutral")
