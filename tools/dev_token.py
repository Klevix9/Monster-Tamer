"""Makes a test player token (only for local testing and CI, until login works).

Usage:
    python tools/dev_token.py                 # new random player
    python tools/dev_token.py <player-uuid>   # token for this player
"""

import sys
import time
import uuid
from pathlib import Path

import jwt

ISSUER = "monster-tamer-account"
AUDIENCE = "monster-tamer"
LIFETIME_SECONDS = 3600
KEY_FILE = Path(__file__).resolve().parents[1] / "certs" / "out" / "jwt_private.pem"


def main() -> None:
    player = uuid.UUID(sys.argv[1]) if len(sys.argv) > 1 else uuid.uuid4()
    if not KEY_FILE.exists():
        sys.exit(f"{KEY_FILE} not found. Run certs/generate-certs.sh first.")
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": str(player),
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + LIFETIME_SECONDS,
            "jti": str(uuid.uuid4()),
        },
        KEY_FILE.read_text(encoding="utf-8"),
        algorithm="RS256",
    )
    print(token)


if __name__ == "__main__":
    main()
