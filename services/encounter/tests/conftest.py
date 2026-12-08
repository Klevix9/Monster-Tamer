import os
import tempfile
from pathlib import Path

import pytest

from fakes import Clock, FakeAccount, FakeHistorian, FakeMonsters, FakeOwnership, InMemoryRepo
from helpers import PUBLIC_PEM

_key_dir = Path(tempfile.mkdtemp())
(_key_dir / "jwt_public.pem").write_text(PUBLIC_PEM)
os.environ["JWT_PUBLIC_KEY_FILE"] = str(_key_dir / "jwt_public.pem")


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def repo(clock):
    return InMemoryRepo(clock)


@pytest.fixture
def world():
    from app.main import Services
    return Services(FakeMonsters(), FakeOwnership(), FakeHistorian(), FakeAccount())


@pytest.fixture
def client(repo, world):
    from fastapi.testclient import TestClient

    from app.main import app, get_repo, get_services

    app.dependency_overrides[get_repo] = lambda: repo
    app.dependency_overrides[get_services] = lambda: world
    yield TestClient(app)
    app.dependency_overrides.clear()
