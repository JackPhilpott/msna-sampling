"""Offline tests of step 0 and the monthly HDX check: file:// URLs stand in for GitHub and HDX."""

import hashlib
import importlib.util
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


step0 = load("download_open_data", "00_download_open_data.py")
check = load("check_hdx_update", "check_hdx_update.py")


def make_zip(path: Path, layers: dict[str, bytes]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for name, data in layers.items():
            z.writestr(name, data)
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A scratch repo root with a 'published' zip outside data/raw."""
    monkeypatch.setattr(step0, "ROOT", tmp_path)
    return tmp_path


def test_release_download_checks_hash_extracts_and_skips_next_time(repo, capsys):
    published = repo / "release" / "b.shp.zip"
    digest = make_zip(published, {"nga_admin2.shp": b"v1", "nga_admin2_em.shp": b"old layer"})
    dest = repo / "data" / "raw" / "b.shp.zip"
    out = repo / "data" / "raw" / "boundaries"

    step0.download(published.as_uri(), dest, digest)
    assert dest.read_bytes() == published.read_bytes()
    step0.extract(dest, out)
    assert (out / step0.EXTRACT_MARKER).read_text().strip() == digest
    assert sorted(p.name for p in out.glob("*.shp")) == ["nga_admin2.shp", "nga_admin2_em.shp"]

    capsys.readouterr()
    step0.download("file:///nowhere/offline.zip", dest, digest)  # hash matches: no network at all
    step0.extract(dest, out)
    assert "SHA-256 matches" in capsys.readouterr().out

    # a new zip is extracted again, and layers it no longer has are removed
    new_digest = make_zip(dest, {"nga_admin2.shp": b"v2"})
    step0.extract(dest, out)
    assert (out / "nga_admin2.shp").read_bytes() == b"v2"
    assert not (out / "nga_admin2_em.shp").exists()
    assert (out / step0.EXTRACT_MARKER).read_text().strip() == new_digest


def test_release_download_stops_on_wrong_hash(repo):
    published = repo / "release" / "b.shp.zip"
    make_zip(published, {"nga_admin2.shp": b"v1"})
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        step0.download(published.as_uri(), repo / "data" / "raw" / "b.shp.zip", "0" * 64)


def test_extract_refuses_to_remove_a_folder_outside_data_raw(repo):
    zip_path = repo / "data" / "raw" / "b.shp.zip"
    make_zip(zip_path, {"nga_admin2.shp": b"v1"})
    elsewhere = repo / "boundaries"
    elsewhere.mkdir()
    with pytest.raises(RuntimeError, match="must be in data/raw"):
        step0.extract(zip_path, elsewhere)


def hdx_setup(repo, monkeypatch, layers):
    on_hdx = repo / "hdx_server" / "nga.shp.zip"
    digest = make_zip(on_hdx, layers)
    resource = {"id": "rid", "name": "nga.shp.zip", "url": on_hdx.as_uri(), "last_modified": "2027-01-05"}
    monkeypatch.setattr(step0, "hdx_resource", lambda dataset, name: resource)
    b = {"hdx_dataset": "cod-ab-nga", "hdx_resource": "nga.shp.zip"}
    return b, digest, repo / "data" / "raw" / "nga.shp.zip"


def test_from_hdx_uses_the_file_when_its_hash_is_pinned(repo, monkeypatch):
    b, digest, zip_path = hdx_setup(repo, monkeypatch, {"nga_admin2.shp": b"v1"})
    step0.from_hdx({**b, "sha256": digest}, zip_path)
    assert hashlib.sha256(zip_path.read_bytes()).hexdigest() == digest


def test_from_hdx_stops_on_an_unpinned_file_and_leaves_the_pinned_zip(repo, monkeypatch):
    b, digest, zip_path = hdx_setup(repo, monkeypatch, {"nga_admin2.shp": b"republished"})
    zip_path.parent.mkdir(parents=True)
    zip_path.write_bytes(b"pinned zip")
    with pytest.raises(SystemExit) as stop:
        step0.from_hdx({**b, "sha256": "ab" * 32}, zip_path)
    msg = str(stop.value)
    assert digest in msg and "2027-01-05" in msg and "To re-pin" in msg
    assert zip_path.read_bytes() == b"pinned zip"
    assert (zip_path.parent / "hdx" / zip_path.name).exists()


# --- Monthly check: reports, never fails -------------------------------------------------------


def test_monthly_check_warns_and_exits_0_when_hdx_is_unreachable(monkeypatch, tmp_path, capsys):
    def offline(*args, **kwargs):
        raise OSError("network is unreachable")

    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(check.urllib.request, "urlopen", offline)
    assert check.main() == 0
    assert "::warning title=HDX boundaries check::Could not check HDX" in capsys.readouterr().out
    assert "network is unreachable" in summary.read_text(encoding="utf-8")


def test_monthly_check_counts_bytes_read():
    class Body:
        def __init__(self):
            self.chunks = [b"abc", b"de", b""]

        def read(self, size=-1):
            return self.chunks.pop(0)

    counted = check._Counter(Body())
    assert check.sha256_stream(counted) == hashlib.sha256(b"abcde").hexdigest()
    assert counted.n == 5


if __name__ == "__main__":
    sys.exit(pytest.main([__file__]))
