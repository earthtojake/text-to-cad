"""The authorization server, issuer ``ORIGIN``, for two protected resources: the API, ``<ORIGIN>/v1``, and the MCP
server, ``<MCP_ORIGIN>/mcp``. It answers on the wire as the Workers OAuth Provider library 1.4.0 does in its
authorization-server role, which the clients of this service were made against: the same metadata, endpoints, checks,
error words and descriptions, token shapes and lifetimes.

* ``GET /.well-known/oauth-authorization-server`` (RFC 8414): its metadata, with the device grant and its endpoint
  (RFC 8628). ``OPTIONS`` of it, of the token endpoint and of registration answers a browser's preflight; each of
  their answers carries CORS headers where the request names an ``Origin``.
* ``POST /oauth/register`` (RFC 7591): a client, public (``none``, PKCE) or confidential (a secret, kept as its
  SHA-256), registered for 90 days, renewed as its tokens are used. An app may also be known by its client metadata
  document: a ``client_id`` that is an https URL is read from there (``Provider.client``), never registered.
* ``GET /oauth/authorize``: the request checked (``parse``) before the consent page; ``begin``, ``approve``, ``deny``
  and ``complete`` are the consent's steps, each bound to the browser that started it (a ``__Host-`` cookie naming
  the transaction's digest).
* ``POST /oauth/token``: the authorization code (S256 PKCE, required of a public client), the refresh token (each use
  rotates it, and keeps the one presented valid until the new one is used), and revocation (RFC 7009: a request with
  a ``token`` and no ``grant_type``; ``POST /oauth/revoke`` is the same). The device grant is ``device.py``'s.

An authorization code, a refresh token and an access token are each ``<account>:<grant>:<32 random characters>``; the
``oauth`` table keeps only their SHA-256. An access token lives an hour and is bound to one resource (RFC 8707); a grant
lives 30 days from the last use of its refresh token. ``cad`` is the public client ``cad-cli`` (no secret, PKCE), the
service's own, registered nowhere.

Not taken: client authentication by a signed assertion (``private_key_jwt``), which the metadata does not offer.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, unquote_plus, urlsplit, urlunsplit

from .basics import challenge, cookie, form_pairs, random_string, same, secret, sha256, url_encode
from .settings import Http
from .store import Kv
from .tokens import SCOPES

__all__ = ["ACCESS_SECONDS", "CLI", "DEVICE_GRANT", "AuthorizationError", "CimdError", "OAuthError", "Provider",
           "REFRESH_SECONDS", "Site", "scopes_of"]

CLI = "cad-cli"
ACCESS_SECONDS = 3600
# A refresh token's grant lives this long from its last use.
REFRESH_SECONDS = 30 * 24 * 3600
CODE_SECONDS = 600
TRANSACTION_SECONDS = 600
REGISTRATION_SECONDS = 90 * 24 * 3600
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
_GRANTS = ("authorization_code", "refresh_token")
_AUTH_METHODS = ("client_secret_basic", "client_secret_post", "none")
_SECRET_METHODS = ("client_secret_basic", "client_secret_post")
_BLOCKED_SCHEMES = ("javascript", "data", "vbscript", "file", "mailto", "blob")
_REGISTRATION_BYTES = 1 << 20
_CIMD_BYTES = 5120
_CIMD_AGENT = "cad-fun (authorization server)"
_CIMD_SECONDS = 5  # one deadline for the whole read of a client metadata document (``settings.Fetcher``)
_CIMD_FAILED_SECONDS = 60  # a document that could not be read is not asked for again in this long
_NO_CACHE = (("cache-control", "no-store"), ("pragma", "no-cache"))
_JSON = "application/json"
_SCOPE_TOKEN = re.compile(r"[\x21\x23-\x5b\x5d-\x7e]+")


@dataclass(frozen=True)
class Site:
    """The service's origins, as a request reaches them: the issuer's (``origin``) and the MCP server's."""

    origin: str
    mcp_origin: str

    @property
    def api_resource(self) -> str:
        return f"{self.origin}/v1"

    @property
    def mcp_resource(self) -> str:
        return f"{self.mcp_origin}/mcp"

    @property
    def resources(self) -> tuple[str, str]:
        return self.api_resource, self.mcp_resource

    def cli_redirect(self) -> str:
        """Where ``cad-cli``'s codes would be sent: nowhere a browser goes, as the service trades them itself."""
        return f"{self.origin}/device/done"


class OAuthError(Exception):
    """An answer ``{"error", "error_description"}`` of an endpoint, with its status and headers."""

    def __init__(self, code: str, description: str, status: int = 400,
                 headers: Iterable[tuple[str, str]] = ()) -> None:
        super().__init__(description)
        self.code, self.description, self.status, self.headers = code, description, status, tuple(headers)

    def payload(self) -> dict[str, str]:
        return {"error": self.code, "error_description": self.description}


class AuthorizationError(Exception):
    """An authorization request refused: back to the client (``redirect_to``) where it may be trusted with it, else
    said on the service's own page."""

    def __init__(self, code: str, description: str, redirect_to: str | None = None) -> None:
        super().__init__(description)
        self.code, self.description, self.redirect_to = code, description, redirect_to


class CimdError(Exception):
    """A client metadata document that could not be read or is no client's."""


def scopes_of(scope: str | Iterable[str] | None) -> list[str]:
    """The scopes of ``scope`` (a space-separated list, or a list) the service knows; every one where it names
    none."""
    asked = re.split(r"\s+", scope) if isinstance(scope, str) else list(scope or [])
    known = [name for name in SCOPES if name in asked]
    return known if [each for each in asked if each] else list(SCOPES)


# --- addresses -----------------------------------------------------------------------------------------------------


def _loopback(host: str | None) -> bool:
    host = (host or "").lower()
    if host in ("localhost", "::1", "[::1]"):
        return True
    found = re.fullmatch(r"127\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})", host)
    return bool(found) and all(int(part) <= 255 for part in found.groups())


