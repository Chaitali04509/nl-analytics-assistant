import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


@pytest.fixture(scope="session")
def fixture_db(tmp_path_factory) -> Path:
    from make_fixture import build

    return build(tmp_path_factory.mktemp("db") / "fixture.duckdb", n_patients=300, seed=7)
