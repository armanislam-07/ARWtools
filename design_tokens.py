"""RX100 Studio's visual and interaction tokens. See DESIGN.md before changing them."""
from dataclasses import dataclass


# Primitives. Each ramp is ordered from the viewer surface to the lightest ink.
RAMPS = {
    "graphite": ("#0d0e10", "#121315", "#191a1e", "#26272d", "#323339", "#656771",
                 "#9b9da9", "#c4c5cf", "#f3f3f6"),
    "midnight": ("#0b101b", "#101524", "#171e30", "#202a40", "#303d59", "#7484a6",
                 "#9eafce", "#bdcbe7", "#edf3ff"),
    "umber": ("#151210", "#1b1714", "#241e1a", "#302721", "#42362d", "#927e6c",
              "#bba794", "#d5c4b3", "#fbf1e8"),
}
ACCENTS = {
    "lavender": ("#343047", "#bbaaff", "#d4c8ff", "#19142e"),
    "mint": ("#203e42", "#a9f3d2", "#cafbe5", "#102820"),
    "amber": ("#493523", "#f5c58e", "#ffdbb4", "#322014"),
}
SPACE = (0, 4, 8, 12, 16, 20, 24, 32, 40)
RADII = {"square": 0, "small": 4, "medium": 8}
SHADOWS = {"flat": (), "native": "window-manager"}
MOTION_MS = {"immediate": 0, "preview_debounce": 180, "preview_poll": 35, "export_poll": 75}
EASING = {"immediate": "step-end"}
LAYERS = {"backdrop": 0, "image": 1, "feedback": 2, "popover": 3, "modal": 4}

UI_FONT, MONO_FONT = "TkDefaultFont", "TkFixedFont"


@dataclass(frozen=True)
class TypeStyle:
    family: str
    size: int
    weight: str
    leading: int
    tracking: int = 0

    @property
    def tk(self):
        return self.family, self.size, self.weight


TYPE = {
    "display": TypeStyle(UI_FONT, 22, "bold", 28),
    "page": TypeStyle(UI_FONT, 15, "bold", 20),
    "eyebrow": TypeStyle(UI_FONT, 9, "bold", 13),
    "section": TypeStyle(UI_FONT, 11, "bold", 16),
    "subsection": TypeStyle(UI_FONT, 11, "bold", 16),
    "body_large": TypeStyle(UI_FONT, 13, "normal", 18),
    "body": TypeStyle(UI_FONT, 10, "normal", 16),
    "body_small": TypeStyle(UI_FONT, 10, "normal", 14),
    "label": TypeStyle(UI_FONT, 10, "bold", 16),
    "caption": TypeStyle(UI_FONT, 10, "normal", 14),
    "metadata": TypeStyle(MONO_FONT, 10, "normal", 14),
    "mono": TypeStyle(MONO_FONT, 11, "normal", 16),
}


# Semantic colors. Themes share the same roles, component geometry and states.
def palette(ramp, accent):
    viewer, base, panel, control, divider, border, muted, secondary, text = RAMPS[ramp]
    selection, primary, hover, on_accent = ACCENTS[accent]
    return dict(viewer=viewer, base=base, panel=panel, control=control, divider=divider,
                border=border, muted=muted, secondary=secondary, text=text,
                selection=selection, accent=primary, hover=hover, accent_text=on_accent,
                focus=primary, pressed=selection, disabled=muted, success="#a5e6b6",
                channel_R="#fa9093", channel_G="#81d5a9", channel_B="#91acff",
                warning="#f7cf89", danger="#ffaeb3")


THEMES = {
    "Studio": palette("graphite", "lavender"),
    "Neon Circuit": palette("midnight", "mint"),
    "Darkroom": palette("umber", "amber"),
}
DEFAULT_THEME = "Studio"


# Component geometry. Character widths are used by Tk's native text controls.
WINDOW_DEFAULT = (1260, 800)
WINDOW_MINIMUM = (840, 600)
COMPACT_WIDTH = 1050
COMPACT_HEIGHT = 700
RAIL_WIDTH = (168, 216)
INSPECTOR_WIDTH = (192, 248)
BORDER = 1
FOCUS_BORDER = 2
ICON_SIZE = 16
BRAND_SIZE = 24
CONTROL_RADIUS = 6
SCROLL_SIZE = 6
PROJECT_THUMB = (32, 32)
PROJECT_ROW = 48
PANEL_INSET = SPACE[4]
TRACK_HEIGHT = 2
TOOLBAR_PADDING = (SPACE[4], SPACE[2])
STATUS_PADDING = (SPACE[4], SPACE[1])
CONTROL_PADDING = (SPACE[3], SPACE[2])
SELECT_PADDING = (SPACE[2], 6)
ROW_PADDING = (SPACE[2], SPACE[1])
SECTION_PADDING = (PANEL_INSET, SPACE[3])
CARD_PADDING = SPACE[1]
VIEWER_INSET = SPACE[4]
LOOK_THUMB = (110, 64)
LOOK_HEIGHT = 90
LOOK_GAP = SPACE[2]
TOOL_PADDING = (SPACE[2], SPACE[1])
SLIDER_SIZE = 14
SCOPE_HEIGHT = 112
SHORT_HISTOGRAM = 68
NAVIGATOR_HEIGHT = 88
PAIR_CAPTION = SPACE[6]
PAN_STEP = SPACE[8]
# Additive RGB histogram fills, indexed by a three-bit channel mask.
HISTOGRAM_COLORS = ("#000000", "#e57279", "#62c793", "#e9c178",
                    "#6689eb", "#c08be1", "#69c3d9", "#c3c8d3")
THEME_CHARS = 12
ZOOM_CHARS = 5
DIALOG_CHARS = 30
DIALOG_PADDING = SPACE[5]
DIALOG_TEXT_WIDTH = 300

LUT_EDITOR_SIZE = (1060, 640)
LUT_RAIL_WIDTH = 252
LUT_REFRESH_MS = 25
