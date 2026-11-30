"""The historical TAR calibration stays auditable without an active code runner."""

import hashlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "research/evidence/tar_calibration_static"
HASHES = {
    "run_development_v1.py.txt": "fad0d8ed77e09ff1ae6e5508015daeb27af590cce390dcbe3ef843497e11d0e9",
    "run_development_v2.py.txt": "8569fcfbb31ce98fc65af587c1ca8c0d2683822fe5dd63a2b222ee664752a329",
    "test_development_v1.py.txt": "967e60e8501cbf9e9afca9acedc808993f199f0810311fdc73f8334b87cdfc3b",
    "test_development_v2.py.txt": "19c1beb193bae55c472d2671cc5737806d7c0dd484b2352ded2791a67b485cea",
}


def test_historical_runner_is_static_and_byte_identical():
    assert not (ROOT / "evals/tar_calibration/run_development.py").exists()
    assert not (ROOT / "tests/evals/tar_calibration/test_development.py").exists()
    for name, expected in HASHES.items():
        path = ARCHIVE / name
        assert path.is_file()
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected
