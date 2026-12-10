import os
import tempfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from fakes import InMemoryRepo

# a new key pair for every test run, written to a temp file like the docker secret
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_dir = Path(tempfile.mkdtemp())
(_dir / "jwt_private.pem").write_bytes(
    PRIVATE_KEY.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
)
os.environ["JWT_PRIVATE_KEY_FILE"] = str(_dir / "jwt_private.pem")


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
