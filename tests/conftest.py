import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import make_project  # noqa: E402


@pytest.fixture
def project(tmp_path):
    return make_project(tmp_path)


@pytest.fixture
def sample_png(tmp_path):
    import make_sample_page

    path = tmp_path / "sample.png"
    make_sample_page.render(skew=1.5).save(path)
    return path
