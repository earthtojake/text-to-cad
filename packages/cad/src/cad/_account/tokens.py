"""Where a computer keeps its sign-in to a remote, a record per remote's origin.

- **``account.json``** in the state folder (``places.state_dir``), this user's alone (``MODE``), always holds what is
  not secret, so knowing who is signed in never opens the keychain::

      {"<origin>": {"account": {"id", "email", "name", "via"}, "store": "keychain" | "file",
                    "tokens"?: {"access", "expires", "refresh"}, "pending"?: {...}}}

- **The tokens** go to the system's keychain through ``keyring`` (macOS Keychain, Windows Credential Manager, the
  Secret Service on Linux): service ``cad:<origin>``, user the account's id, the value ``{"access", "expires",
  "refresh"}`` as JSON. Where ``keyring`` has no working backend (a headless Linux, an agent's sandbox), the same
  object goes in the record's ``tokens`` (``store: "file"``).
- **``pending``**: a device flow started where no one could wait for it (``device.Pending``), finished by the next
  ``cad login``; gone once it expires.
- **``CAD_TOKEN``**: a personal token in the environment, the configured remote's alone (``client.env_token``), which
  wins over anything kept for that remote, is never written anywhere and never refreshed (``env_token``).

A record's tokens are its origin's alone: they are looked up by the exact origin a request goes to, and the request is
made to that origin.

Every change is made under the state folder's one lock (``file_lock.state``), which a refresh holds too.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

FILE = "account.json"
# The tokens may be in it: this user's alone to read or write.
MODE = 0o600
STORES = ("keychain", "file")


@dataclass(frozen=True)
class Tokens:
    """An access token, when it expires (seconds since the epoch) and the refresh token that replaces both."""

    access: str
    expires: float
    refresh: str

    def kept(self) -> dict[str, str]:
        return {"access": self.access, "expires": stamp(self.expires), "refresh": self.refresh}

    @classmethod
    def read(cls, value: Any) -> Tokens | None:
        """The tokens ``kept`` wrote, or None for anything else."""
        if not isinstance(value, dict):
            return None
        access, refresh, expires = value.get("access"), value.get("refresh"), seconds(value.get("expires"))
        if not (isinstance(access, str) and access and isinstance(refresh, str) and refresh and expires is not None):
            return None
        return cls(access, expires, refresh)


def stamp(when: float) -> str:
    """A time as the files and the remote say it: ISO 8601, UTC, to the second (``2026-12-04T10:10:00Z``)."""
    return datetime.fromtimestamp(when, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seconds(text: Any) -> float | None:
    """A time ``stamp`` wrote, in seconds since the epoch; None for anything else."""
    if not isinstance(text, str):
        return None
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()


def env_token() -> str | None:
    """``CAD_TOKEN``, a personal token, where the environment holds one: a credential of the configured remote alone,
    which ``client.env_token`` gives a request of that origin and of no other."""
    token = str(os.environ.get("CAD_TOKEN") or "").strip()
    return token or None


def folder() -> Path:
    from cad._state.places import state_dir

    return state_dir()


def path() -> Path:
    """``account.json`` in the state folder."""
    return folder() / FILE


def read() -> dict[str, Any]:
    """Every remote's record: ``{}`` where there is no file, or a broken one. Raises ``OSError`` where the file is
    there but cannot be read now."""
    try:
        text = path().read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    try:
        kept = json.loads(text)
    except ValueError:
        return {}
    return kept if isinstance(kept, dict) else {}


def record(origin: str) -> dict[str, Any]:
    """The remote's record, without its tokens' secrets and without opening the keychain: ``{}`` for none, and for a
    file that cannot be read now."""
    try:
        kept = read().get(origin)
    except OSError:
        return {}
    return dict(kept) if isinstance(kept, dict) else {}


def update(change: Callable[[dict[str, Any]], None]) -> None:
    """Change every remote's record (``change`` takes the whole object and changes it in place) and write it back, all
    under the state folder's lock. Raises ``OSError`` where it cannot be read or written."""
    from cad._state import file_lock
    from cad._state.folder import Folder

    root = folder()
    root.mkdir(parents=True, exist_ok=True)
    with file_lock.state(root):
        kept = read()
        before = json.dumps(kept, sort_keys=True)
        change(kept)
        for origin in [origin for origin, entry in kept.items() if not entry]:
            del kept[origin]
        if json.dumps(kept, sort_keys=True) != before:
            Folder(root).write(FILE, (json.dumps(kept, indent=2, sort_keys=True) + "\n").encode("utf-8"), MODE)


# ---- the keychain ----------------------------------------------------------------------------------------------


def service(origin: str) -> str:
    """The keychain's service name of a remote's tokens."""
    return f"cad:{origin}"


def keychain() -> Any | None:
    """``keyring``'s backend where it has one that works here; None where it has none (its fail or null backend), or
    cannot be loaded at all."""
    try:
        import keyring

        backend = keyring.get_keyring()
    except Exception:  # noqa: BLE001 - any failure to find one is none
        return None
    try:
        priority = float(backend.priority)
    except Exception:  # noqa: BLE001
        return None
    return backend if priority > 0 else None


