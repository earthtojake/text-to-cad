"""What sign-in is configured with, and what it reaches beyond its tables: the secrets, the mail a code goes in, and
the providers it asks over HTTPS.

**Settings.** The service's origin (``ORIGIN``: the authorization server's issuer, the API's base; empty, the origin
each request names) and the MCP server's (``MCP_ORIGIN``, the origin by default) are the function's environment, read
apart from the secrets, so a failure to read those breaks only what needs one. The secrets are SSM Parameter Store's,
SecureString parameters under ``/cad-fun/<stage>/`` (``SECRETS_PATH``), read once a function instance, at the first
need of one: ``github-client-id``, ``github-client-secret``, ``google-client-id``, ``google-client-secret`` (a provider
without both is not offered), ``email-code-key`` (the key email codes are kept under; none, no code is mailed) and
``origin-secret`` (the value CloudFront sends the function with every request, which vouches for the viewer's
address it gives). ``scripts/deploy/hosted_aws.py secrets`` and ``deploy`` put them. Nothing secret is in the stack's
template, the package, the function's environment or a log.

**Mail** (``Mailer``): a sign-in code's, sent by SES from ``MAIL_FROM`` (``SesMailer``); none where it is not set.

**HTTPS** (``Http``): GitHub's and Google's token and user endpoints, and an app's client metadata document, asked
with the standard library (``Fetcher``). An address an app names is anyone's to choose, so every request is held to
the public internet and to one deadline: https alone, to a name every address of which is public (no loopback,
private, link-local, shared or reserved address: the function's own runtime and its neighbours are never asked), the
connection made to the address checked, no redirect followed, and the whole exchange (resolving, connecting, TLS,
sending, every byte read) ended at its deadline, however slowly the other end answers.
"""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

__all__ = ["Fetcher", "Http", "Mailer", "SECRET_NAMES", "SesMailer", "Settings", "origins_of", "secret_of",
           "secrets_of", "settings_of"]

# The secrets' names under the stage's path.
SECRET_NAMES = ("github-client-id", "github-client-secret", "google-client-id", "google-client-secret",
                "email-code-key", "origin-secret")


@dataclass(frozen=True)
class Settings:
    """Sign-in's secrets (None for one not set)."""

    github_id: str | None = None
    github_secret: str | None = None
    google_id: str | None = None
    google_secret: str | None = None
    code_key: str | None = None
    origin_secret: str | None = None

    @property
    def github(self) -> bool:
        return bool(self.github_id and self.github_secret)

    @property
    def google(self) -> bool:
        return bool(self.google_id and self.google_secret)


def secrets_of(ssm: Any, path: str) -> dict[str, str]:
    """The SecureString parameters under ``path``, decrypted, by their names under it."""
    found: dict[str, str] = {}
    token = None
    while True:
        asked: dict[str, Any] = {"Path": path, "WithDecryption": True, "Recursive": False}
        if token:
            asked["NextToken"] = token
        page = ssm.get_parameters_by_path(**asked)
        for parameter in page.get("Parameters", []):
            found[parameter["Name"][len(path):].lstrip("/")] = parameter["Value"]
        token = page.get("NextToken")
        if not token:
            return found


def secret_of(ssm: Any, name: str) -> str | None:
    """The SecureString parameter ``name``, decrypted; None where there is none."""
    try:
        return ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
    except ssm.exceptions.ParameterNotFound:
        return None


def origins_of(environ: Mapping[str, str]) -> tuple[str, str]:
    """The service's origin and the MCP server's, as the environment names them ("" for the request's own)."""
    origin = environ.get("ORIGIN", "").rstrip("/")
    return origin, environ.get("MCP_ORIGIN", "").rstrip("/") or origin


def settings_of(secrets: Mapping[str, str]) -> Settings:
    return Settings(github_id=secrets.get("github-client-id") or None,
                    github_secret=secrets.get("github-client-secret") or None,
                    google_id=secrets.get("google-client-id") or None,
                    google_secret=secrets.get("google-client-secret") or None,
                    code_key=secrets.get("email-code-key") or None,
                    origin_secret=secrets.get("origin-secret") or None)


class Mailer(Protocol):
    """Sends one mail: a sign-in code's."""

    def send(self, to: str, subject: str, text: str, html: str) -> None: ...


