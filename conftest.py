import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "src"))


@pytest.fixture(autouse=True)
def _isolated_state_dir(tmp_path, monkeypatch):
    """Never let a test read or write the real ./state directory."""
    monkeypatch.setenv("STATE_DIR", str(tmp_path / "state"))
