from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The wiring reads hand-saved CSVs from <data dir>/raw/_inbox. Point the data dir at an empty
    temporary directory so that no test ever reads the author's real inbox."""
    monkeypatch.setenv("SOCIOSCOPE_DATA_DIR", str(tmp_path))
    return tmp_path
