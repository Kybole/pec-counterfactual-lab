import os
from datetime import date
from pathlib import Path

import pytest

from pec_lab.data.catalog import nemde_daily_archive
from pec_lab.data.download import download_immutable


@pytest.mark.real_aemo
def test_real_28_july_nemde_archive_downloads_to_immutable_cache(tmp_path: Path):
    if os.environ.get("PEC_LAB_RUN_REAL_AEMO") != "1":
        pytest.skip("set PEC_LAB_RUN_REAL_AEMO=1 to use live AEMO data")

    spec = nemde_daily_archive(date(2024, 7, 28))
    path = download_immutable(spec, tmp_path)

    assert path.name == "NemSpdOutputs_20240728_loaded.zip"
    assert path.stat().st_size > 100_000_000
