import os
import tempfile

# Lakehouse jetable : les tests ne touchent ni /data ni PostgreSQL.
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="supportai-tests-")
os.environ.setdefault("PSEUDONYM_KEY", "cle-de-test")
os.environ["SPARK_DRIVER_MEMORY"] = "1500m"

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def spark():
    from spark.common import session

    s = session("tests")
    yield s
    s.stop()


@pytest.fixture(autouse=True)
def no_database(monkeypatch):
    monkeypatch.setattr("quality.validate.insert", lambda *a, **k: None)


@pytest.fixture
def lake(monkeypatch, tmp_path):
    """Un lakehouse vide par test."""
    import spark.common as common

    monkeypatch.setattr(common, "LAKE", str(tmp_path / "lakehouse"))
    return tmp_path
