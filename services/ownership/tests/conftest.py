import os
import tempfile
from pathlib import Path

import pytest

from fakes import FakeMonsters, InMemoryRepo
from helpers import PUBLIC_PEM

# write the test public key to a temp file so the app can read it
_key_dir = Path(tempfile.mkdtemp())
(_key_dir / "jwt_public.pem").write_text(PUBLIC_PEM)
os.environ["JWT_PUBLIC_KEY_FILE"] = str(_key_dir / "jwt_public.pem")


@pytest.fixture
def repo():
    return InMemoryRepo()


@pytest.fixture
def monsters():
    return FakeMonsters()


@pytest.fixture
def client(repo, monsters):
    # the real app, but with fake database and fake monsters
    # (fastapi is imported here so the other tests don't need it)
    from fastapi.testclient import TestClient

    from app.main import app, get_monsters, get_repo

    app.dependency_overrides[get_repo] = lambda: repo
    app.dependency_overrides[get_monsters] = lambda: monsters
    yield TestClient(app)
    app.dependency_overrides.clear()