def keychain_name(backend: Any | None = None) -> str:
    """The keychain, as a person knows it on this system."""
    module = type(backend).__module__ if backend is not None else ""
    if module.endswith("macOS") or (backend is None and sys.platform == "darwin"):
        return "the macOS Keychain"
    if module.endswith("Windows") or (backend is None and sys.platform == "win32"):
        return "Windows Credential Manager"
    if module.endswith(("SecretService", "libsecret")):
        return "the Secret Service"
    if module.endswith("kwallet"):
        return "KWallet"
    return "the system keychain"


def _keychain_set(origin: str, account: str, tokens: Tokens) -> bool:
    backend = keychain()
    if backend is None:
        return False
    try:
        backend.set_password(service(origin), account, json.dumps(tokens.kept(), sort_keys=True))
    except Exception:  # noqa: BLE001 - a keychain that refuses is one that is not there
        return False
    return True


def _keychain_get(origin: str, account: str) -> Tokens | None:
    backend = keychain()
    if backend is None:
        return None
    try:
        value = backend.get_password(service(origin), account)
    except Exception:  # noqa: BLE001
        return None
    try:
        return Tokens.read(json.loads(value)) if value else None
    except ValueError:
        return None


def _keychain_delete(origin: str, account: str) -> None:
    backend = keychain()
    if backend is None:
        return
    try:
        backend.delete_password(service(origin), account)
    except Exception:  # noqa: BLE001 - none there is what was wanted
        pass


# ---- a sign-in -------------------------------------------------------------------------------------------------


class Unkept(OSError):
    """Neither the keychain nor the state folder could keep a sign-in."""


def keep(origin: str, account: dict[str, Any], tokens: Tokens) -> str:
    """Keep a sign-in to ``origin``: the tokens in the keychain where one works, else in ``account.json``; the account
    in ``account.json`` either way, and any pending sign-in gone. Answers the store, ``"keychain"`` or ``"file"``.
    Raises ``Unkept`` where the state folder cannot be written (nothing is left in the keychain then: no record would
    say it is there)."""
    ident = str(account["id"])
    store = "keychain" if _keychain_set(origin, ident, tokens) else "file"

    def change(kept: dict[str, Any]) -> None:
        kept[origin] = {"account": {key: account.get(key) for key in ("id", "email", "name", "via")}, "store": store,
                        **({"tokens": tokens.kept()} if store == "file" else {})}

    try:
        update(change)
    except OSError as error:
        if store == "keychain":
            _keychain_delete(origin, ident)
        raise Unkept(str(error)) from None
    return store


def load(origin: str) -> tuple[dict[str, Any], str, Tokens | None] | None:
    """The sign-in kept for ``origin``: its account, its store and its tokens (None where the store no longer holds
    them); None where none is kept."""
    kept = record(origin)
    account = kept.get("account")
    if not isinstance(account, dict) or not isinstance(account.get("id"), str) or kept.get("store") not in STORES:
        return None
    store = kept["store"]
    tokens = _keychain_get(origin, account["id"]) if store == "keychain" else Tokens.read(kept.get("tokens"))
    return account, store, tokens


def replace(origin: str, tokens: Tokens) -> None:
    """The rotated tokens of a sign-in kept for ``origin``, written where its others were. Raises ``OSError`` where
    they cannot be."""
    found = load(origin)
    if found is None:
        return
    account, store, _ = found
    if store == "keychain":
        if not _keychain_set(origin, account["id"], tokens):
            raise OSError(f"{keychain_name(keychain())} did not take the new token")
        return

    def change(kept: dict[str, Any]) -> None:
        if isinstance(kept.get(origin), dict):
            kept[origin]["tokens"] = tokens.kept()

    update(change)


def forget(origin: str) -> tuple[dict[str, Any], Tokens | None] | None:
    """Remove the sign-in kept for ``origin``, its tokens from wherever they are and any pending one with it; answers
    the account and the tokens it held, or None where none was kept. Raises ``OSError`` where ``account.json``
    cannot be written."""
    found = load(origin)
    if found is not None and found[1] == "keychain":
        _keychain_delete(origin, found[0]["id"])

    def change(kept: dict[str, Any]) -> None:
        kept.pop(origin, None)

    if found is not None or record(origin):
        update(change)
    return None if found is None else (found[0], found[2])


def drop_tokens(origin: str) -> None:
    """A refused refresh: the sign-in's tokens removed, wherever they are, and its account with them."""
    try:
        forget(origin)
    except OSError:
        pass


# ---- a pending sign-in -----------------------------------------------------------------------------------------


def pending(origin: str, now: float) -> dict[str, Any] | None:
    """The device flow started for ``origin`` and not finished, while it has not expired."""
    found = record(origin).get("pending")
    if not isinstance(found, dict):
        return None
    expires = seconds(found.get("expires"))
    return found if expires is not None and expires > now else None


def keep_pending(origin: str, flow: dict[str, Any]) -> None:
    """Keep a device flow for the next ``cad login``. Raises ``OSError`` where it cannot be."""

    def change(kept: dict[str, Any]) -> None:
        entry = kept.get(origin) if isinstance(kept.get(origin), dict) else {}
        kept[origin] = {**entry, "pending": flow}

    update(change)


def drop_pending(origin: str) -> None:
    """The pending device flow of ``origin`` gone, where there was one."""
    if "pending" not in record(origin):
        return

    def change(kept: dict[str, Any]) -> None:
        if isinstance(kept.get(origin), dict):
            kept[origin].pop("pending", None)

    try:
        update(change)
    except OSError:
        pass
