# Sony RX100 RAW toolchain

Develop Sony RX100 `.ARW` photos in **RX100 Studio** or [process a batch from the terminal](#develop-photos). Both use [rawpy and LibRaw](https://pypi.org/project/rawpy/) for RAW decoding, demosaicing, camera color conversion, and orientation. Your original files stay intact.

## RX100 Studio

![RX100 Studio with the Teal & Amber look, project thumbnails, RGB histogram, adjustments, and camera settings](docs/screenshots/rx100-studio-workspace.png)

The screenshots show the current source build on macOS. [Run from source](#run-from-source) to try this workspace. Packaged releases may have an earlier interface.

### Download the desktop app

The desktop release bundles Python and the RAW processing libraries. Download the ZIP for your platform and extract it. [GitHub Releases](https://github.com/armanislam-07/ARWtools/releases)

| Platform | Download | Open after extracting |
| --- | --- | --- |
| macOS (Apple silicon) | `RX100-Studio-macOS-arm64.zip` | **RX100 Studio.app** |
| Windows (64-bit Intel or AMD) | `RX100-Studio-Windows-x64.zip` | **RX100 Studio.exe** inside the **RX100 Studio** folder. Keep the extracted folder together. |

The macOS build is ad hoc signed and has no Apple notarization. The Windows executable has no publisher signature. The operating system may show a security prompt.

### Run from source

On macOS, follow [Setup](#setup), then open **RX100 Studio.app** from the project folder. You can also launch the desktop workspace from Terminal.

```sh
.venv/bin/python desktop.py
```

Use a Python build with Tk support. The bundled RX100 VII photo opens automatically so you can try the editor before importing your own files.

### Develop and compare

1. Choose **Import files** for individual ARWs or **Add folder** to include subfolders. Select a thumbnail in **Project**.
2. Set **White balance** and **Exposure**, then choose a preset in **Looks**. Hover over the photo to read the preview pixel’s RGB values below the histogram. **Capture** shows camera settings when available.
3. Choose **Show neutral** to check the effect of the look with the same RAW adjustments. Choose **Pair** to compare both versions side by side. Zoom and pan stay synchronized.
4. Double-click a detail to view it at 100%. Drag the image or use **Navigator** to move around. Double-click again to fit the photo.

![Pair view comparing the neutral preview and Teal & Amber at the same zoom](docs/screenshots/rx100-studio-pair.png)

Choose [**Focus**](docs/screenshots/rx100-studio-focus.png) to hide the panels and Looks strip. **Esc** restores the workspace. The [**Theme** picker](docs/themes.md) switches between Studio, Neon Circuit, and Darkroom and remembers your choice.

| Action | Shortcut |
| --- | --- |
| Import files | ⌘O on macOS, Ctrl+O elsewhere |
| Open Export | ⌘E on macOS, Ctrl+E elsewhere |
| Toggle neutral and edited views | Space with the preview focused |
| Toggle Focus mode | F with the preview focused |
| Pan a zoomed preview | Arrow keys with the preview focused |
| Browse looks | Tab to the selected look, then use ← or → |

### Create a LUT

Choose **Create LUT** beside Looks to refine the selected look or start from Neutral. Use **Pair** to compare both versions, or choose **Split** and drag the divider. **Strength** blends the grade with Neutral. **Reset** clears the slider changes for the starting look.

![LUT editor showing neutral and edited previews alongside six grading sliders](docs/screenshots/rx100-studio-lut.png)

**Save & apply** writes a 33³ sRGB `.cube` file and adds its thumbnail to Looks for this session. Select the thumbnail to apply it to another photo or reopen **Create LUT** to refine it. RAW exposure and white balance stay out of the LUT.

### Export photos

Choose **Export** and select the current photo or all imported photos. The dialog shows the white balance, exposure, and treatment that will be applied, even if you are previewing Neutral.

| Treatment | Output per photo |
| --- | --- |
| Neutral | 16-bit TIFF, JPEG, or PNG |
| Current color look | JPEG or PNG |
| All looks + LUTs | Neutral in the chosen format, five graded PNGs, a comparison sheet, and five reusable LUTs |

Choose a destination folder. Studio creates a subfolder for each photo and skips any that already contain files.

![Export dialog showing the selected Teal & Amber look, PNG format, and half-resolution option](docs/screenshots/rx100-studio-export.png)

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

### Build and release automation

GitHub Actions runs CI for pull requests and pushes to `main`. It develops the sample RAW on Linux and builds and smoke-tests the standalone macOS and Windows apps. The ZIPs are available as artifacts on each successful workflow run for 14 days.

Pushing a version tag such as `v0.2.0` runs the same checks and publishes both ZIPs to GitHub Releases after they pass. You can also run **Desktop release** manually against an existing version tag to publish it. A manual run against a branch produces workflow artifacts only.

For UI contributions, follow the [desktop design guide](DESIGN.md).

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
