"""Report whether HDX has a different COD-AB boundaries file from the pinned one.

Run monthly by .github/workflows/hdx-check.yml. It only reports: it never changes the pin and
always exits 0, so a republish or an HDX outage never fails CI. Re-pinning is a deliberate step
(see the README and `00_download_open_data.py --from-hdx`).

Needs only the standard library and PyYAML. Streams HDX's file through SHA-256 without saving it.
"""

import json
import os
import sys
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from open_data import find_resource, hdx_pin_mismatch, package_show_url, sha256_stream  # noqa: E402

TIMEOUT_S = 120


class _Counter:
    """Wraps a response so the bytes read through it are counted."""

    def __init__(self, f):
        self.f, self.n = f, 0

    def read(self, size: int = -1) -> bytes:
        chunk = self.f.read(size)
        self.n += len(chunk)
        return chunk


def report(level: str, title: str, body: str) -> None:
    """A GitHub Actions annotation, plus the job summary when run in Actions."""
    print(f"::{level} title={title}::{body.splitlines()[0]}")
    print(body)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"## {title}\n\n```\n{body}\n```\n")


def main() -> int:
    b = yaml.safe_load(open(ROOT / "config.yml", encoding="utf-8"))["open_data"]["boundaries"]
    title = "HDX boundaries check"
    try:
        with urllib.request.urlopen(package_show_url(b["hdx_dataset"]), timeout=TIMEOUT_S) as r:
            resource = find_resource(json.load(r), b["hdx_resource"])
        with urllib.request.urlopen(resource["url"], timeout=TIMEOUT_S) as r:
            counted = _Counter(r)
            digest = sha256_stream(counted)
    except Exception as e:  # report and stop, never fail the workflow
        report("warning", title, f"Could not check HDX: {e}")
        return 0
    problem = hdx_pin_mismatch(resource, digest, counted.n, b["sha256"])
    if problem:
        report("warning", title, problem)
    else:
        report(
            "notice",
            title,
            f"HDX's current file is the pinned one (SHA-256 {digest}, {counted.n:,} bytes, "
            f"last modified {resource.get('last_modified')}).",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
