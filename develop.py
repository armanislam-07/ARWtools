"""Develop Sony ARW files with LibRaw."""
import argparse
from functools import partial
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile


def write_output(destination, save, *, overwrite):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, suffix=destination.suffix, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        save(temporary)
        if overwrite:
            temporary.replace(destination)
        else:
            destination.hardlink_to(temporary)
    finally:
        temporary.unlink(missing_ok=True)


def collect_sources(inputs, recursive):
    sources = set()
    for path in inputs:
        if path.is_dir():
            entries = path.rglob("*") if recursive else path.iterdir()
            matches = {entry.resolve() for entry in entries
                       if entry.suffix.lower() == ".arw" and entry.is_file()}
            if not matches:
                raise ValueError(f"No ARW files found in {path}")
            sources.update(matches)
        elif path.is_file() and path.suffix.lower() == ".arw":
            sources.add(path.resolve())
        else:
            raise ValueError(f"Expected an ARW file or directory: {path}")
    return sorted(sources)


def decode_raw(source, *, white_balance, ev, half_size, output_bps=8):
    import rawpy

    with rawpy.imread(str(source)) as raw:
        return raw.postprocess(
            use_camera_wb=white_balance == "camera",
            use_auto_wb=white_balance == "auto",
            no_auto_bright=True,
            exp_shift=2 ** ev,
            gamma=(2.4, 12.92),
            output_color=rawpy.ColorSpace.sRGB,
            output_bps=output_bps,
            half_size=half_size,
        )


def develop(source, directory, args, profile, write):
    from PIL import Image

    rgb = decode_raw(source, white_balance=args.white_balance, ev=args.ev,
                     half_size=args.half_size, output_bps=16 if args.format == "tiff" else 8)
    destination = directory / f"00_neutral.{args.format}"
    if args.format == "tiff":
        import tifffile

        write(destination, lambda path: tifffile.imwrite(
            path, rgb, photometric="rgb", iccprofile=profile, metadata=None
        ))
        if args.looks:
            rgb = ((rgb.astype("uint32") + 128) // 257).astype("uint8")
    else:
        image = Image.fromarray(rgb)
        options = {"quality": 95, "subsampling": 0} if args.format == "jpg" else {}
        write(destination, lambda path: image.save(path, icc_profile=profile, **options))

    if args.looks:
        from grade import export_looks, export_luts

        export_looks(Image.fromarray(rgb), directory, profile, write)
        export_luts(directory / "luts", write)
    print(f"{source} -> {destination}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs="+", help="ARW files or directories")
    parser.add_argument("-o", "--output", type=Path, default=Path("outputs"))
    parser.add_argument("--format", choices=("tiff", "jpg", "png"), default="tiff",
                        help="Neutral export format (default: 16-bit TIFF)")
    parser.add_argument("--ev", type=float, default=0, help="Exposure adjustment in stops (-2 to 3)")
    parser.add_argument("--white-balance", choices=("camera", "auto", "daylight"), default="camera")
    parser.add_argument("--recursive", action="store_true", help="Search input directories recursively")
    parser.add_argument("--half-size", action="store_true", help="Develop at half resolution")
    parser.add_argument("--looks", action="store_true", help="Export five looks, a contact sheet, and LUTs")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing exports")
    args = parser.parse_args()
    if not -2 <= args.ev <= 3:
        parser.error("--ev must be between -2 and 3")

    try:
        sources = collect_sources(args.inputs, args.recursive)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    names = [source.stem.casefold() for source in sources]
    if any(name in {".", ".."} for name in names):
        parser.error("ARW basenames must be usable as output folder names.")
    if len(set(names)) != len(names):
        parser.error("ARW basenames must be unique within a batch. Use separate output folders.")

    try:
        import rawpy
        from PIL import ImageCms
    except ImportError as error:
        parser.exit(1, f"{error}. Install dependencies with python -m pip install -r requirements.txt\n")

    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    write = partial(write_output, overwrite=args.overwrite)
    failed = 0
    for source in sources:
        directory = args.output / source.stem
        try:
            if not args.overwrite and directory.exists() and any(directory.iterdir()):
                raise FileExistsError(f"{directory} contains exports. Use --overwrite or another output folder.")
            develop(source, directory, args, profile, write)
        except (rawpy.LibRawError, OSError, ValueError, ImportError) as error:
            print(f"{source}: {error}", file=sys.stderr)
            failed += 1

    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
