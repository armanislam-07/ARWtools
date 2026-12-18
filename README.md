# Sony RX100 RAW toolchain

Develop Sony RX100 `.ARW` files individually or in batches from the terminal. The pipeline uses [rawpy and LibRaw](https://pypi.org/project/rawpy/) for decoding, demosaicing, camera color conversion, and RAW orientation.

## RX100 Studio

![RX100 Studio on macOS showing the project bin, Teal & Amber preview, look strip, and adjustments](docs/screenshots/rx100-studio-workspace.png)

### Download the desktop app

The desktop release bundles Python and the RAW processing libraries. Download the ZIP for your platform and extract it. [GitHub Releases](https://github.com/armanislam-07/ARWtools/releases)

| Platform | Download | Open after extracting |
| --- | --- | --- |
| macOS (Apple silicon) | `RX100-Studio-macOS-arm64.zip` | **RX100 Studio.app** |
| Windows (64-bit Intel or AMD) | `RX100-Studio-Windows-x64.zip` | **RX100 Studio.exe** inside the **RX100 Studio** folder. Keep the extracted folder together. |

The macOS build is ad hoc signed and has no Apple notarization. The Windows executable has no publisher signature. The operating system may show a security prompt.

### Build and release automation

GitHub Actions runs CI for pull requests and pushes to `main`. It develops the sample RAW on Linux and builds and smoke-tests the standalone macOS and Windows apps. The ZIPs are available as artifacts on each successful workflow run for 14 days.

Pushing a version tag such as `v0.2.0` runs the same checks and publishes both ZIPs to GitHub Releases after they pass. You can also run **Desktop release** manually against an existing version tag to publish it. A manual run against a branch produces workflow artifacts only.

### Run from source

On macOS, follow [Setup](#setup), then open **RX100 Studio.app** from the project folder. You can also launch the desktop workspace from Terminal.

```sh
.venv/bin/python desktop.py
```

The desktop workspace requires a Python build with Tk support. It opens with the bundled example so you can try the controls immediately. Use **Import files** to select ARWs, or **Add folder** to find them in a folder and its subfolders. Select a photo in **Project**, adjust white balance and exposure, and pick a look below the preview. **Show neutral** compares the look against the same RAW adjustments. Drag the image to pan when zoomed in.

Use the **Theme** picker in the top toolbar to change the workspace colors. [See the theme guide](docs/themes.md).

Use **⌘O** on macOS or **Ctrl+O** elsewhere to import, and **⌘E** or **Ctrl+E** to open Export. Tab to the selected look and use the arrow keys to browse presets. Focus the preview and use the arrow keys to pan when zoomed in.

Choose **Create New LUT** beside Looks to refine the selected look or start from Neutral. Compare both versions in **Pair**, drag the divider in **Split**, or view either image alone. Strength blends the entire grade with Neutral. Reset clears the slider changes for the chosen starting look.

**Save & apply** writes a 33³ sRGB `.cube` and adds it to Looks for this session. Select its thumbnail to use it on other photos or reopen Create New LUT to refine it. RAW exposure and white balance affect the preview and photo export only. The file remains on disk after closing Studio.

Export the selected photo or all imported photos using the current adjustments. Neutral exports support 16-bit TIFF, JPEG, and PNG. An individual color look exports as JPEG or PNG. **All looks + LUTs** also writes the five built-in graded PNGs, a comparison sheet, and reusable LUTs. Choose an empty destination or a new folder for repeat exports.

![RX100 Studio export dialog showing photo scope, treatment, format, and resolution options](docs/screenshots/rx100-studio-export.png)

For UI contributions, follow the [desktop design constitution](DESIGN.md). [Compare the old and redesigned workspaces](docs/screenshots/ui-before-after.png).

### Windows setup

1. Install 64-bit Python 3.12 with Tkinter from [Python for Windows](https://www.python.org/downloads/windows/).
2. Open PowerShell in the project folder containing `desktop.py` and `requirements.txt`.
3. Create a Windows virtual environment, install the dependencies, and launch Studio.

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe desktop.py
   ```

Run the last command again whenever you want to reopen Studio. The commands run the virtual environment's Python directly, so you can use them without activating it. If Studio reports a Tkinter error, run `.\.venv\Scripts\python.exe -m tkinter` to check that your Python installation can open a Tk window.

## Example from the RX100 VII

The comparison sheet shows six treatments of `ex/_DSC7700.ARW`.

![Comparison sheet showing a neutral render and five color grades of the same RX100 VII photo](ex/comparison.png)

| Neutral | Warm Golden | Cool Editorial |
| --- | --- | --- |
| ![Neutral render](ex/previews/00_neutral.jpg) | ![Warm Golden render](ex/previews/01_warm_golden.jpg) | ![Cool Editorial render](ex/previews/02_cool_editorial.jpg) |
| **Teal & Amber** | **Faded Film** | **Black & White** |
| ![Teal & Amber render](ex/previews/03_teal_amber.jpg) | ![Faded Film render](ex/previews/04_faded_film.jpg) | ![Black & White render](ex/previews/05_black_white.jpg) |

Generate the individual looks and a new comparison sheet from the same RAW with:

```sh
.venv/bin/python develop.py ex/_DSC7700.ARW --looks -o outputs/examples
```

## Setup

On macOS or Linux, run from the project directory using Python 3.11 or newer. On Windows, follow [Windows setup](#windows-setup).

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Develop photos

```sh
# Full-resolution 16-bit sRGB TIFF
.venv/bin/python develop.py /path/to/DSC00001.ARW

# Batch JPEG export, including subfolders
.venv/bin/python develop.py /path/to/photos --recursive --format jpg -o exports

# Neutral PNG, five graded PNGs, comparison sheet, and reusable .cube LUTs
.venv/bin/python develop.py /path/to/DSC00001.ARW --format png --looks --ev 0.5
```

Each photo gets a folder named after its file stem under `outputs/` or the directory supplied with `-o`. Use separate output roots for batches containing different photos with the same filename. A nonempty photo folder is skipped with an error unless you pass `--overwrite`. If an export is interrupted, rerun with `--overwrite` to rebuild that photo's exports. The command continues processing the batch after an individual conversion error and returns a nonzero status if any file fails.

The default uses as-shot white balance, zero exposure adjustment, and full resolution. Use `--white-balance auto` or `--white-balance daylight` to change white balance, `--ev` for exposure (−2 to +3 stops), or `--half-size` for faster proofs. All image exports embed an sRGB profile. The TIFF has 16 bits per channel, while JPEG and PNG exports have 8. The tool leaves the original ARWs intact. Exports omit camera EXIF, GPS, and manufacturer lens corrections.

The five looks are Warm Golden, Cool Editorial, Teal & Amber, Faded Film, and Black & White. Apply their 33³ LUTs to developed, display-encoded sRGB images.

```sh
.venv/bin/python develop.py --help
```
