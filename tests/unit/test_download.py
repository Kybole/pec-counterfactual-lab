import os
from pathlib import Path
import time

import pytest

from pec_lab.data.catalog import ArchiveSpec
from pec_lab.data.download import archive_path, download_immutable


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

    def fail_urlopen(*args, **kwargs):
        raise AssertionError("network must not be called for an existing immutable source")

    monkeypatch.setattr("pec_lab.data.download.urlopen", fail_urlopen)

    assert archive_path(spec, tmp_path) == target
    result = download_immutable(spec, tmp_path)

    assert result == target
    assert result.read_bytes() == b"original"


def test_partial_download_is_removed_on_failure(tmp_path: Path, monkeypatch):
    spec = ArchiveSpec(
        source_family="AEMO NEMDE",
        filename="source.zip",
        url="https://example.invalid/source.zip",
        coverage_start="2024-07-28",
        coverage_end="2024-07-28",
    )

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


def test_final_target_created_during_download_is_reused_without_overwrite(tmp_path: Path, monkeypatch):
    spec = ArchiveSpec(
        source_family="AEMO NEMDE",
        filename="source.zip",
        url="https://example.invalid/source.zip",
        coverage_start="2024-07-28",
        coverage_end="2024-07-28",
    )
    target = archive_path(spec, tmp_path)

    class ConcurrentTargetResponse:
        def __init__(self):
            self.reads = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size):
            self.reads += 1
            if self.reads == 1:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"concurrent")
                return b"downloaded"
            return b""

    monkeypatch.setattr(
        "pec_lab.data.download.urlopen", lambda *args, **kwargs: ConcurrentTargetResponse()
    )

    result = download_immutable(spec, tmp_path)

    assert result == target
    assert result.read_bytes() == b"concurrent"
    assert not list(tmp_path.rglob("*.part"))


def test_download_publishes_when_hard_links_are_unsupported(tmp_path: Path, monkeypatch):
    spec = ArchiveSpec(
        source_family="AEMO NEMDE",
        filename="source.zip",
        url="https://example.invalid/source.zip",
        coverage_start="2024-07-28",
        coverage_end="2024-07-28",
    )

    class DownloadResponse:
        def __init__(self):
            self.reads = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size):
            self.reads += 1
            return b"downloaded" if self.reads == 1 else b""

    def unsupported_link(*args, **kwargs):
        raise OSError("hard links unavailable")

    monkeypatch.setattr("pec_lab.data.download.urlopen", lambda *args, **kwargs: DownloadResponse())
    monkeypatch.setattr("pec_lab.data.download.os.link", unsupported_link)

    result = download_immutable(spec, tmp_path)

    assert result == archive_path(spec, tmp_path)
    assert result.read_bytes() == b"downloaded"
    assert not list(tmp_path.rglob("*.part"))


def test_fallback_target_is_hidden_until_copy_completes(tmp_path: Path, monkeypatch):
    spec = ArchiveSpec(
        source_family="AEMO NEMDE",
        filename="source.zip",
        url="https://example.invalid/source.zip",
        coverage_start="2024-07-28",
        coverage_end="2024-07-28",
    )
    target = archive_path(spec, tmp_path)

    class DownloadResponse:
        def __init__(self):
            self.reads = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size):
            self.reads += 1
            return b"downloaded" if self.reads == 1 else b""

    def unsupported_link(*args, **kwargs):
        raise OSError("hard links unavailable")

    def copy_while_observing_target(source, output, length):
        output.write(b"down")
        output.flush()
        assert not target.exists()
        output.write(b"loaded")

    monkeypatch.setattr("pec_lab.data.download.urlopen", lambda *args, **kwargs: DownloadResponse())
    monkeypatch.setattr("pec_lab.data.download.os.link", unsupported_link)
    monkeypatch.setattr(
        "pec_lab.data.download.shutil.copyfileobj", copy_while_observing_target
    )

    result = download_immutable(spec, tmp_path)

    assert result == target
    assert result.read_bytes() == b"downloaded"


