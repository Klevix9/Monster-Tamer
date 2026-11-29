import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fakes import InMemoryMonsterRepository
from helpers import PUBLIC_PEM, make_token

# write the test public key to a temp file so the app can read it
_key_dir = Path(tempfile.mkdtemp())
(_key_dir / "jwt_public.pem").write_text(PUBLIC_PEM)
os.environ["JWT_PUBLIC_KEY_FILE"] = str(_key_dir / "jwt_public.pem")

from app.main import app, get_repo  # noqa: E402
from app.seed import load_seed  # noqa: E402

# services/monsters/tests -> repo root -> seed/
SEED_DIR = Path(__file__).resolve().parents[3] / "seed"


@pytest.fixture(scope="session")
def seed():
    return load_seed(SEED_DIR)


@pytest.fixture
def anon(seed):
    # the real app with a fake database, no token
    app.dependency_overrides[get_repo] = lambda: InMemoryMonsterRepository(seed)
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def client(anon):
    # same, but every request sends a valid token
    anon.headers["Authorization"] = f"Bearer {make_token()}"
    return anon
