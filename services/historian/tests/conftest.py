import os
import tempfile
from pathlib import Path

import pytest

from fakes import InMemoryRepo
from helpers import PUBLIC_PEM

_key_dir = Path(tempfile.mkdtemp())
(_key_dir / "jwt_public.pem").write_text(PUBLIC_PEM)
os.environ["JWT_PUBLIC_KEY_FILE"] = str(_key_dir / "jwt_public.pem")


@pytest.fixture
def repo():
    return InMemoryRepo()


@pytest.fixture
def client(repo):
    from fastapi.testclient import TestClient

    from app.main import app, get_repo

    app.dependency_overrides[get_repo] = lambda: repo
    yield TestClient(app)
    app.dependency_overrides.clear()
