"""Small, theme-aware image elements for standard ttk widgets."""
from math import cos, pi, sin

from PIL import Image, ImageDraw, ImageTk

import design_tokens as tokens


# Line paths share a 16-unit drawing grid. The labels remain native text.
PATHS = {
    "import": [[(8, 1), (8, 10)], [(4, 6), (8, 10), (12, 6)], [(1, 10), (1, 14), (15, 14), (15, 10)]],
    "export": [[(8, 11), (8, 1)], [(4, 5), (8, 1), (12, 5)], [(2, 8), (2, 14), (14, 14), (14, 8)]],
    "folder": [[(1, 13), (1, 3), (6, 3), (8, 5), (15, 5), (15, 13), (1, 13)]],
    "plus": [[(8, 2), (8, 14)], [(2, 8), (14, 8)]],
    "pair": [[(1, 2), (15, 2), (15, 14), (1, 14), (1, 2)], [(8, 2), (8, 14)]],
    "focus": [[(1, 6), (1, 2), (5, 2)], [(11, 2), (15, 2), (15, 6)],
              [(1, 10), (1, 14), (5, 14)], [(11, 14), (15, 14), (15, 10)]],
    "arrow": [[(4, 6), (8, 10), (12, 6)]],
    "reset": [[(1, 2), (1, 7), (6, 7)], [(1, 7), (3, 4), (6, 2), (10, 2), (13, 4),
               (14, 8), (13, 12), (10, 14), (6, 14), (3, 12)]],
}


def symbol(name, color):
    size = tokens.BRAND_SIZE if name == "aperture" else tokens.ICON_SIZE
    image = Image.new("RGBA", (96, 96))
    draw = ImageDraw.Draw(image)
    if name == "aperture":
        draw.ellipse((1, 1, 94, 94), fill=color)
        for i in range(6):
            a = i * pi / 3
            point = 48 + 19 * cos(a), 48 + 19 * sin(a)
            end = point[0] + 50 * cos(a + pi / 3), point[1] + 50 * sin(a + pi / 3)
            draw.line([point, end], fill=0, width=5)
        draw.regular_polygon((48, 48, 21), 6, rotation=30, fill=0)
    else:
        for path in PATHS[name]:
            draw.line([(x * 6, y * 6) for x, y in path], fill=color, width=8, joint="curve")
    return image.resize((size, size), Image.Resampling.LANCZOS)


def surface(size, radius, color, outline=None, stroke=1):
    w, h = size
    image = Image.new("RGBA", (4 * w, 4 * h))
    ImageDraw.Draw(image).rounded_rectangle((0, 0, 4*w-1, 4*h-1), radius * 4, fill=color,
                                           outline=outline, width=4*stroke)
    return image.resize(size, Image.Resampling.LANCZOS)


def rounded_thumbnail(picture):
    rounded = picture.copy()
    rounded.putalpha(surface(picture.size, tokens.RADII["small"], "white").getchannel("A"))
    return rounded


def configure_elements(style, palette):
    # Keep images alive with the style and repaint them in place on theme changes.
    if not hasattr(style, "studio_images"):
        style.studio_images = {}

    def element(name, pictures, border=0, **kwargs):
        if name in style.studio_images:
            for photo, picture in zip(style.studio_images[name], pictures.values()):
                photo.paste(picture)
            return
        photos = [ImageTk.PhotoImage(p, master=style.master) for p in pictures.values()]
        style.studio_images[name] = photos
        default, *variants = photos
        states = list(zip(list(pictures)[1:], variants))
        style.element_create(name, "image", default, *states, border=border, padding=0, **kwargs)

    c = palette
    radius = tokens.CONTROL_RADIUS
    edge = radius + 1

    def plate(fill, line=None, width=1):
        return surface((edge*2+1, edge*2+1), radius, c[fill], c[line or fill], width)

    for name, fill, line, text, padding in (
        ("Studio.TButton", "control", "divider", "text", tokens.CONTROL_PADDING),
        ("Tool.TButton", "panel", "panel", "secondary", tokens.TOOL_PADDING),
        ("Active.Tool.TButton", "selection", "selection", "accent", tokens.TOOL_PADDING),
        ("Primary.TButton", "accent", "accent", "accent_text", tokens.CONTROL_PADDING),
        ("Look.TButton", "panel", "panel", "secondary", tokens.CARD_PADDING),
        ("Selected.Look.TButton", "selection", "accent", "accent", tokens.CARD_PADDING),
        ("Studio.TCombobox", "control", "divider", "text", tokens.SELECT_PADDING),
    ):
        primary = name == "Primary.TButton"
        bg = name + ".surface"
        hover = "hover" if primary else "divider" if fill == "control" else "control"
        element(bg, {"": plate(fill, line), "disabled": plate("panel"),
                     "pressed": plate("selection", "accent"),
                     "focus": plate(fill, "accent_text" if primary else "focus", tokens.FOCUS_BORDER),
                     "active": plate(hover, "accent" if fill == "selection" else hover)}, edge)
        style.configure(name, font=tokens.TYPE["label" if primary else "body"].tk, padding=padding,
                        foreground=c[text], background=c["panel"], width=0)
        style.map(name, foreground=[("disabled", c["muted"]), ("pressed", c["text"])])
        if not name.endswith("TCombobox"):
            style.layout(name, [(bg, {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [
                    ("Button.label", {"sticky": "nsew"})]})]})])
    element("Studio.downarrow", {"": symbol("arrow", c["secondary"])}, sticky="")
    style.layout("Studio.TCombobox", [("Studio.TCombobox.surface", {"sticky": "nsew", "children": [
        ("Combobox.padding", {"sticky": "nsew", "children": [
            ("Studio.downarrow", {"side": "right", "sticky": "ns"}),
            ("Combobox.textarea", {"sticky": "nsew"})]})]})])
    style.map("Studio.TCombobox", selectbackground=[("readonly", c["selection"])],
              selectforeground=[("readonly", c["text"])])
    for direction in ("Horizontal", "Vertical"):
        name = f"Studio.{direction}.TScrollbar"
        size = (16, tokens.SCROLL_SIZE) if direction == "Horizontal" else (tokens.SCROLL_SIZE, 16)
        thumb = name + ".thumb"
        element(thumb, {s: surface(size, tokens.SCROLL_SIZE // 2, c[k])
                        for s, k in (("", "border"), ("active", "secondary"), ("pressed", "accent"))},
                tokens.SCROLL_SIZE // 2)
        style.layout(name, [("Scrollbar.trough", {"sticky": "nsew", "children": [
            (thumb, {"expand": True, "sticky": "nsew"})]})])
        style.configure(name, troughcolor=c["panel"], borderwidth=0, bordercolor=c["panel"])

    diameter = tokens.SLIDER_SIZE
    element("Studio.slider", {s: surface((diameter, diameter), diameter // 2, c[k])
                              for s, k in (("", "accent"), ("active", "hover"), ("focus", "text"))})
    def track(color):
        picture = Image.new("RGBA", (diameter, diameter))
        y = (diameter - tokens.TRACK_HEIGHT) // 2
        ImageDraw.Draw(picture).rectangle((0, y, diameter, y + tokens.TRACK_HEIGHT - 1), fill=c[color])
        return picture
    element("Studio.trough", {"": track("border"), "focus": track("focus")})
    style.layout("Studio.Horizontal.TScale", [("Studio.trough", {"sticky": "ew", "children": [
        ("Studio.slider", {"side": "left", "sticky": ""})]})])
    style.configure("Studio.Horizontal.TScale", background=c["panel"])
