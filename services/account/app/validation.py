"""Allow-list checks for what players send us (Lab 08)."""

import re

from .errors import ApiError

USERNAME_RE = re.compile(r"[A-Za-z0-9_]{3,20}")
DISPLAY_NAME_RE = re.compile(r"[A-Za-z0-9_ .'-]{1,30}")
AVATARS = frozenset({"default"} | {f"avatar_{i:02d}" for i in range(1, 7)})
SPECIALS = set("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")


def clean_username(raw: str) -> str:
    # Check before lowercasing: lower() turns some non-ASCII characters into ASCII ones.
    if not USERNAME_RE.fullmatch(raw):
        raise ApiError(400, "invalid_username",
                       "Username must be 3-20 characters: letters, digits or _.")
    return raw.lower()


def check_password(password: str) -> None:
    ok = (
        8 <= len(password) <= 128
        and any(c in "0123456789" for c in password)
        and any(c in SPECIALS for c in password)
    )
    if not ok:
        raise ApiError(400, "invalid_password",
                       "Password must be 8-128 characters and contain a digit and a special character.")


def clean_display_name(raw: str) -> str:
    name = raw.strip()
    if not DISPLAY_NAME_RE.fullmatch(name):
        raise ApiError(400, "invalid_display_name",
                       "Display name must be 1-30 characters: letters, digits, space or _ . ' -")
    return name


def check_avatar(avatar: str) -> str:
    if avatar not in AVATARS:
        raise ApiError(400, "invalid_avatar", "Unknown avatar.")
    return avatar
