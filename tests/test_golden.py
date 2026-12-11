"""Golden test: re-pack 2006-10 from the raw data and compare byte-for-byte with tests/golden/2006-10.txt.

Skipped when the raw data or roots.parquet aren't present (e.g. in a fresh clone).
"""

from pathlib import Path

import pytest

from hns import pack
from hns.config import RAW

GOLDEN = Path(__file__).parent / "golden" / "2006-10.txt"


@pytest.mark.skipif(
    not (RAW / "data" / "2006" / "2006-10.parquet").exists() or not pack.ROOTS.exists(),
    reason="needs data/raw and data/derived/roots.parquet",
)
def test_golden_2006_10(tmp_path, monkeypatch):
    monkeypatch.setattr(pack, "DERIVED", tmp_path / "derived")
    monkeypatch.setattr(pack, "BLOCKS", tmp_path / "derived" / "blocks")
    monkeypatch.setattr(pack, "BLOCKIDS", tmp_path / "derived" / "blockids")
    monkeypatch.setattr(pack, "WINDOWS", tmp_path / "windows")
    pack.threads("2006-10", "2006-10", workers=1)
    pack.windows("2006-10", "2006-10", target=1_000_000, name="g")
    text = pack.read_window("g", "w0001")
    assert text == GOLDEN.read_text()
    assert not any(ln.startswith("#") and not ln.startswith(("#S ", "#C ", "# Hacker News window")) for ln in text.split("\n"))