def _split(uri: str):
    try:
        parts = urlsplit(uri)
        parts.port  # noqa: B018 -- raises for a port that is none
        return parts
    except ValueError:
        return None


def safe_redirect(uri: str) -> bool:
    """Whether a redirect address may be held at all: no control character, a scheme none of the dangerous ones,
    no fragment, no user in it, and one that parses."""
    text = uri.strip()
    if not text or re.search(r"[\x00-\x1f\x7f-\x9f]", text) or ":" not in text:
        return False
    scheme = text.split(":", 1)[0].lower()
    if scheme in _BLOCKED_SCHEMES or not re.fullmatch(r"[a-z][a-z0-9+.-]*", scheme) or "#" in text:
        return False
    parts = _split(text)
    return parts is not None and "@" not in parts.netloc


def allowed_redirect(uri: str) -> bool:
    """Whether a redirect address is one the policy takes: https, or http on a loopback host."""
    parts = _split(uri.strip())
    if parts is None or not parts.hostname:
        return False
    return parts.scheme.lower() == "https" or (parts.scheme.lower() == "http" and _loopback(parts.hostname))


def _loopback_uri(uri: str) -> bool:
    parts = _split(uri)
    return parts is not None and parts.scheme.lower() in ("http", "https") and _loopback(parts.hostname)


def redirect_matches(asked: str, registered: Iterable[str]) -> bool:
    """Whether ``asked`` is one of ``registered``: exactly, but that a loopback address's port is not compared
    (RFC 8252)."""
    for each in registered:
        if _loopback_uri(asked) and _loopback_uri(each):
            one, other = urlsplit(asked), urlsplit(each)
            if (one.scheme.lower(), (one.hostname or "").lower(), one.path or "/", one.query) == (
                    other.scheme.lower(), (other.hostname or "").lower(), other.path or "/", other.query):
                return True
        elif asked == each:
            return True
    return False


def _resource_uri(value: str) -> bool:
    if not value or not re.fullmatch(r"[\x21-\x7e]+", value) or re.search(r'["\\#]', value):
        return False
    if not re.fullmatch(r"https?://[^/?]+(/[^?]*)?(\?.*)?", value, re.IGNORECASE):
        return False
    return not re.search(r"%(?![0-9A-Fa-f]{2})", value)


def _same_resource(value: str, configured: str) -> bool:
    one, other = urlsplit(value), urlsplit(configured)
    return (one.scheme.lower(), one.netloc.lower(), one.path or "/", one.query) == (
        other.scheme.lower(), other.netloc.lower(), other.path or "/", other.query)


def resolve_resource(site: Site, values: list[str]) -> str | None:
    """The configured resource ``values`` name, all of them the one; None for none, or several."""
    distinct = list(dict.fromkeys(values))
    if len(distinct) != 1 or not _resource_uri(distinct[0]):
        return None
    return next((each for each in site.resources if _same_resource(distinct[0], each)), None)


def with_params(uri: str, params: Iterable[tuple[str, str]], drop: Iterable[str] = ()) -> str:
    """``uri`` with ``params`` set in its query (and the names of ``drop`` taken out first), the query written as
    ``URLSearchParams`` writes it."""
    parts = urlsplit(uri)
    given = list(params)
    names = {name for name, _ in given} | set(drop)
    kept = [(name, value) for name, value in parse_qsl(parts.query, keep_blank_values=True) if name not in names]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, url_encode([*kept, *given]), ""))


def _error_redirect(site: Site, redirect_uri: str, code: str, description: str | None, state: str) -> str:
    params = [("error", code)]
    if description is not None:
        params.append(("error_description", description))
    if state:
        params.append(("state", state))
    params.append(("iss", site.origin))
    return with_params(redirect_uri, params, drop=("error", "error_description", "error_uri", "state", "iss"))


def cors(request: Any, headers: Iterable[tuple[str, str]] = ()) -> list[tuple[str, str]]:
    """``headers``, with the CORS headers of an answer to a request that names its ``Origin``."""
    kept = list(headers)
    origin = request.header("origin")
    if not origin:
        return kept
    return [*kept, ("access-control-allow-origin", origin), ("access-control-allow-methods", "*"),
            ("access-control-allow-headers", "Authorization, *"), ("access-control-max-age", "86400"),
            ("vary", "Origin"), ("access-control-expose-headers", "WWW-Authenticate, Retry-After")]


# --- client metadata -----------------------------------------------------------------------------------------------


