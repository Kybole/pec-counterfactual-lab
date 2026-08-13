from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen

from pec_lab.data.catalog import ArchiveSpec

_LOCK_ATTEMPTS = 100
_LOCK_RETRY_SECONDS = 0.01


def archive_path(spec: ArchiveSpec, raw_root: Path) -> Path:
    if spec.source_family == "AEMO NEMDE":
        day = spec.coverage_start
        return raw_root / "aemo" / "nemde" / day / spec.filename
    month = spec.coverage_start[:7]
    return raw_root / "aemo" / "mmsdm" / month / spec.filename


def _publish_without_hard_links(partial: Path, target: Path) -> None:
    lock = target.with_suffix(target.suffix + ".lock")
    for _ in range(_LOCK_ATTEMPTS):
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if target.exists():
                return
            time.sleep(_LOCK_RETRY_SECONDS)
        else:
            break
    else:
        if target.exists():
            return
        raise TimeoutError(f"timed out waiting for publication lock: {lock}")

    publish: Path | None = None
    try:
        try:
            target.stat()
        except FileNotFoundError:
            pass
        else:
            return

        publish_descriptor, publish_name = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".publish", dir=target.parent
        )
        os.close(publish_descriptor)
        publish = Path(publish_name)

        with partial.open("rb") as source, publish.open("wb") as output:
            shutil.copyfileobj(source, output, length=1024 * 1024)

        try:
            target.stat()
        except FileNotFoundError:
            os.replace(publish, target)
        else:
            return
    finally:
        if publish is not None:
            publish.unlink(missing_ok=True)
        os.close(descriptor)
        lock.unlink(missing_ok=True)


def download_immutable(spec: ArchiveSpec, raw_root: Path) -> Path:
    target = archive_path(spec, raw_root)
    if target.exists():
        return target

    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, partial_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".part", dir=target.parent
    )
    os.close(descriptor)
    partial = Path(partial_name)
    request = Request(spec.url, headers={"User-Agent": "pec-counterfactual-lab/0.1"})

    try:
        with urlopen(request, timeout=120) as response, partial.open("wb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
        try:
            os.link(partial, target)
        except FileExistsError:
            return target
        except OSError:
            _publish_without_hard_links(partial, target)
    finally:
        partial.unlink(missing_ok=True)

    return target