def test_fallback_copy_failure_leaves_no_published_artifact(tmp_path: Path, monkeypatch):
    spec = ArchiveSpec(
        source_family="AEMO NEMDE",
        filename="source.zip",
        url="https://example.invalid/source.zip",
        coverage_start="2024-07-28",
        coverage_end="2024-07-28",
    )
    target = archive_path(spec, tmp_path)

    class DownloadResponse:
        def __init__(self):
            self.reads = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size):
            self.reads += 1
            return b"downloaded" if self.reads == 1 else b""

    def unsupported_link(*args, **kwargs):
        raise OSError("hard links unavailable")

    def interrupted_copy(source, output, length):
        output.write(b"truncated")
        output.flush()
        raise OSError("copy interrupted")

    monkeypatch.setattr("pec_lab.data.download.urlopen", lambda *args, **kwargs: DownloadResponse())
    monkeypatch.setattr("pec_lab.data.download.os.link", unsupported_link)
    monkeypatch.setattr("pec_lab.data.download.shutil.copyfileobj", interrupted_copy)

    with pytest.raises(OSError, match="copy interrupted"):
        download_immutable(spec, tmp_path)

    assert not target.exists()
    assert not list(target.parent.iterdir())


def test_fallback_does_not_replace_target_hidden_by_stale_exists_check(
    tmp_path: Path, monkeypatch
):
    spec = ArchiveSpec(
        source_family="AEMO NEMDE",
        filename="source.zip",
        url="https://example.invalid/source.zip",
        coverage_start="2024-07-28",
        coverage_end="2024-07-28",
    )
    target = archive_path(spec, tmp_path)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"concurrent")

    class DownloadResponse:
        def __init__(self):
            self.reads = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size):
            self.reads += 1
            return b"downloaded" if self.reads == 1 else b""

    def unsupported_link(*args, **kwargs):
        raise OSError("hard links unavailable")

    real_exists = Path.exists

    def stale_target_observation(path):
        # Model a target appearing after an existence check on a replace-capable platform.
        if path == target:
            return False
        return real_exists(path)

    monkeypatch.setattr("pec_lab.data.download.urlopen", lambda *args, **kwargs: DownloadResponse())
    monkeypatch.setattr("pec_lab.data.download.os.link", unsupported_link)
    monkeypatch.setattr("pec_lab.data.download.os.rename", os.replace)
    monkeypatch.setattr(Path, "exists", stale_target_observation)

    result = download_immutable(spec, tmp_path)

    assert result == target
    assert result.read_bytes() == b"concurrent"
    assert not list(tmp_path.rglob("*.part"))


def test_fallback_does_not_steal_an_aged_lock_without_a_target(tmp_path: Path, monkeypatch):
    spec = ArchiveSpec(
        source_family="AEMO NEMDE",
        filename="source.zip",
        url="https://example.invalid/source.zip",
        coverage_start="2024-07-28",
        coverage_end="2024-07-28",
    )
    target = archive_path(spec, tmp_path)
    target.parent.mkdir(parents=True)
    lock = target.with_suffix(target.suffix + ".lock")
    lock.write_bytes(b"stale")
    stale_at = time.time() - 301
    os.utime(lock, (stale_at, stale_at))

    class DownloadResponse:
        def __init__(self):
            self.reads = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size):
            self.reads += 1
            return b"downloaded" if self.reads == 1 else b""

    def unsupported_link(*args, **kwargs):
        raise OSError("hard links unavailable")

    monkeypatch.setattr("pec_lab.data.download.urlopen", lambda *args, **kwargs: DownloadResponse())
    monkeypatch.setattr("pec_lab.data.download.os.link", unsupported_link)
    monkeypatch.setattr("pec_lab.data.download.time.sleep", lambda *args, **kwargs: None)

    with pytest.raises(TimeoutError, match="publication lock"):
        download_immutable(spec, tmp_path)

    assert not target.exists()
    assert lock.read_bytes() == b"stale"
    assert not list(tmp_path.rglob("*.part"))
