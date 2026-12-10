"""Connection to the historian database (historian-db)."""

import logging
import os
import ssl
import time
from pathlib import Path

import pg8000.dbapi

log = logging.getLogger("historian.db")


def _setting(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _read_secret(path: str) -> str:
    # the password is a docker secret file, not an env variable
    return Path(path).read_text(encoding="utf-8").strip()


def connect() -> pg8000.dbapi.Connection:
    # encrypted connection, the db certificate is checked with our CA
    tls = ssl.create_default_context(cafile=_setting("CA_FILE", "/certs/ca.crt"))
    return pg8000.dbapi.connect(
        host=_setting("DB_HOST", "historian-db"),
        port=int(_setting("DB_PORT", "5432")),
        database=_setting("DB_NAME", "historian"),
        user=_setting("DB_USER", "historian"),
        password=_read_secret(_setting("DB_PASSWORD_FILE", "/run/secrets/db_password")),
        ssl_context=tls,
        timeout=5,
    )


def connect_with_retry(attempts: int = 10, delay: float = 2.0) -> pg8000.dbapi.Connection:
    # used at startup, in case the db is not ready yet
    for attempt in range(1, attempts + 1):
        try:
            return connect()
        except (OSError, pg8000.dbapi.InterfaceError, pg8000.dbapi.DatabaseError) as exc:
            if attempt == attempts:
                raise
            log.warning("Database not reachable (attempt %d/%d): %s", attempt, attempts, exc)
            time.sleep(delay)
    raise RuntimeError("unreachable")
