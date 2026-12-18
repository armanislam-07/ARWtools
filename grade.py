import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

LUT_SIZE = 33
STYLES = (
    ("01_warm_golden", "Warm golden", "warm"),
    ("02_cool_editorial", "Cool editorial", "cool"),
    ("03_teal_amber", "Teal & amber", "cinematic"),
    ("04_faded_film", "Faded film", "faded"),
    ("05_black_white", "Black & white", "bw"),
)


def grade(rgb, style):
    luma = rgb @ np.array([0.2126, 0.7152, 0.0722])
    shadows = (1 - luma) ** 2
    highlights = luma ** 2
    gray = luma[..., None]
    if style == "warm":
        adjusted = (rgb - 0.5) * 1.08 + 0.5
        adjusted = gray + (adjusted - gray) * 1.06
        adjusted += np.stack((0.045 * highlights + 0.012, -0.005 * highlights,
                              -0.045 * highlights - 0.012), axis=-1)
    elif style == "cool":
        adjusted = (rgb - 0.5) * 1.07 + 0.5
        adjusted = gray + (adjusted - gray) * 0.86
        adjusted += np.stack((-0.022 * shadows, -0.003 * shadows, 0.04 * shadows), axis=-1)
    elif style == "cinematic":
        adjusted = (rgb - 0.5) * 1.13 + 0.5
        adjusted = gray + (adjusted - gray) * 0.85
        adjusted += np.stack((-0.035 * shadows + 0.04 * highlights,
                              0.012 * shadows + 0.006 * highlights,
                              0.045 * shadows - 0.035 * highlights), axis=-1)
    elif style == "faded":
        adjusted = 0.045 + 0.92 * rgb
        adjusted = gray + (adjusted - gray) * 0.78
        adjusted += np.stack((0.025 * highlights + 0.012, 0.006 * highlights,
                              0.022 * shadows - 0.025 * highlights), axis=-1)
    elif style == "bw":
        mono = (rgb @ np.array([0.28, 0.58, 0.14]) - 0.5) * 1.22 + 0.5
        adjusted = np.stack((mono, mono, mono), axis=-1)
    else:
        raise ValueError(f"Unknown look: {style}")
    return np.clip(adjusted, 0, 1)


def color_grid():
    size = LUT_SIZE
    axis = np.linspace(0, 1, size)
    blue, green, red = np.meshgrid(axis, axis, axis, indexing="ij")
    return np.column_stack((red.ravel(), green.ravel(), blue.ravel()))


def build_luts():
    grid = color_grid()
    return [
        (name, label, grade(grid, style))
        for name, label, style in STYLES
    ]


def export_looks(image, directory, profile, write_output):
    size = LUT_SIZE
    width, height = 420, 340
    sheet = Image.new("RGB", (3 * width, 2 * height), (22, 22, 22))
    draw = ImageDraw.Draw(sheet)

    def add_preview(index, picture, label):
        preview = ImageOps.contain(picture, (width, height - 36))
        x = (index % 3) * width
        y = (index // 3) * height
        sheet.paste(preview, (x + (width - preview.width) // 2, y))
        draw.text((x + 16, y + height - 28), label, fill="white", font_size=18)

    add_preview(0, image, "Neutral RAW base")
    for index, (name, label, table) in enumerate(build_luts(), start=1):
        lut = ImageFilter.Color3DLUT(size, table.ravel().tolist())
        graded = image.filter(lut)
        write_output(directory / f"{name}.png", lambda path: graded.save(path, icc_profile=profile))
        add_preview(index, graded, label)
    write_output(directory / "comparison.png", lambda path: sheet.save(path, icc_profile=profile))


def custom_lut(grid, style, strength=100, contrast=0, saturation=0, warmth=0, tint=0, fade=0):
    rgb = grade(grid, style) if style else grid
    rgb = (rgb - .5) * (1 + contrast / 100) + .5
    gray = rgb @ np.array([.2126, .7152, .0722])
    rgb += (rgb - gray[:, None]) * (saturation / 100)
    rgb += np.array([warmth + tint / 2, -tint, -warmth + tint / 2]) / 600
    rgb += (1 - rgb) * (fade / 400)
    return grid + (np.clip(rgb, 0, 1) - grid) * (strength / 100)


def save_cube(path, label, table):
    title = " ".join(label.replace('"', "'").splitlines())
    with path.open("w", encoding="utf-8") as stream:
        stream.write(f'TITLE "{title}"\nLUT_3D_SIZE {LUT_SIZE}\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n')
        np.savetxt(stream, table, fmt="%.7f")


def export_luts(directory, write_output):
    for name, label, table in build_luts():
        write_output(directory / f"{name}.cube", lambda path: save_cube(path, label, table))
