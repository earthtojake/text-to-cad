"""The API function: an HTTP API's request (payload 2.0) as the local service's ``Request``, the route table's
answer (``app.HostedApp``) back as the function's.

The request's target is read as the local service reads one (``url_norm``: its path and query), its headers as they
came (the HTTP API gives the cookies apart: they are joined into one ``cookie`` header again). The answer is what
the route table wrote through the local ``Response`` into a ``Captured`` handler: its status, its headers, its body
(text where it is JSON or HTML, else base64), and each cookie it sets apart (``cookies``), as payload 2.0 takes
several.

**Only through CloudFront.** A request that does not carry the stage's origin secret (``x-cad-origin-secret``, which
CloudFront adds to every request it forwards) did not come through CloudFront: one of the HTTP API's own
``execute-api`` address. It is refused, ``403``, on every route (``through_cloudfront``), as the event socket refuses
such a handshake: the limits by address, the cache's rules, the one canonical address and the host a link names
(``x-forwarded-host``, which CloudFront's function sets) are all CloudFront's. The secret is read with sign-in's (SSM);
where it cannot be, the request is answered ``503``. A stage that keeps none (a test's stand-in) refuses nothing,
except ``production`` (``STAGE``), which answers ``503`` to everything without it: a parameter deleted, or a stack made
by hand, never runs open.

**What the static site has no file for.** CloudFront asks the bucket for every path that is not the function's own,
and where the bucket has none it asks this function instead, the path under ``/site-missing`` (the distribution's
origin group and its ``missing`` origin, ``template.yaml``). ``site_missing`` answers it from the site's own files:
the redirect the site names for the path (``redirects.json``, the docs site's: a page that moved, a Shop link out), the
same address with no trailing slash or ``.html`` where it was asked with one, else the site's page for nothing
(``404.html``), 404. No session is read and nothing is counted: it is the site's, anyone's.

The caller's address is the HTTP API's (``requestContext.http.sourceIp``), given as ``x-cad-source-ip`` in place of
any header of that name the request carried; through CloudFront it is CloudFront's, and CloudFront's function gives
the viewer's as ``x-viewer-address`` (``auth.basics.client_address``), taken only beside the origin secret. The
secret itself goes no further than these checks. A session that was due its renewal is renewed
with the answer, its cookie added to the answer's (``HostedApp.renewal``).

The deployment is the environment's (the stack sets it): ``BUCKET``; ``ACCOUNTS_TABLE``, ``DOCUMENTS_TABLE``,
``FEED_TABLE``, ``TOKENS_TABLE``; sign-in's ``IDENTITIES_TABLE``, ``SESSIONS_TABLE``, ``CODES_TABLE``, ``OAUTH_TABLE``;
the MCP server's ``VIEWS_TABLE`` (``mcp.py``: without it, ``/mcp`` answers 501); the sweeper's ``SWEEPER_FUNCTION``
(``sweeper.py``: an account's deletion is handed to it, without waiting for it; without it, its schedule finds the
account queued) and ``SWEEP_GRACE_SECONDS`` (``storage.SWEEP_GRACE`` where it is not set); ``ORIGIN`` and ``MCP_ORIGIN``
(empty, the request's own), ``SECRETS_PATH`` (the SSM path its secrets are under, read once an instance at their first
need) and ``MAIL_FROM`` (empty, no mail is sent); ``CODE_DIGEST``, the SHA-256 of this function's package, which the
service's facts name it by; the moderation table, ``MODERATION_TABLE`` (``moderation.py``: without it, no report is
taken and no share is held to a takedown), the topic a report is told to the operator by, ``REPORTS_TOPIC``
(``reports.py``: without it, none is told), the ``STAGE`` the notice names, and ``API_URL``, the base of the
stage's own API a person's feedback is sent to (the stack's ``ApiUrl``; empty, the service offers no feedback). Every caller is held to the limits
(``limits.py``), counted in the codes table, its waits for a task's end by the function's reserved concurrency,
``API_CONCURRENCY`` (the stack's ``ApiConcurrency``; 0 or unset, none reserved). Its clients and route table are made
once an instance, as it starts (``app_of_environment``). The task mechanism (``tasks.of_environment``: ``TASKS_TABLE``,
``BUILD_FUNCTION`` and ``READ_FUNCTION``, which the stack sets where it has the CAD functions) is given where it is:
without it ``/api/tasks`` answers 501 and the MCP server lists no CAD tool.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import sys
import time
import traceback
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from cad import __version__
from cad.hosted import Captured, Request, Response, request_pathname, request_query

from . import tasks
from .app import Facts, HostedApp
from .auth.routes import Auth
from .auth.settings import Fetcher, Settings, SesMailer, origins_of, secret_of, secrets_of, settings_of
from .auth.store import AuthTables, Table
from .limits import Limits
from .moderation import Moderation
from .reports import Reports
from .storage import SWEEP_GRACE, Store, tables_of_environment
from .views import Views

__all__ = ["ORIGIN_SECRET", "SITE_MISSING", "answer", "app_of_environment", "deletion_of", "handler", "notifier",
           "refused_direct", "request_of", "site_missing", "through_cloudfront"]

# The header CloudFront adds to every request it forwards, the stage's origin secret its value.
ORIGIN_SECRET = "x-cad-origin-secret"

# Answers sent as text: the rest are bytes, sent as base64.
_TEXT = ("application/json", "text/")


class _Held(Captured):
    """A ``Captured`` that keeps every ``set-cookie`` it is given, apart, where one header name holds one value."""

    def __init__(self) -> None:
        super().__init__()
        self.cookies: list[str] = []

    def send_header(self, name: str, value: str) -> None:
        if name.lower() == "set-cookie":
            self.cookies.append(value)
        else:
            super().send_header(name, value)


def _vouched(presented: str | None, secret: Callable[[], str | None] | None) -> bool:
    """Whether ``presented`` is the origin secret: never where there is none, or it cannot be read."""
    if not presented or secret is None:
        return False
    try:
        held = secret()
    except Exception:  # noqa: BLE001 -- logged whole; no viewer's address is taken
        traceback.print_exc(file=sys.stderr)
        return False
    return bool(held) and hmac.compare_digest(presented.encode(), held.encode())


# The stage that never answers without its origin secret: a parameter deleted, or a stack made by hand, fails closed.
SECRET_REQUIRED = "production"


def through_cloudfront(headers: Any, secret: Callable[[], str | None] | None, stage: str | None = None) -> bool:
    """Whether a request whose headers are ``headers`` came through CloudFront: it carries the stage's origin secret
    (``secret()``), or the stage keeps none (any stage but production: ``stage``, the function's ``STAGE`` where not
    given). Raises what reading the secret raises, and, for production keeping none, that it keeps none."""
    held = secret() if secret is not None else None
    if not held:
        if (stage if stage is not None else os.environ.get("STAGE", "")) == SECRET_REQUIRED:
            raise LookupError(f"the {SECRET_REQUIRED} stage has no origin secret: nothing is answered without it")
        return True
    presented = next((str(value) for name, value in (headers or {}).items() if str(name).lower() == ORIGIN_SECRET), "")
    return bool(presented) and hmac.compare_digest(presented.encode(), held.encode())


def refused_direct(origin: str | None) -> dict[str, Any]:
    """The answer to a request that did not come through CloudFront (``through_cloudfront``), or whose origin secret
    could not be read (``origin`` None: 503)."""
    if origin is None:
        status, said = 503, {"error": "the service could not check where this request came from",
                             "hint": "send it again in a moment"}
    else:
        status, said = 403, {"error": "this address is not the service's: it answers only at its own address",
                             "hint": f"ask {origin}" if origin else "ask the service at its own address"}
    return {"statusCode": status, "headers": {"content-type": "application/json; charset=utf-8",
                                              "cache-control": "no-store", "x-robots-tag": "noindex"},
            "body": json.dumps(said), "isBase64Encoded": False}


def request_of(event: dict[str, Any], origin_secret: Callable[[], str | None] | None = None) -> Request:
    """An HTTP API's request (payload 2.0) as the local service's ``Request``: its ``x-viewer-address`` kept only
    where it carries the origin secret (``origin_secret()``, the stage's), which is taken off it either way."""
    target = event.get("rawPath") or "/"
    if event.get("rawQueryString"):
        target += "?" + event["rawQueryString"]
    headers = {str(name).lower(): str(value) for name, value in (event.get("headers") or {}).items()}
    if event.get("cookies"):
        headers["cookie"] = "; ".join(event["cookies"])
    body = event.get("body") or ""
    data = base64.b64decode(body) if event.get("isBase64Encoded") else body.encode("utf-8")
    http = (event.get("requestContext") or {}).get("http") or {}
    presented = headers.pop(ORIGIN_SECRET, None)
    if "x-viewer-address" in headers and not _vouched(presented, origin_secret):
        del headers["x-viewer-address"]
    headers.pop("x-cad-source-ip", None)
    if http.get("sourceIp"):
        headers["x-cad-source-ip"] = str(http["sourceIp"])
    method = http.get("method") or "GET"
    return Request(raw_method=method.upper(), path=request_pathname(target), query=request_query(target),
                   headers=headers, read_body=lambda: data)


# The path CloudFront asks this function under for what the static site has no file for (the module).
SITE_MISSING = "/site-missing"
# The site's files an answer is made from, kept this long by an instance: a deploy's are read within the minute.
_SITE_KEPT_SECONDS = 60.0
_site_kept: dict[str, tuple[float, bytes | None]] = {}
_SITE_HEADERS = {"x-content-type-options": "nosniff"}


def _site_read(site_file: Callable[[str], bytes | None], name: str) -> bytes | None:
    kept = _site_kept.get(name)
    if kept is None or time.monotonic() - kept[0] > _SITE_KEPT_SECONDS:
        kept = _site_kept[name] = (time.monotonic(), site_file(name))
    return kept[1]


def site_missing(path: str, site_file: Callable[[str], bytes | None]) -> dict[str, Any]:
    """The answer for ``path``, one the static site has no file for (the module): its redirect, as the site lists
    it or as an address written with a trailing slash or ``.html`` has one, else the site's page for nothing, 404.
    A redirect is always to a path of this origin or to an address the site's own list names."""
    def moved(status: int, location: str) -> dict[str, Any]:
        return {"statusCode": status, "headers": {**_SITE_HEADERS, "location": location,
                                                  "cache-control": "public, max-age=300"},
                "body": "", "isBase64Encoded": False}

    try:
        listed = json.loads(_site_read(site_file, "redirects.json") or b"[]")
    except ValueError:
        listed = []
    for each in listed if isinstance(listed, list) else []:
        if isinstance(each, dict) and each.get("source") == path and isinstance(each.get("destination"), str):
            return moved(each.get("status") if each.get("status") in (301, 302, 307, 308) else 307, each["destination"])
    plain = path.rstrip("/")
    plain = plain[:-len(".html")] if plain.endswith(".html") else plain
    if plain != path and plain.strip("/"):
        # One leading slash: never an address of another host (``//host``).
        return moved(308, "/" + quote(plain.lstrip("/"), safe="/%-._~"))
    page = _site_read(site_file, "404.html")
    headers = {**_SITE_HEADERS, "cache-control": "public, max-age=60",
               "content-type": "text/html; charset=utf-8" if page else "text/plain; charset=utf-8"}
    return {"statusCode": 404, "headers": headers, "body": (page or b"Not found\n").decode("utf-8"),
            "isBase64Encoded": False}


def answer(app: HostedApp, event: dict[str, Any]) -> dict[str, Any]:
    """The route table's answer to ``event``, as the function's: refused where it did not come through CloudFront;
    what the static site has no file for answered from the site (``site_missing``)."""
    secret = app.auth.origin_secret if app.auth is not None else None
    try:
        through = through_cloudfront(event.get("headers"), secret)
    except Exception:  # noqa: BLE001 -- logged whole; nothing is answered that the secret was to gate
        traceback.print_exc(file=sys.stderr)
        return refused_direct(None)
    if not through:
        return refused_direct(app.auth.origin if app.auth is not None else "")
    asked = event.get("rawPath") or "/"
    if asked == SITE_MISSING or asked.startswith(SITE_MISSING + "/"):
        return site_missing(asked[len(SITE_MISSING):] or "/", app.store.site_file)
    request = request_of(event, secret)
    captured = _Held()
    app.handle(request, Response(captured, head_only=request.is_head))
    body = captured.wfile.getvalue()
    headers = dict(captured.headers)
    headers.pop("date", None)  # the HTTP API's own
    renewed = app.renewal(request, headers, captured.cookies)
    if renewed:
        captured.cookies.append(renewed)
    answered: dict[str, Any] = {"statusCode": captured.status, "headers": headers}
    if captured.cookies:
        answered["cookies"] = captured.cookies
    if headers.get("content-type", "").startswith(_TEXT):
        return {**answered, "body": body.decode("utf-8"), "isBase64Encoded": False}
    return {**answered, "body": base64.b64encode(body).decode("ascii"), "isBase64Encoded": True}


def app_of_environment(environ=os.environ) -> HostedApp:
    """The route table over the stack's bucket and tables, with boto3's clients, as the environment names them."""
    import boto3
    from botocore.config import Config

    region = environ.get("AWS_REGION")
    s3 = boto3.client("s3", region_name=region,
                      config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    dynamodb = boto3.client("dynamodb", region_name=region)
    tables = tables_of_environment(environ)
    store = Store(s3, dynamodb, environ["BUCKET"], tables,
                  grace=float(environ.get("SWEEP_GRACE_SECONDS") or SWEEP_GRACE))
    sender = environ.get("MAIL_FROM", "")
    auth = Auth(dynamodb=dynamodb, tables=tables, store=store,
                auth=AuthTables(environ["IDENTITIES_TABLE"], environ["SESSIONS_TABLE"], environ["CODES_TABLE"],
                                environ["OAUTH_TABLE"]),
                settings=_settings(environ, lambda: boto3.client("ssm", region_name=region)),
                mailer=SesMailer(boto3.client("sesv2", region_name=region), sender) if sender else None,
                http=Fetcher(), origins=origins_of(environ))
    if environ.get("SWEEPER_FUNCTION"):
        auth.start_deletion = deletion_of(boto3.client("lambda", region_name=region), environ["SWEEPER_FUNCTION"])
    digest = environ.get("CODE_DIGEST") or "0" * 64
    views = Views(dynamodb, environ["VIEWS_TABLE"]) if environ.get("VIEWS_TABLE") else None
    limits = Limits(Table(dynamodb, environ["CODES_TABLE"]),
                    concurrency=int(environ.get("API_CONCURRENCY") or 0))
    reports = None
    if environ.get("MODERATION_TABLE"):
        moderation = Moderation(dynamodb, environ["MODERATION_TABLE"], store)
        topic = environ.get("REPORTS_TOPIC")
        notify = notifier(boto3.client("sns", region_name=region), topic) if topic else None
        reports = Reports(moderation, store.site_file, limits, notify, environ.get("STAGE", ""),
                          origins_of(environ)[0])
    return HostedApp(store, auth, Facts(instance=digest[:16], identity=digest, release=__version__), auth=auth,
                     views=views, work=tasks.of_environment(store, environ), limits=limits,
                     reports=reports, api=environ.get("API_URL", ""))


def notifier(sns: Any, topic: str) -> Callable[[str, str], None]:
    """What tells the operator of a report: a message to the topic ``topic``, which mails whoever it names."""

    def notify(subject: str, text: str) -> None:
        sns.publish(TopicArn=topic, Subject=subject, Message=text)

    return notify


def deletion_of(function: Any, name: str) -> Callable[[str], None]:
    """What starts an account's deletion: the sweeper function ``name`` called with it, without waiting for it."""

    def start(account: str) -> None:
        function.invoke(FunctionName=name, InvocationType="Event",
                        Payload=json.dumps({"delete": account}).encode("utf-8"))

    return start


def _settings(environ, ssm_of):
    """Sign-in's settings, its secrets read from SSM once, at their first need: those under ``SECRETS_PATH``; else
    (the events function, which signs no one in) the origin secret alone, ``ORIGIN_SECRET_PARAMETER``; else none."""
    held: list[Settings] = []  # an instance answers one request at a time

    def settings() -> Settings:
        if not held:
            path, origin_secret = environ.get("SECRETS_PATH", ""), environ.get("ORIGIN_SECRET_PARAMETER", "")
            if path:
                held.append(settings_of(secrets_of(ssm_of(), path)))
            else:
                held.append(Settings(origin_secret=(secret_of(ssm_of(), origin_secret) or None) if origin_secret
                                     else None))
        return held[0]

    return settings


_APP: HostedApp | None = None


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """The function's entry: one request of its HTTP API."""
    global _APP
    if _APP is None:
        _APP = app_of_environment()
    return answer(_APP, event)


if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
    _APP = app_of_environment()  # made as the instance starts, before its first request
