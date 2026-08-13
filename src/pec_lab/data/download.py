from __future__ import annotations

import os
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

from pec_lab.data.catalog import ArchiveSpec
from pec_lab.data.manifest import sha256_file


class RawCachePublicationError(RuntimeError):
    pass


class RawCacheConflictError(RawCachePublicationError):
    pass


def archive_path(spec: ArchiveSpec, raw_root: Path) -> Path:
    if spec.source_family == "AEMO NEMDE":
        day = spec.coverage_start
        return raw_root / "aemo" / "nemde" / day / spec.filename
    month = spec.coverage_start[:7]
    return raw_root / "aemo" / "mmsdm" / month / spec.filename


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
            if sha256_file(target) != sha256_file(partial):
                raise RawCacheConflictError(
                    f"Conflicting immutable raw cache artifact: {target}"
                )
        except OSError as exc:
            raise RawCachePublicationError(
                f"Atomic no-clobber publication failed for raw cache target: {target}"
            ) from exc
    finally:
        partial.unlink(missing_ok=True)

    return target
