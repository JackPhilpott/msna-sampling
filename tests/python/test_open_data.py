"""Tests for the open-data helpers. No network access: the API responses are made up here."""

import hashlib
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
import yaml  # noqa: E402
from open_data import (  # noqa: E402
    EXTRACT_MARKER,
    check_sha256,
    find_resource,
    hdx_pin_mismatch,
    needs_extract,
    package_show_url,
    parse_args,
    sha256_file,
    sha256_stream,
)

CONFIG = Path(__file__).resolve().parents[2] / "config.yml"

DATASET_URL = "https://data.humdata.org/dataset/ds-id/resource"


def package(*names, success=True):
    """A minimal HDX package_show response with one resource per name."""
    return {
        "success": success,
        "result": {
            "name": "cod-ab-nga",
            "resources": [
                {"id": f"id-{i}", "name": n, "url": f"{DATASET_URL}/id-{i}/download/{n}"}
                for i, n in enumerate(names)
            ],
        },
    }


def test_package_show_url():
    assert package_show_url("cod-ab-nga") == (
        "https://data.humdata.org/api/3/action/package_show?id=cod-ab-nga"
    )


def test_find_resource_picks_by_name_not_position():
    pkg = package("nga_admin_boundaries.gdb.zip", "nga_admin_boundaries.shp.zip", "nga.xlsx")
    r = find_resource(pkg, "nga_admin_boundaries.shp.zip")
    assert r["id"] == "id-1"
    assert r["url"].endswith("/id-1/download/nga_admin_boundaries.shp.zip")


def test_find_resource_needs_exact_name():
    pkg = package("nga_admin_boundaries.shp.zip.bak", "NGA_ADMIN_BOUNDARIES.SHP.ZIP")
    with pytest.raises(ValueError, match="found 0"):
        find_resource(pkg, "nga_admin_boundaries.shp.zip")


def test_find_resource_lists_what_it_found_when_missing():
    with pytest.raises(ValueError, match="resources: a.zip, b.zip"):
        find_resource(package("b.zip", "a.zip"), "c.zip")


def test_find_resource_rejects_duplicates():
    with pytest.raises(ValueError, match="found 2"):
        find_resource(package("x.zip", "x.zip"), "x.zip")


def test_find_resource_rejects_failed_api_call():
    pkg = {"success": False, "error": {"message": "Not found"}}
    with pytest.raises(ValueError, match="HDX API call failed"):
        find_resource(pkg, "x.zip")


def test_find_resource_rejects_non_https_url():
    pkg = package("x.zip")
    pkg["result"]["resources"][0]["url"] = "http://example.org/x.zip"
    with pytest.raises(ValueError, match="https"):
        find_resource(pkg, "x.zip")


def test_sha256_file_matches_hashlib_across_chunks(tmp_path):
    data = bytes(range(256)) * 5000  # bigger than one chunk below
    f = tmp_path / "f.bin"
    f.write_bytes(data)
    assert sha256_file(f, chunk_size=1000) == hashlib.sha256(data).hexdigest()


def test_check_sha256_passes_on_match_case_and_space_insensitive(tmp_path):
    f = tmp_path / "f.zip"
    f.write_bytes(b"boundaries")
    digest = hashlib.sha256(b"boundaries").hexdigest()
    check_sha256(f, digest)
    check_sha256(f, f" {digest.upper()}\n")


def test_check_sha256_fails_loudly_on_mismatch(tmp_path):
    f = tmp_path / "f.zip"
    f.write_bytes(b"republished boundaries")
    with pytest.raises(ValueError, match="SHA-256 mismatch for f.zip"):
        check_sha256(f, hashlib.sha256(b"boundaries").hexdigest())


def test_sha256_stream_matches_hashlib(tmp_path):
    data = b"x" * 3000
    f = tmp_path / "f.bin"
    f.write_bytes(data)
    with open(f, "rb") as fh:
        assert sha256_stream(fh, chunk_size=1000) == hashlib.sha256(data).hexdigest()


# --- Flags and where the boundaries come from -------------------------------------------------


def test_default_is_the_pinned_release_not_hdx():
    assert parse_args([]).from_hdx is False


def test_from_hdx_flag():
    assert parse_args(["--from-hdx"]).from_hdx is True


def test_unknown_flag_stops():
    with pytest.raises(SystemExit):
        parse_args(["--from-hdx-latest"])


def test_config_default_download_is_the_github_release_of_the_pinned_file():
    b = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["open_data"]["boundaries"]
    assert b["url"].startswith("https://github.com/JackPhilpott/msna-sampling/releases/download/")
    assert b["url"].endswith("/" + b["hdx_resource"])  # the release asset keeps HDX's file name
    assert re.fullmatch("[0-9a-f]{64}", b["sha256"])


# --- Extraction marker ------------------------------------------------------------------------


def test_needs_extract_when_folder_is_missing_or_empty(tmp_path):
    assert needs_extract(tmp_path / "missing", "abc")
    assert needs_extract(tmp_path, "abc")


def test_needs_extract_when_shapefiles_have_no_marker(tmp_path):
    (tmp_path / "nga_admin2.shp").write_bytes(b"")
    assert needs_extract(tmp_path, "abc")


def test_no_extract_when_marker_matches_the_zip(tmp_path):
    (tmp_path / "nga_admin2.shp").write_bytes(b"")
    (tmp_path / EXTRACT_MARKER).write_text("ABC\n", encoding="utf-8")
    assert not needs_extract(tmp_path, "abc")


def test_needs_extract_when_the_zip_changed(tmp_path):
    (tmp_path / "nga_admin2.shp").write_bytes(b"")
    (tmp_path / EXTRACT_MARKER).write_text("abc\n", encoding="utf-8")
    assert needs_extract(tmp_path, "def")


def test_needs_extract_when_marker_is_left_without_shapefiles(tmp_path):
    (tmp_path / EXTRACT_MARKER).write_text("abc\n", encoding="utf-8")
    assert needs_extract(tmp_path, "abc")


# --- HDX's current file against the pin --------------------------------------------------------

RESOURCE = {
    "id": "new-id",
    "name": "nga_admin_boundaries.shp.zip",
    "last_modified": "2027-01-05T10:00:00.000000",
}


def test_hdx_pin_mismatch_is_none_when_hdx_has_the_pinned_file():
    assert hdx_pin_mismatch(RESOURCE, "AB" * 32, 6294441, "ab" * 32) is None


def test_hdx_pin_mismatch_gives_new_hash_size_date_and_repin_steps():
    msg = hdx_pin_mismatch(RESOURCE, "cd" * 32, 6294441, "ab" * 32)
    assert "not the pinned one" in msg
    assert "new SHA-256    " + "cd" * 32 in msg
    assert "pinned SHA-256 " + "ab" * 32 in msg
    assert "6,294,441 bytes" in msg
    assert "2027-01-05T10:00:00" in msg
    assert "new-id" in msg
    for step in ("sha256 in config.yml", "--from-hdx", "new GitHub release", "open_data.boundaries.url"):
        assert step in msg
