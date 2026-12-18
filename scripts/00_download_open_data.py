"""Download the two open datasets the pipeline needs into data/raw/.

- HDX COD-AB administrative boundaries for Nigeria (CC BY-IGO). HDX deletes the old file when it
  republishes, so the default download is the exact file the outputs were built from, attached to
  a GitHub release of this repo. Maintainers can check HDX's current file with --from-hdx.
- WorldPop constrained population for Nigeria, 2026, 1 km (CC BY 4.0), also from the release by
  default, as an exact copy of WorldPop's file.

Files whose SHA-256 already matches config.yml are skipped. Interrupted downloads resume where
they stopped, which matters on slow or unreliable connections. Every file is checked against its
sha256 in config.yml, and the pipeline stops on a mismatch. The boundaries are extracted again
whenever the zip changes.

Usage:  python scripts/00_download_open_data.py             # pinned files
        python scripts/00_download_open_data.py --from-hdx  # maintainers: HDX's current file
"""

import json
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from open_data import (  # noqa: E402
    EXTRACT_MARKER,
    check_sha256,
    find_resource,
    hdx_pin_mismatch,
    needs_extract,
    package_show_url,
    parse_args,
    same_sha256,
    sha256_file,
)

TIMEOUT_S = 60
ATTEMPTS = 8


def remote_size(url: str) -> int:
    with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=TIMEOUT_S) as r:
        return int(r.headers.get("Content-Length", 0))


def hdx_resource(dataset: str, name: str) -> dict:
    with urllib.request.urlopen(package_show_url(dataset), timeout=TIMEOUT_S) as r:
        package = json.load(r)
    resource = find_resource(package, name)
    print(f"  HDX {dataset}: {name} is resource {resource['id']}", flush=True)
    return resource


def download(url: str, dest: Path, sha256: str | None = None) -> None:
    if sha256 and dest.exists() and same_sha256(sha256_file(dest), sha256):
        print(f"  already downloaded: {dest.name} (SHA-256 matches)", flush=True)
        return
    expected = remote_size(url)
    if dest.exists() and dest.stat().st_size == expected:
        print(f"  already downloaded: {dest.name}", flush=True)
        if sha256:
            check_sha256(dest, sha256)
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    print(f"  downloading {dest.name} ({expected / 1e6:.1f} MB)", flush=True)
    for attempt in range(1, ATTEMPTS + 1):
        have = part.stat().st_size if part.exists() else 0
        if have == expected:  # complete, but stopped before the rename last time
            break
        req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                mode = "ab" if have and r.status == 206 else "wb"
                with open(part, mode) as f:
                    while chunk := r.read(1 << 16):
                        f.write(chunk)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            print(
                f"  attempt {attempt} stopped at {part.stat().st_size / 1e6:.1f} MB ({e}); resuming",
                flush=True,
            )
            time.sleep(min(30, 2**attempt))
            continue
        if part.stat().st_size == expected:
            break
    if not part.exists() or part.stat().st_size != expected:
        raise RuntimeError(f"could not download {dest.name} after {ATTEMPTS} attempts")
    # Move the complete file into place before the hash check, so a mismatch fails the same way
    # on every later run and the file stays there to inspect.
    part.replace(dest)
    print(f"  done: {dest.name}", flush=True)
    if sha256:
        check_sha256(dest, sha256)


def from_hdx(b: dict, zip_path: Path) -> None:
    """Download HDX's current file next to the pinned zip; use it only if its SHA-256 is pinned."""
    resource = hdx_resource(b["hdx_dataset"], b["hdx_resource"])
    hdx_zip = zip_path.parent / "hdx" / zip_path.name
    for old in (hdx_zip, hdx_zip.with_suffix(hdx_zip.suffix + ".part")):
        old.unlink(missing_ok=True)  # always fetch HDX's file afresh
    download(resource["url"], hdx_zip)
    problem = hdx_pin_mismatch(resource, sha256_file(hdx_zip), hdx_zip.stat().st_size, b["sha256"])
    if problem:
        sys.exit(f"{problem}\nThe HDX file is kept at {hdx_zip.relative_to(ROOT)} to inspect.")
    print("  HDX's current file matches the pinned SHA-256", flush=True)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(hdx_zip, zip_path)


def extract(zip_path: Path, out_dir: Path) -> None:
    """Extract the zip unless out_dir already holds this zip's files (see EXTRACT_MARKER)."""
    digest = sha256_file(zip_path)
    if not needs_extract(out_dir, digest):
        return
    if out_dir.exists():  # remove files from an older zip, which may have other layers
        if not out_dir.resolve().is_relative_to((ROOT / "data" / "raw").resolve()):
            raise RuntimeError(f"not removing {out_dir}: the extract folder must be in data/raw/")
        shutil.rmtree(out_dir)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(out_dir)
    (out_dir / EXTRACT_MARKER).write_text(digest + "\n", encoding="utf-8")
    print(f"  extracted {zip_path.name}", flush=True)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = yaml.safe_load(open(ROOT / "config.yml", encoding="utf-8"))["open_data"]

    b = cfg["boundaries"]
    zip_path = ROOT / b["zip"]
    if args.from_hdx:
        from_hdx(b, zip_path)
    else:
        download(b["url"], zip_path, b["sha256"])
    out_dir = ROOT / b["dir"]
    extract(zip_path, out_dir)
    print(f"  boundaries: {', '.join(sorted(p.name for p in out_dir.glob('**/*.shp')))}", flush=True)

    p = cfg["population"]
    download(p["url"], ROOT / p["file"], p.get("sha256"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
