from __future__ import annotations

from pathlib import Path
from urllib.request import Request, urlopen

from pec_lab.data.catalog import ArchiveSpec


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
    partial = target.with_suffix(target.suffix + ".part")
    request = Request(spec.url, headers={"User-Agent": "pec-counterfactual-lab/0.1"})

    try:
        with urlopen(request, timeout=120) as response, partial.open("wb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
        partial.replace(target)
    except Exception:
        partial.unlink(missing_ok=True)
        raise

    return target
