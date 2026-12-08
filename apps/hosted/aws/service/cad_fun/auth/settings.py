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
with the standard library (``Fetcher``).
"""

from __future__ import annotations

import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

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
    where it runs past ``limit``). Raises ``OSError`` where it is not answered."""

    def request(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None = None, *,
                timeout: float = 10, limit: int = 1 << 20) -> tuple[int, dict[str, str], bytes | None]: ...


class Fetcher:
    """``Http`` by ``urllib``: redirects followed, a refusal's status answered rather than raised."""

    def request(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None = None, *,
                timeout: float = 10, limit: int = 1 << 20) -> tuple[int, dict[str, str], bytes | None]:
        asked = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
        try:
            answer = urllib.request.urlopen(asked, timeout=timeout)  # noqa: S310 -- https addresses of known services
        except urllib.error.HTTPError as refused:
            answer = refused
        with answer:
            read = answer.read(limit + 1)
            return (answer.status, {name.lower(): value for name, value in answer.headers.items()},
                    None if len(read) > limit else read)
