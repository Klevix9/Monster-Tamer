"""Keys and tokens for the tests (a new key pair is made for each run)."""

import base64
import hashlib
import hmac
import json
import time
import uuid

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.tokens import DEFAULT_AUDIENCE, DEFAULT_ISSUER

DROP = object()  # use this to leave a claim out


def _new_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


SIGNING_KEY = _new_key()      # acts like the account service key
ATTACKER_KEY = _new_key()     # a key we don't trust

PUBLIC_PEM = SIGNING_KEY.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
).decode()


def claims(sub=None, **overrides) -> dict:
    now = int(time.time())
    data = {
        "sub": str(sub or uuid.uuid4()),
        "iss": DEFAULT_ISSUER,
        "aud": DEFAULT_AUDIENCE,
        "iat": now,
        "exp": now + 3600,
        "jti": str(uuid.uuid4()),
    }
    data.update(overrides)
    return {k: v for k, v in data.items() if v is not DROP}


def make_token(sub=None, key=None, **overrides) -> str:
    return jwt.encode(claims(sub, **overrides), key or SIGNING_KEY, algorithm="RS256")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _segments(alg: str, sub=None) -> str:
    header = _b64(json.dumps({"alg": alg, "typ": "JWT"}).encode())
    payload = _b64(json.dumps(claims(sub)).encode())
    return f"{header}.{payload}"


def none_alg_token(sub=None) -> str:
    # unsigned token, must be refused
    return _segments("none", sub) + "."


def hs256_with_public_key_token(sub=None) -> str:
    # fake token signed with HS256 using the public key, must be refused
    signing_input = _segments("HS256", sub)
    signature = hmac.new(PUBLIC_PEM.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64(signature)}"
