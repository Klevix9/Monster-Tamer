"""Password hashing: salted scrypt (standard library, no extra dependency)."""

import hashlib
import hmac
import secrets

# scrypt cost parameters. They are stored in the hash, so they can be raised later.
N, R, P = 2**14, 8, 1
SALT_BYTES = 16


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)  # a new random salt for every password
    digest = _scrypt(password, salt, N, R, P)
    return f"scrypt${N}${R}${P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = _scrypt(password, bytes.fromhex(salt_hex), int(n), int(r), int(p))
        return hmac.compare_digest(digest, bytes.fromhex(digest_hex))
    except ValueError:
        return False


# Used when the username does not exist, so a login for an unknown user takes
# about as long as one for a known user (no user enumeration by timing).
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