def _typeof(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    return "string" if isinstance(value, str) else "object"


def _string(meta: dict, field: str) -> str | None:
    if field not in meta:
        return None
    if not isinstance(meta[field], str):
        raise ValueError(f"Invalid {field}: expected string, got {_typeof(meta[field])}")
    return meta[field]


def _strings(meta: dict, field: str) -> list[str] | None:
    if field not in meta:
        return None
    if not isinstance(meta[field], list):
        raise ValueError(f"Invalid {field}: expected array, got {_typeof(meta[field])}")
    if any(not isinstance(each, str) for each in meta[field]):
        raise ValueError(f"Invalid {field}: array must contain only strings")
    return list(meta[field])


def _uri(meta: dict, field: str) -> str | None:
    value = _string(meta, field)
    if value is not None:
        parts = _split(value)
        if parts is None or parts.scheme.lower() not in ("http", "https") or not parts.netloc:
            raise ValueError(f"Invalid {field}: must be an absolute http: or https: URL")
    return value


_FIELDS = ("client_name", "client_uri", "logo_uri", "policy_uri", "tos_uri", "jwks_uri")


def client_metadata(meta: Any, *, accepted: tuple[str, ...] = _AUTH_METHODS, default_method: str = "client_secret_basic",
                    full_policy: bool = True) -> dict[str, Any]:
    """A client's metadata (a registration's, or a metadata document's) checked and settled: its fields, its grant
    and response types, and the one way it authenticates. Raises ``ValueError`` with the line that says why."""
    if not isinstance(meta, dict):
        raise ValueError("Client metadata must be a JSON object")
    method = _string(meta, "token_endpoint_auth_method")
    methods = _strings(meta, "token_endpoint_auth_methods_supported")
    alg = _string(meta, "token_endpoint_auth_signing_alg")
    algs = _strings(meta, "token_endpoint_auth_signing_alg_values_supported")
    if method is not None and methods is not None and method not in methods:
        raise ValueError("token_endpoint_auth_method must be included in token_endpoint_auth_methods_supported")
    if alg is not None and algs is not None and alg not in algs:
        raise ValueError("token_endpoint_auth_signing_alg must be included in "
                         "token_endpoint_auth_signing_alg_values_supported")
    _string(meta, "client_id")
    redirects = _strings(meta, "redirect_uris")
    found: dict[str, Any] = {"client_name": _string(meta, "client_name")}
    for field in _FIELDS[1:]:
        found[field] = _uri(meta, field)
    i18n: dict[str, str] = {}
    for key in meta:
        name, mark, tag = key.partition("#")
        if mark and name in ("client_name", "client_uri", "logo_uri", "tos_uri", "policy_uri") and name and tag:
            i18n[key] = _string(meta, key) if name == "client_name" else _uri(meta, key)
    contacts = _strings(meta, "contacts")
    grants = _strings(meta, "grant_types")
    responses = _strings(meta, "response_types")
    grants = list(dict.fromkeys(each for each in (["authorization_code"] if grants is None else grants)
                                if each in _GRANTS))
    if not grants:
        raise ValueError(f"No supported grant types requested. This server supports: {', '.join(_GRANTS)}")
    advertised = methods if methods is not None else [method if method is not None else default_method]
    chosen = method if method in accepted else next((each for each in accepted if each in advertised), None)
    if chosen is None:
        raise ValueError("Client does not support an accepted token endpoint authentication method. Supported "
                         f"methods: {', '.join(accepted)}. Client advertised: {', '.join(advertised) or '(none)'}")
    responses = ["code"] if responses is None else responses
    for each in responses:
        if each != "code":
            raise ValueError(f"Unsupported response_type: {each}")
    if ("authorization_code" in grants) != ("code" in responses):
        raise ValueError("grant_types authorization_code and response_types code must be registered together")
    if not redirects:
        raise ValueError("redirect_uris is required and must not be empty")
    if not all(safe_redirect(each) for each in redirects):
        raise ValueError("Invalid redirect URI")
    if full_policy and not any(allowed_redirect(each) for each in redirects):
        raise ValueError("Redirect URI must use https, or http on a loopback host")
    return {**found, "redirect_uris": redirects, "i18n": i18n or None, "contacts": contacts, "grant_types": grants,
            "response_types": responses, "token_endpoint_auth_method": chosen,
            "explicit": method is not None or methods is not None}


def _cimd_url(client_id: str) -> bool:
    parts = _split(client_id)
    return parts is not None and parts.scheme == "https" and bool(parts.path)


# --- the server ----------------------------------------------------------------------------------------------------


class Provider:
    """The authorization server over the ``oauth`` table (``Kv``), reading client metadata documents by ``http``."""

    def __init__(self, kv: Kv, http: Http, *, clock: Callable[[], float] = time.time) -> None:
        self.kv, self.http, self.clock = kv, http, clock
        # Whether an account may be given tokens: False for one that is gone or being deleted (``Accounts.live``).
        self.live: Callable[[str], bool] = lambda account: True
        self._documents: dict[str, tuple[float, dict[str, Any]]] = {}
        # Whether this request's caller may have one more document read for it (its address counted, ``limits``):
        # set by the routes for each request (an instance answers one at a time); None reads without counting.
        self.may_fetch: Callable[[], bool] | None = None

    # --- metadata ------------------------------------------------------------------------------------------------

    def metadata(self, site: Site) -> dict[str, Any]:
        """RFC 8414's document, with the device grant the token endpoint also takes, and its endpoint."""
        return {"issuer": site.origin, "authorization_endpoint": f"{site.origin}/oauth/authorize",
                "token_endpoint": f"{site.origin}/oauth/token", "protected_resources": list(site.resources),
                "registration_endpoint": f"{site.origin}/oauth/register", "scopes_supported": list(SCOPES),
                "response_types_supported": ["code"], "response_modes_supported": ["query"],
                "grant_types_supported": [*_GRANTS, DEVICE_GRANT],
                "token_endpoint_auth_methods_supported": list(_AUTH_METHODS),
                "revocation_endpoint": f"{site.origin}/oauth/token", "code_challenge_methods_supported": ["S256"],
                "authorization_response_iss_parameter_supported": True,
                "client_id_metadata_document_supported": True,
                "device_authorization_endpoint": f"{site.origin}/oauth/device"}

    # --- clients -------------------------------------------------------------------------------------------------

    def client(self, site: Site, client_id: str) -> dict[str, Any] | None:
        """The client ``client_id`` names: ``cad-cli``, a registered one, or one its metadata document describes
        (raises ``CimdError`` where that document cannot be read or is none); None for none."""
        if client_id == CLI:
            return {"clientId": CLI, "redirectUris": [site.cli_redirect()], "clientName": "cad",
                    "grantTypes": list(_GRANTS), "responseTypes": ["code"], "tokenEndpointAuthMethod": "none",
                    "authMethodExplicit": True}
        if _cimd_url(client_id):
            return self._document_client(client_id)
        return self.kv.get(f"client:{client_id}")

    def register(self, body: bytes, declared: str) -> tuple[int, dict[str, Any]]:
        """``POST /oauth/register``: the status and the answer (raises ``OAuthError``)."""
        if (declared.isdigit() and int(declared) > _REGISTRATION_BYTES) or len(body) > _REGISTRATION_BYTES:
            raise OAuthError("invalid_request", "Request payload too large, must be under 1 MiB", 413)
        try:
            meta = json.loads(body.decode("utf-8", "replace"))
        except ValueError:
            raise OAuthError("invalid_request", "Invalid JSON payload") from None
        try:
            settled = client_metadata(meta)
        except ValueError as error:
            raise OAuthError("invalid_client_metadata", str(error)) from None
        now = int(self.clock())
        client_id = random_string(16)
        secret = None if settled["token_endpoint_auth_method"] == "none" else random_string(32)
        record = {"clientId": client_id, "redirectUris": settled["redirect_uris"],
                  "clientName": settled["client_name"], "logoUri": settled["logo_uri"],
                  "clientUri": settled["client_uri"], "policyUri": settled["policy_uri"],
                  "tosUri": settled["tos_uri"], "jwksUri": settled["jwks_uri"], "i18n": settled["i18n"],
                  "contacts": settled["contacts"], "grantTypes": settled["grant_types"],
                  "responseTypes": settled["response_types"], "registrationDate": now,
                  "tokenEndpointAuthMethod": settled["token_endpoint_auth_method"],
                  "authMethodExplicit": settled["explicit"] or None,
                  "clientSecret": None if secret is None else sha256(secret),
                  "registrationExpiresAt": now + REGISTRATION_SECONDS}
        record = {key: value for key, value in record.items() if value is not None}
        self.kv.put(f"client:{client_id}", record, ttl=REGISTRATION_SECONDS)
        answer = {"client_id": client_id, "redirect_uris": settled["redirect_uris"],
                  "client_name": settled["client_name"], "logo_uri": settled["logo_uri"],
                  "client_uri": settled["client_uri"], "policy_uri": settled["policy_uri"],
                  "tos_uri": settled["tos_uri"], "jwks_uri": settled["jwks_uri"], "contacts": settled["contacts"],
                  "grant_types": settled["grant_types"], "response_types": settled["response_types"],
                  "token_endpoint_auth_method": settled["token_endpoint_auth_method"], "client_id_issued_at": now,
                  **(settled["i18n"] or {})}
        if secret is not None:
            answer.update(client_secret=secret, client_secret_expires_at=now + REGISTRATION_SECONDS,
                          client_secret_issued_at=now)
        return 201, {key: value for key, value in answer.items() if value is not None}

    def _document_client(self, url: str) -> dict[str, Any]:
        """The client an app's metadata document describes: read at ``url`` (kept as long as the document's
        ``Cache-Control`` says, a week at most), its last good copy used for a day where it cannot be read."""
        now = self.clock()
        if re.search(r"[\x00-\x20\x7f-\x9f\\]", url):
            raise CimdError("Client Identifier URL contains invalid whitespace or characters")
        parts = urlsplit(url)
        if parts.username or parts.password:
            raise CimdError("Client Identifier URL must not contain userinfo")
        if parts.fragment or "#" in url:
            raise CimdError("Client Identifier URL must not contain a fragment")
        if any(unquote_plus(segment) in (".", "..") for segment in parts.path.split("/")):
            raise CimdError("Client Identifier URL must not contain dot path segments")
        held = self._documents.get(url)
        if held and held[0] > now:
            return held[1]
        copy_key, failed_key = f"cimd:{sha256(url)}", f"cimd-failed:{sha256(url)}"
        if self.kv.get(failed_key):  # failed within the minute: not asked again, its last good copy or the failure
            status, headers, body = 0, {}, b""
        else:
            if self.may_fetch is not None and not self.may_fetch():
                raise CimdError("Too many app descriptions were read for this address: wait a minute")
            try:
                status, headers, body = self.http.request("GET", url, {"Accept": _JSON, "Cache-Control": "no-store",
                                                                       "User-Agent": _CIMD_AGENT},
                                                          timeout=_CIMD_SECONDS, limit=_CIMD_BYTES)
            except OSError:
                status, headers, body = 0, {}, b""
            if not 200 <= status < 300 or body is None:
                self.kv.put(failed_key, "1", ttl=_CIMD_FAILED_SECONDS)
        if status == 410:
            self.kv.delete(copy_key)
        if not 200 <= status < 300:
            copy = self.kv.get(copy_key) if status in (0, 404, 408, 429) or status >= 500 else None
            if copy and copy["storedAt"] > now - 86400:
                return self._client_of(url, copy["document"])
            raise CimdError(f"Failed to fetch client metadata: HTTP {status}" if status else
                            "Failed to fetch client metadata")
        if body is None:
            raise CimdError(f"Response exceeded size limit of {_CIMD_BYTES} bytes")
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError:
            raise CimdError("Client metadata response is not valid UTF-8") from None
        client = self._client_of(url, text)
        ages = re.findall(r"(?:s-maxage|max-age)=(\d+)", headers.get("cache-control", ""))
        if ages and not re.search(r"no-cache|no-store|private", headers.get("cache-control", "")) and int(ages[0]) > 0:
            self._documents[url] = (now + min(int(ages[0]), 7 * 86400), client)
        self.kv.put(copy_key, {"document": text, "storedAt": int(now)}, ttl=86400)
        return client

    @staticmethod
    def _client_of(url: str, text: str) -> dict[str, Any]:
        try:
            meta = json.loads(text)
        except ValueError:
            raise CimdError("Client metadata response is not valid JSON") from None
        if not isinstance(meta, dict):
            raise CimdError("Client metadata must be a JSON object")
        if meta.get("client_id") != url:
            raise CimdError(f'client_id "{meta.get("client_id")}" does not match metadata URL "{url}"')
        if not isinstance(meta.get("client_name"), str) or not meta["client_name"].strip():
            raise CimdError("client_name is required and must not be empty")
        if "client_secret" in meta or "client_secret_expires_at" in meta:
            raise CimdError("CIMD documents must not contain client secrets")
        method = meta.get("token_endpoint_auth_method")
        if method in ("client_secret_basic", "client_secret_post", "client_secret_jwt"):
            raise CimdError(f"CIMD clients cannot use symmetric token endpoint authentication method: {method}")
        try:
            settled = client_metadata(meta, accepted=("none",), default_method="none", full_policy=False)
        except ValueError as error:
            raise CimdError(str(error).replace("Client does not", "CIMD client does not")) from None
        return {"clientId": url, "redirectUris": settled["redirect_uris"], "clientName": settled["client_name"],
                "clientUri": settled["client_uri"], "logoUri": settled["logo_uri"],
                "grantTypes": settled["grant_types"], "responseTypes": settled["response_types"],
                "tokenEndpointAuthMethod": "none", "document": True}

    # --- authorization -------------------------------------------------------------------------------------------

    def parse(self, site: Site, query: Any) -> dict[str, Any]:
        """An authorization request (``GET /oauth/authorize``'s query), checked: raises ``AuthorizationError``
        (back to the client where its redirect may be trusted), or ``CimdError``."""

        def given(name: str) -> str | None:
            return query.get(name) or None

        client_id = given("client_id")
        if not client_id:
            raise AuthorizationError("invalid_request", "client_id is required")
        client = self.client(site, client_id)
        if not client:
            raise AuthorizationError("invalid_request", "Invalid client_id")
        redirect_uri = given("redirect_uri") or ""
        if not (safe_redirect(redirect_uri) and allowed_redirect(redirect_uri)) or not redirect_matches(
                redirect_uri, client["redirectUris"]):
            raise AuthorizationError("invalid_request", "Invalid redirect URI")
        state = query.get("state") or ""

        def refused(code: str, description: str) -> AuthorizationError:
            return AuthorizationError(code, description, _error_redirect(site, redirect_uri, code, description, state))

        resources = query.get_all("resource")
        resource = site.mcp_resource if not resources else resolve_resource(site, resources)
        if resource is None:
            raise refused("invalid_target", "The resource parameter must name exactly one configured protected resource")
        response_type = given("response_type")
        if not response_type:
            raise refused("invalid_request", "response_type is required")
        if response_type != "code":
            raise refused("unsupported_response_type",
                          f"The authorization server does not support response_type {response_type}")
        if "code" not in client.get("responseTypes", ["code"]):
            raise refused("unauthorized_client", f"The client is not registered for response_type {response_type}")
        code_challenge, method = given("code_challenge"), given("code_challenge_method")
        if code_challenge:
            method = method or "plain"
            if method not in ("plain", "S256"):
                raise refused("invalid_request", f"Unsupported PKCE code_challenge_method: {method}")
            if method == "plain":
                raise refused("invalid_request", "The plain PKCE method is not allowed. Use S256 instead.")
        elif method:
            raise refused("invalid_request", "PKCE code_challenge is required when code_challenge_method is provided.")
        elif client.get("tokenEndpointAuthMethod") == "none":
            raise refused("invalid_request", "Public clients must use PKCE with the authorization code flow.")
        asked = {"responseType": "code", "clientId": client_id, "redirectUri": redirect_uri,
                 "scope": [each for each in (query.get("scope") or "").split(" ") if each], "state": state,
                 "resource": resource, "issuer": site.origin}
        if code_challenge:
            asked.update(codeChallenge=code_challenge, codeChallengeMethod=method)
        return asked

    def describe(self, site: Site, asked: dict[str, Any]) -> dict[str, Any]:
        """What the consent page shows of a request."""
        client = self.client(site, asked["clientId"]) or {}
        redirect = asked["redirectUri"]
        host = urlsplit(redirect).hostname or redirect
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        found = {"clientId": asked["clientId"],
                 "clientName": client.get("clientName") if (client.get("clientName") or "").strip() else asked["clientId"],
                 "clientDomain": urlsplit(asked["clientId"]).hostname if client.get("document") else None,
                 "clientUri": client.get("clientUri"), "logoUri": client.get("logoUri"), "redirectUri": redirect,
                 "redirectHost": host, "redirectIsLoopback": _loopback_uri(redirect), "scope": list(asked["scope"])}
        return found

    def begin(self, asked: dict[str, Any]) -> tuple[str, list[tuple[str, str]]]:
        """A consent's transaction: its handle, which the page's form carries, and the headers that bind it to this
        browser (a ``__Host-`` cookie holding its digest, 10 minutes)."""
        handle = secret(32)
        digest = sha256(handle)
        self.kv.put(f"transaction:{digest}", {"kind": "consent", "request": asked}, ttl=TRANSACTION_SECONDS)
        return handle, [("set-cookie", f"__Host-oauth-consent-{digest[:16]}={digest}; Path=/; Secure; HttpOnly; "
                                       f"SameSite=Lax; Max-Age={TRANSACTION_SECONDS}"),
                        ("cache-control", "no-store"), ("content-security-policy", "frame-ancestors 'none'"),
                        ("x-frame-options", "DENY")]

    def _open(self, request: Any, handle: str) -> tuple[str, dict[str, Any]]:
        if not handle:
            raise AuthorizationError("invalid_request", "Missing transaction handle")
        digest = sha256(handle)
        name = f"__Host-oauth-consent-{digest[:16]}"
        held = cookie(request, name)
        if held is None:
            raise AuthorizationError("invalid_request", "This authorization was not started in this browser; start again")
        if not same(held, digest):
            raise AuthorizationError("invalid_request",
                                     "This authorization belongs to a different browser session; start again")
        found = self.kv.get(f"transaction:{digest}")
        if not found or found.get("kind") != "consent":
            raise AuthorizationError("invalid_request", "This authorization expired or was already used; start again")
        return digest, found["request"]

    @staticmethod
    def _ended(digest: str) -> tuple[str, str]:
        return ("set-cookie", f"__Host-oauth-consent-{digest[:16]}=; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=0")

    def approve(self, request: Any, handle: str, scope: list[str]) -> tuple[dict[str, Any], list[tuple[str, str]]]:
        """The person allowed the request, for ``scope``: the request as allowed, the transaction ended."""
        digest, asked = self._open(request, handle)
        if any(not isinstance(each, str) or not _SCOPE_TOKEN.fullmatch(each) or each not in SCOPES for each in scope):
            raise AuthorizationError("invalid_scope", "Approved scopes must be ones this server supports")
        self.kv.delete(f"transaction:{digest}")
        return {**asked, "scope": list(dict.fromkeys(scope))}, [("cache-control", "no-store"), self._ended(digest)]

    def deny(self, site: Site, request: Any, handle: str) -> tuple[str, list[tuple[str, str]]]:
        """The person denied the request: where the client is told so, and the headers that end the transaction."""
        digest, asked = self._open(request, handle)
        self.kv.delete(f"transaction:{digest}")
        return (_error_redirect(site, asked["redirectUri"], "access_denied", None, asked.get("state") or ""),
                [("cache-control", "no-store"), self._ended(digest)])

    def complete(self, site: Site, asked: dict[str, Any], account: str, scope: list[str], *,
                 metadata: dict[str, Any] | None = None, revoke_others: bool | None = None) -> str:
        """A new grant of ``asked``'s client for ``account``, and its code: where the browser goes with it. A client
        known by its registration keeps one grant an account and resource: the others it held end."""
        if not account or ":" in account:
            raise TypeError('userId must be a non-empty string without ":"')
        client = self.client(site, asked["clientId"])
        if not client or not redirect_matches(asked["redirectUri"], client["redirectUris"]):
            raise ValueError("Invalid redirect URI. The redirect URI provided does not match any registered URI for "
                             "this client.")
        grant_id = random_string(16)
        code = f"{account}:{grant_id}:{random_string(32)}"
        grant = {"id": grant_id, "clientId": asked["clientId"], "userId": account, "scope": list(scope),
                 "metadata": metadata or {}, "createdAt": int(self.clock()), "authCodeId": sha256(code),
                 "codeLive": True, "resource": asked["resource"], "redirectUri": asked["redirectUri"]}
        if asked.get("codeChallenge"):
            grant.update(codeChallenge=asked["codeChallenge"], codeChallengeMethod=asked["codeChallengeMethod"])
        self.kv.put(f"account:{account}", grant, ttl=CODE_SECONDS, sk=f"grant:{grant_id}")
        if revoke_others if revoke_others is not None else not client.get("document"):
            for _sk, other in self.kv.under(f"account:{account}", "grant:"):
                if other["id"] != grant_id and other["clientId"] == grant["clientId"] and \
                        other.get("resource") == grant["resource"]:
                    self.revoke_grant(account, other["id"])
        params = [("code", code)] + ([("state", asked["state"])] if asked.get("state") else []) + [("iss", site.origin)]
        return with_params(asked["redirectUri"], params)

    # --- the token endpoint --------------------------------------------------------------------------------------

    def token(self, site: Site, request: Any) -> tuple[int, dict[str, Any] | None, list[tuple[str, str]]]:
        """``POST /oauth/token``: the status, the answer (None for revocation's empty one) and its headers. Raises
        ``OAuthError``."""
        media = request.header("content-type").split(";")[0].strip().lower()
        if media != "application/x-www-form-urlencoded":
            raise OAuthError("invalid_request", "Content-Type must be application/x-www-form-urlencoded")
        values: dict[str, list[str]] = {}
        for name, value in form_pairs(request.body()):
            if name in ("client_id", "client_secret", "client_assertion", "client_assertion_type") and not value:
                continue
            values.setdefault(name, []).append(value)
        for name, each in values.items():
            if name != "resource" and len(each) > 1:
                raise OAuthError("invalid_request", f'Request parameter "{name}" must not be repeated')
        form = {name: each[0] for name, each in values.items()}
        client = self._authenticated(site, request, form)
        if not form.get("grant_type") and form.get("token"):
            self._revoke(client, form["token"], form.get("token_type_hint"))
            self._renew_registration(client)
            return 200, None, []
        grant_type = form.get("grant_type")
        if grant_type not in _GRANTS:
            raise OAuthError("unsupported_grant_type", "Grant type not supported")
        registered = client.get("grantTypes", [])
        if grant_type not in registered and not (grant_type == "refresh_token" and "authorization_code" in registered):
            raise OAuthError("unauthorized_client", "The client is not registered for this grant type")
        resources = values.get("resource")
        if grant_type == "authorization_code":
            if resources is not None and resolve_resource(site, resources) is None:
                raise OAuthError("invalid_target",
                                 "The resource parameter must name exactly one configured protected resource")
            answer = self._exchange(site, client, form, resources)
        else:
            answer = self._refresh(site, client, form, resources)
        self._renew_registration(client)
        return 200, answer, []

    def _authenticated(self, site: Site, request: Any, form: dict[str, str]) -> dict[str, Any]:
        """The client a token request authenticates as (raises ``OAuthError``)."""
        basic = None
        header = request.header("authorization").strip()
        challenge_headers: tuple[tuple[str, str], ...] = ()
        if header[:6].lower() == "basic " or header.lower() == "basic":
            challenge_headers = (("www-authenticate", 'Basic realm="OAuth"'),)
            if any(form.get(name) for name in ("client_id", "client_secret", "client_assertion")):
                raise OAuthError("invalid_request", "Client must not use multiple authentication methods")
            basic = self._basic(header[6:].strip(), challenge_headers)
        if form.get("client_assertion") or form.get("client_assertion_type"):
            if form.get("client_secret"):
                raise OAuthError("invalid_request", "Client must not use multiple authentication methods")
            if not (form.get("client_assertion") and form.get("client_assertion_type")):
                raise OAuthError("invalid_request", "client_assertion and client_assertion_type must be sent together")
            raise OAuthError("invalid_client", "Client authentication failed", 401)
        client_id, secret = basic if basic else (form.get("client_id"), form.get("client_secret"))
        if not client_id:
            raise OAuthError("invalid_client", "Client ID is required", 401, challenge_headers)
        try:
            client = self.client(site, client_id)
        except CimdError:
            client = None
        if not client:
            raise OAuthError("invalid_client", "Client not found", 401, challenge_headers)
        presented = "client_secret_basic" if basic else "client_secret_post" if form.get("client_secret") else "none"
        registered = client.get("tokenEndpointAuthMethod", "client_secret_basic")
        legacy = (presented in _SECRET_METHODS and registered in _SECRET_METHODS and not client.get("document")
                  and not client.get("authMethodExplicit"))
        if presented != registered and not legacy:
            raise OAuthError("invalid_client", "Client authentication failed", 401, challenge_headers)
        if presented in _SECRET_METHODS:
            if not secret:
                raise OAuthError("invalid_client", "Client authentication failed: missing client_secret", 401,
                                 challenge_headers)
            if not client.get("clientSecret"):
                raise OAuthError("invalid_client", "Client authentication failed: client has no registered secret",
                                 401, challenge_headers)
            if not same(sha256(secret), client["clientSecret"]):
                raise OAuthError("invalid_client", "Client authentication failed: invalid client_secret", 401,
                                 challenge_headers)
        return client

    @staticmethod
    def _basic(credentials: str, headers: tuple) -> tuple[str, str]:
        refused = OAuthError("invalid_client", "Client authentication failed: invalid Basic credentials", 401, headers)
        if not credentials or re.search(r"\s", credentials):
            raise refused
        try:
            decoded = base64.b64decode(credentials, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            raise refused from None
        if ":" not in decoded:
            raise refused
        name, _, secret = decoded.partition(":")
        if re.search(r"%(?![0-9A-Fa-f]{2})", name + secret):
            raise refused
        return unquote_plus(name), unquote_plus(secret)

    def _renew_registration(self, client: dict[str, Any]) -> None:
        """A registered client whose registration is half over is registered for 90 days more as it is used."""
        ends = client.get("registrationExpiresAt")
        now = int(self.clock())
        if ends is not None and ends - now <= REGISTRATION_SECONDS // 2:
            self.kv.put(f"client:{client['clientId']}", {**client, "registrationExpiresAt": now + REGISTRATION_SECONDS},
                        ttl=REGISTRATION_SECONDS)

    def _grant(self, account: str, grant_id: str) -> dict[str, Any] | None:
        return self.kv.get(f"account:{account}", f"grant:{grant_id}")

    def _save_grant(self, grant: dict[str, Any]) -> None:
        now = self.clock()
        self.kv.put(f"account:{grant['userId']}", grant, sk=f"grant:{grant['id']}",
                    until=max(grant.get("expiresAt", 0), now + 65))

    def _token_resource(self, site: Site, grant: dict[str, Any], resources: list[str] | None) -> str:
        held = resolve_resource(site, [grant["resource"]]) if grant.get("resource") else None
        if held is None:
            raise OAuthError("invalid_grant", "The authorization grant is bound to a resource this server no longer "
                                              "serves. Authorize again.")
        if resources is not None:
            asked = resolve_resource(site, resources)
            if asked is None:
                raise OAuthError("invalid_target",
                                 "The resource parameter must name exactly one configured protected resource")
            if asked != held:
                raise OAuthError("invalid_target", "The requested resource does not match the authorization grant")
        return held

    @staticmethod
    def _downscoped(grant: dict[str, Any], scope: str | None) -> list[str]:
        asked = [each for each in (scope or "").split(" ") if each]
        if not asked:
            return list(grant["scope"])
        kept = list(dict.fromkeys(each for each in asked if each in grant["scope"]))
        if not kept:
            raise OAuthError("invalid_scope", "None of the requested scopes were granted")
        return kept

    def _access(self, grant: dict[str, Any], audience: str, scope: list[str]) -> str:
        """A new access token of ``grant``, for ``audience`` and ``scope``: an hour."""
        token = f"{grant['userId']}:{grant['id']}:{random_string(32)}"
        now = int(self.clock())
        self.kv.put(f"account:{grant['userId']}", {"grantId": grant["id"], "clientId": grant["clientId"],
                                                   "createdAt": now, "expiresAt": now + ACCESS_SECONDS,
                                                   "audience": audience, "scope": scope},
                    ttl=ACCESS_SECONDS, sk=f"token:{grant['id']}:{sha256(token)}")
        return token

    def _exchange(self, site: Site, client: dict[str, Any], form: dict[str, str],
                  resources: list[str] | None) -> dict[str, Any]:
        code = form.get("code")
        if not code:
            raise OAuthError("invalid_request", "Authorization code is required")
        parts = code.split(":")
        if len(parts) != 3:
            raise OAuthError("invalid_grant", "Invalid authorization code format")
        grant = self._grant(parts[0], parts[1])
        if not grant:
            raise OAuthError("invalid_grant", "Grant not found or authorization code expired")
        if not self.live(grant["userId"]):
            raise OAuthError("invalid_grant", "The account no longer exists")
        if grant.get("authCodeId") != sha256(code):
            raise OAuthError("invalid_grant", "Invalid authorization code")
        if grant["clientId"] != client["clientId"]:
            raise OAuthError("invalid_grant", "Client ID mismatch")
        if not grant.get("codeLive"):
            self.revoke_grant(grant["userId"], grant["id"])
            raise OAuthError("invalid_grant", "Authorization code already used")
        pkce = bool(grant.get("codeChallenge"))
        redirect_uri = form.get("redirect_uri")
        if redirect_uri is None and not pkce:
            raise OAuthError("invalid_request", "redirect_uri is required when not using PKCE")
        if redirect_uri is not None:
            if not redirect_matches(redirect_uri, client["redirectUris"]):
                raise OAuthError("invalid_grant", "Invalid redirect URI")
            if redirect_uri != grant["redirectUri"]:
                raise OAuthError("invalid_grant", "redirect_uri does not match the authorization request")
        verifier = form.get("code_verifier")
        if not pkce and verifier is not None:
            raise OAuthError("invalid_request", "code_verifier provided for a flow that did not use PKCE")
        if pkce and verifier is None:
            raise OAuthError("invalid_request", "code_verifier is required for PKCE")
        if pkce and not same(challenge(verifier), grant["codeChallenge"]):
            raise OAuthError("invalid_grant", "Invalid PKCE code_verifier")
        resource = self._token_resource(site, grant, resources)
        scope = self._downscoped(grant, form.get("scope"))
        refresh = f"{grant['userId']}:{grant['id']}:{random_string(32)}"
        for name in ("codeChallenge", "codeChallengeMethod", "codeLive"):
            grant.pop(name, None)
        grant.update(refreshTokenId=sha256(refresh), expiresAt=int(self.clock()) + REFRESH_SECONDS)
        self._save_grant(grant)
        access = self._access(grant, resource, scope)
        return {"access_token": access, "token_type": "bearer", "expires_in": ACCESS_SECONDS, "scope": " ".join(scope),
                "resource": resource, "refresh_token": refresh}

    def _refresh(self, site: Site, client: dict[str, Any], form: dict[str, str],
                 resources: list[str] | None) -> dict[str, Any]:
        presented = form.get("refresh_token")
        if not presented:
            raise OAuthError("invalid_request", "Refresh token is required")
        parts = presented.split(":")
        if len(parts) != 3:
            raise OAuthError("invalid_grant", "Invalid token format")
        grant = self._grant(parts[0], parts[1])
        if not grant:
            raise OAuthError("invalid_grant", "Grant not found")
        if not self.live(grant["userId"]):
            raise OAuthError("invalid_grant", "The account no longer exists")
        digest = sha256(presented)
        if digest not in (grant.get("refreshTokenId"), grant.get("previousRefreshTokenId")):
            raise OAuthError("invalid_grant", "Invalid refresh token")
        if grant["clientId"] != client["clientId"]:
            raise OAuthError("invalid_grant", "Client ID mismatch")
        now = int(self.clock())
        if grant.get("expiresAt", 0) - now < 60:
            raise OAuthError("invalid_grant", "Refresh token has expired")
        resource = self._token_resource(site, grant, resources)
        scope = self._downscoped(grant, form.get("scope"))
        refresh = f"{grant['userId']}:{grant['id']}:{random_string(32)}"
        grant.update(previousRefreshTokenId=digest, refreshTokenId=sha256(refresh), expiresAt=now + REFRESH_SECONDS)
        self._save_grant(grant)
        access = self._access(grant, resource, scope)
        return {"access_token": access, "token_type": "bearer",
                "expires_in": min(ACCESS_SECONDS, grant["expiresAt"] - now), "refresh_token": refresh,
                "scope": " ".join(scope), "resource": resource}

    def _revoke(self, client: dict[str, Any], token: str, hint: str | None) -> None:
        """RFC 7009: the access token, or the refresh token's whole grant, where it is this client's; else nothing."""
        parts = token.split(":")
        if len(parts) != 3:
            return
        account, grant_id = parts[0], parts[1]

        def access() -> bool:
            key = f"token:{grant_id}:{sha256(token)}"
            found = self.kv.get(f"account:{account}", key)
            if found and found.get("clientId") == client["clientId"]:
                self.kv.delete(f"account:{account}", key)
                return True
            return False

        def refresh() -> bool:
            grant = self._grant(account, grant_id)
            if grant and sha256(token) in (grant.get("refreshTokenId"), grant.get("previousRefreshTokenId")) and \
                    grant["clientId"] == client["clientId"]:
                self.revoke_grant(account, grant_id)
                return True
            return False

        for each in ((refresh, access) if hint == "refresh_token" else (access, refresh)):
            if each():
                return

    # --- grants and tokens ---------------------------------------------------------------------------------------

    def issue(self, site: Site, client_id: str, account: str, scope: list[str], resource: str,
              metadata: dict[str, Any]) -> dict[str, Any]:
        """A new grant of ``client_id`` for ``account``, and its first pair, as the code grant answers them: what the
        device flow gives a computer once its person allowed it (each computer keeps a grant of its own)."""
        asked = {"clientId": client_id, "redirectUri": site.cli_redirect(), "resource": resource, "state": ""}
        verifier = random_string(43)
        asked.update(codeChallenge=challenge(verifier), codeChallengeMethod="S256")
        location = self.complete(site, asked, account, scope, metadata=metadata, revoke_others=False)
        code = dict(parse_qsl(urlsplit(location).query))["code"]
        client = self.client(site, client_id)
        return self._exchange(site, client, {"code": code, "code_verifier": verifier}, None)

    def validate(self, site: Site, resource: str, token: str) -> dict[str, Any] | None:
        """What an access token for ``resource`` carries (``account``, ``scope``, ``clientId``, ``expiresAt``); None
        for one that is unknown, expired, or another resource's."""
        parts = token.split(":")
        if len(parts) != 3:
            return None
        found = self.kv.get(f"account:{parts[0]}", f"token:{parts[1]}:{sha256(token)}")
        if not found or found["expiresAt"] < self.clock() or not _same_resource(found["audience"], resource):
            return None
        return {"account": parts[0], "scope": list(found["scope"]), "clientId": found["clientId"],
                "expiresAt": found["expiresAt"]}

    def revoke_grant(self, account: str, grant_id: str) -> None:
        """Ends a grant and every access token of it."""
        for sk, _token in self.kv.under(f"account:{account}", f"token:{grant_id}:"):
            self.kv.delete(f"account:{account}", sk)
        self.kv.delete(f"account:{account}", f"grant:{grant_id}")

    def grants(self, account: str) -> list[dict[str, Any]]:
        """The account's grants: each computer and app that acts for it."""
        return [grant for _sk, grant in self.kv.under(f"account:{account}", "grant:")]