class SesMailer:
    """Mail by SES (``sesv2``'s ``send_email``), from ``sender`` (``login@<domain>``), named ``cad.fun``. SES sends
    only from a domain whose DNS records it has verified."""

    def __init__(self, sesv2: Any, sender: str) -> None:
        self.sesv2, self.sender = sesv2, sender

    def send(self, to: str, subject: str, text: str, html: str) -> None:
        self.sesv2.send_email(FromEmailAddress=f"cad.fun <{self.sender}>", Destination={"ToAddresses": [to]},
                              Content={"Simple": {"Subject": {"Data": subject, "Charset": "UTF-8"},
                                                  "Body": {"Text": {"Data": text, "Charset": "UTF-8"},
                                                           "Html": {"Data": html, "Charset": "UTF-8"}}}})


class Http(Protocol):
    """One HTTPS request: its status, its headers (names lower-case) and at most ``limit`` bytes of its body (None
    where it runs past ``limit``), the whole exchange ended at ``timeout`` seconds. A redirect is answered as any
    status, never followed. Raises ``OSError`` where it is not answered (or not asked: not https, not public)."""

    def request(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None = None, *,
                timeout: float = 5, limit: int = 1 << 20) -> tuple[int, dict[str, str], bytes | None]: ...


def public(address: str) -> bool:
    """Whether ``address`` (an IP address as ``getaddrinfo`` gives it) is on the public internet: not loopback,
    private, link-local, shared (100.64/10), multicast, reserved or unspecified; an IPv4 address mapped into IPv6 is
    held to IPv4's rule."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _tls(raw: socket.socket, host: str) -> socket.socket:
    return ssl.create_default_context().wrap_socket(raw, server_hostname=host)


class Fetcher:
    """``Http`` over the public internet alone (the module's **HTTPS**). ``allowed`` (``public``) and ``wrap`` (TLS,
    verified against the URL's host) are the tests' to replace."""

    def __init__(self, allowed: Callable[[str], bool] = public,
                 wrap: Callable[[socket.socket, str], socket.socket] = _tls) -> None:
        self.allowed, self.wrap = allowed, wrap

    def request(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None = None, *,
                timeout: float = 5, limit: int = 1 << 20) -> tuple[int, dict[str, str], bytes | None]:
        end = time.monotonic() + timeout
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname:
            raise OSError(f"only an https address is asked, not {url[:200]}")
        host, port = parts.hostname, parts.port or 443
        addresses = self._resolved(host, port, end)
        refused = [address for address in addresses if not self.allowed(address)]
        if refused or not addresses:
            raise OSError(f"{host} is not on the public internet ({', '.join(refused[:3]) or 'no address'})")
        raw = socket.create_connection((addresses[0], port), timeout=self._left(end))
        held = [raw]
        watchdog = threading.Timer(self._left(end), lambda: _shut(held[0]))  # the deadline, whatever is waited on
        watchdog.daemon = True
        watchdog.start()
        try:
            held[0] = self.wrap(raw, host)
            held[0].settimeout(self._left(end))
            connection = http.client.HTTPSConnection(host, port, timeout=self._left(end))
            connection.sock = held[0]  # the address checked, not the name resolved again
            target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
            connection.request(method, target, body=body, headers={**dict(headers), "Connection": "close"})
            answer = connection.getresponse()
            read = answer.read(limit + 1)
            if time.monotonic() >= end:
                raise TimeoutError(f"{host} answered past the deadline of {timeout} seconds")
            return (answer.status, {name.lower(): value for name, value in answer.headers.items()},
                    None if len(read) > limit else read)
        except (http.client.HTTPException, ValueError) as error:
            raise OSError(f"{host} answered no HTTP: {error}") from None
        finally:
            watchdog.cancel()
            _shut(held[0])
            held[0].close()

    @staticmethod
    def _left(end: float) -> float:
        left = end - time.monotonic()
        if left <= 0:
            raise TimeoutError("the deadline passed")
        return left

    def _resolved(self, host: str, port: int, end: float) -> list[str]:
        """Every address ``host`` resolves to, resolved within the deadline (in a thread of its own, which is left to
        end by itself where the resolver is slower)."""
        found: list[Any] = []

        def resolve() -> None:
            try:
                found.append([each[4][0] for each in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)])
            except OSError as error:
                found.append(error)

        resolving = threading.Thread(target=resolve, daemon=True)
        resolving.start()
        resolving.join(self._left(end))
        if not found:
            raise TimeoutError(f"{host} was not resolved within the deadline")
        if isinstance(found[0], OSError):
            raise found[0]
        return list(dict.fromkeys(found[0]))


def _shut(held: socket.socket) -> None:
    try:
        socket.socket.shutdown(held, socket.SHUT_RDWR)
    except OSError:
        pass
