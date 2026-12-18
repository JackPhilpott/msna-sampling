"""Pure helpers for downloading the open data: no network access here.

- the command-line flags of step 0
- picking a file (resource) by name from an HDX `package_show` API response
- checking a downloaded file against its recorded SHA-256
- telling whether the extracted boundaries are those of the current zip
- the message when HDX's current file is not the pinned one
"""

import argparse
import hashlib
from pathlib import Path

HDX_API = "https://data.humdata.org/api/3/action/package_show"
EXTRACT_MARKER = ".zip_sha256"  # written into the extract folder, holds the zip's SHA-256


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Flags of scripts/00_download_open_data.py."""
    parser = argparse.ArgumentParser(description="Download the open data into data/raw/.")
    parser.add_argument(
        "--from-hdx",
        action="store_true",
        help="maintainers: take the boundaries from HDX's current file instead of the pinned copy "
        "on this repo's GitHub release; stops unless its SHA-256 is the one in config.yml",
    )
    return parser.parse_args(argv)


def package_show_url(dataset: str) -> str:
    """The HDX API URL that describes a dataset and all its files."""
    return f"{HDX_API}?id={dataset}"


def find_resource(package: dict, name: str) -> dict:
    """Return the one resource called `name` in an HDX `package_show` response.

    HDX gives files new resource IDs when a dataset is republished, so the
    pipeline finds the file by its name instead of a fixed ID.
    """
    if not package.get("success"):
        raise ValueError(f"HDX API call failed: {package.get('error')}")
    resources = package["result"].get("resources", [])
    matches = [r for r in resources if r.get("name") == name]
    if len(matches) != 1:
        found = ", ".join(sorted(r.get("name", "?") for r in resources)) or "none"
        raise ValueError(
            f"expected exactly one resource named {name!r} in HDX dataset "
            f"{package['result'].get('name')!r}, found {len(matches)}; resources: {found}"
        )
    resource = matches[0]
    if not str(resource.get("url", "")).startswith("https://"):
        raise ValueError(f"resource {name!r} has no https download URL: {resource.get('url')!r}")
    return resource


def sha256_stream(f, chunk_size: int = 1 << 20) -> str:
    """The SHA-256 of everything read from a binary file object, as lowercase hex."""
    h = hashlib.sha256()
    while chunk := f.read(chunk_size):
        h.update(chunk)
    return h.hexdigest()


def sha256_file(path: Path, chunk_size: int = 1 << 20) -> str:
    """The SHA-256 of a file, as lowercase hex."""
    with open(path, "rb") as f:
        return sha256_stream(f, chunk_size)


def same_sha256(a: str, b: str) -> bool:
    return a.strip().lower() == b.strip().lower()


def check_sha256(path: Path, expected: str) -> None:
    """Stop with an error if the file's SHA-256 is not the recorded one.

    A mismatch usually means the source was republished. The pipeline stops
    instead of quietly building different outputs from a different file.
    """
    actual = sha256_file(path)
    if not same_sha256(actual, expected):
        raise ValueError(
            f"SHA-256 mismatch for {Path(path).name}:\n"
            f"  expected {expected}\n"
            f"  got      {actual}\n"
            "The source file has changed (probably republished). Check the new file, rerun the "
            "pipeline, compare the outputs and only then update sha256 in config.yml."
        )


def needs_extract(out_dir: Path, zip_sha256: str) -> bool:
    """True unless `out_dir` holds shapefiles extracted from the zip with this SHA-256.

    The marker file is written after each extraction, so a changed zip is always re-extracted.
    """
    marker = Path(out_dir) / EXTRACT_MARKER
    if not marker.exists() or not any(Path(out_dir).glob("**/*.shp")):
        return True
    return not same_sha256(marker.read_text(encoding="utf-8"), zip_sha256)


def hdx_pin_mismatch(resource: dict, actual_sha256: str, size: int, pinned_sha256: str) -> str | None:
    """None if HDX's current file is the pinned one, otherwise what changed and how to re-pin."""
    if same_sha256(actual_sha256, pinned_sha256):
        return None
    return (
        "HDX's current boundaries file is not the pinned one.\n"
        f"  HDX resource   {resource.get('id')} ({resource.get('name')})\n"
        f"  last modified  {resource.get('last_modified')}\n"
        f"  size           {size:,} bytes\n"
        f"  new SHA-256    {actual_sha256}\n"
        f"  pinned SHA-256 {pinned_sha256}\n"
        "Nothing was changed. To re-pin to the new file:\n"
        "  1. set open_data.boundaries.sha256 in config.yml to the new SHA-256\n"
        "  2. run `python scripts/00_download_open_data.py --from-hdx`, then `python run_all.py 1`,\n"
        "     and review how the outputs change\n"
        "  3. upload the zip as the asset of a new GitHub release, tagged cod-ab-nga-<HDX date>\n"
        "  4. change the tag in open_data.boundaries.url in config.yml to the new one, and update\n"
        "     the README"
    )
