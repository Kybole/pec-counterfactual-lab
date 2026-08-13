import errno
import os
from pathlib import Path

import pytest

from pec_lab.data.catalog import ArchiveSpec
from pec_lab.data.download import (
    RawCacheConflictError,
    RawCachePublicationError,
    archive_path,
    download_immutable,
)


def _spec() -> ArchiveSpec:
    return ArchiveSpec(
        source_family="AEMO NEMDE",
        filename="source.zip",
        url="https://example.invalid/source.zip",
        coverage_start="2024-07-28",
        coverage_end="2024-07-28",
    )


class DownloadResponse:
    def __init__(self, content: bytes):
        self.content = content

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size):
        content, self.content = self.content, b""
        return content


def test_absent_target_is_published_with_exact_bytes(tmp_path: Path, monkeypatch):
    spec = _spec()
    monkeypatch.setattr(
        "pec_lab.data.download.urlopen", lambda *args, **kwargs: DownloadResponse(b"downloaded")
    )

    result = download_immutable(spec, tmp_path)

    assert result == archive_path(spec, tmp_path)
    assert result.read_bytes() == b"downloaded"
    assert not list(tmp_path.rglob("*.part"))


def test_concurrent_identical_target_is_accepted_without_overwrite(
    tmp_path: Path, monkeypatch
):
    spec = _spec()
    target = archive_path(spec, tmp_path)

    def concurrent_link(staged_path, target_path):
        assert Path(staged_path).read_bytes() == b"downloaded"
        Path(target_path).write_bytes(b"downloaded")
        os.utime(target_path, ns=(1_700_000_000_000_000_000,) * 2)
        raise FileExistsError(errno.EEXIST, "target already exists", target_path)

    monkeypatch.setattr(
        "pec_lab.data.download.urlopen", lambda *args, **kwargs: DownloadResponse(b"downloaded")
    )
    monkeypatch.setattr("pec_lab.data.download.os.link", concurrent_link)

    result = download_immutable(spec, tmp_path)

    assert result == target
    assert target.read_bytes() == b"downloaded"
    assert target.stat().st_mtime_ns == 1_700_000_000_000_000_000
    assert not list(tmp_path.rglob("*.part"))


def test_concurrent_conflicting_target_is_preserved_and_rejected(
    tmp_path: Path, monkeypatch
):
    spec = _spec()
    target = archive_path(spec, tmp_path)

    def concurrent_link(staged_path, target_path):
        assert Path(staged_path).read_bytes() == b"downloaded"
        Path(target_path).write_bytes(b"concurrent winner")
        raise FileExistsError(errno.EEXIST, "target already exists", target_path)

    monkeypatch.setattr(
        "pec_lab.data.download.urlopen", lambda *args, **kwargs: DownloadResponse(b"downloaded")
    )
    monkeypatch.setattr("pec_lab.data.download.os.link", concurrent_link)

    with pytest.raises(RawCacheConflictError, match="Conflicting immutable raw cache artifact"):
        download_immutable(spec, tmp_path)

    assert target.read_bytes() == b"concurrent winner"
    assert not list(tmp_path.rglob("*.part"))


def test_unsupported_hard_link_fails_closed_without_fallback(tmp_path: Path, monkeypatch):
    spec = _spec()
    target = archive_path(spec, tmp_path)

    def unsupported_link(*args, **kwargs):
        raise OSError(errno.ENOTSUP, "hard links unavailable")

    def forbidden_replace(*args, **kwargs):
        raise AssertionError("os.replace fallback must not be used")

    monkeypatch.setattr(
        "pec_lab.data.download.urlopen", lambda *args, **kwargs: DownloadResponse(b"downloaded")
    )
    monkeypatch.setattr("pec_lab.data.download.os.link", unsupported_link)
    monkeypatch.setattr("pec_lab.data.download.os.replace", forbidden_replace)

    with pytest.raises(RawCachePublicationError, match="Atomic no-clobber publication"):
        download_immutable(spec, tmp_path)

    assert not target.exists()
    assert not list(tmp_path.rglob("*.part"))


def test_existing_raw_file_is_reused_without_overwrite(tmp_path: Path, monkeypatch):
    spec = ArchiveSpec(
        source_family="AEMO MMSDM",
        filename="source.zip",
        url="https://example.invalid/source.zip",
        coverage_start="2024-07-01",
        coverage_end="2024-07-31",
    )
    target = tmp_path / "aemo" / "mmsdm" / "2024-07" / "source.zip"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"original")
    os.utime(target, ns=(1_700_000_000_000_000_000,) * 2)

    def fail_urlopen(*args, **kwargs):
        raise AssertionError("network must not be called for an existing immutable source")

    monkeypatch.setattr("pec_lab.data.download.urlopen", fail_urlopen)

    assert archive_path(spec, tmp_path) == target
    result = download_immutable(spec, tmp_path)

    assert result == target
    assert result.read_bytes() == b"original"
    assert result.stat().st_mtime_ns == 1_700_000_000_000_000_000


def test_partial_download_is_removed_on_failure(tmp_path: Path, monkeypatch):
    spec = _spec()

    class BrokenResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size):
            raise OSError("network interrupted")

    monkeypatch.setattr("pec_lab.data.download.urlopen", lambda *args, **kwargs: BrokenResponse())

    with pytest.raises(OSError, match="network interrupted"):
        download_immutable(spec, tmp_path)

    assert not list(tmp_path.rglob("*.part"))
