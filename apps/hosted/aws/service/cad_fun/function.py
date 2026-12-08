"""The API function: an HTTP API's request (payload 2.0) as the local service's ``Request``, the route table's
answer (``app.HostedApp``) back as the function's.

The request's target is read as the local service reads one (``url_norm``: its path and query), its headers as they
came (the HTTP API gives the cookies apart: they are joined into one ``cookie`` header again). The answer is what
the route table wrote through the local ``Response`` into a ``Captured`` handler: its status, its headers, its body
(text where it is JSON or HTML, else base64), and each cookie it sets apart (``cookies``), as payload 2.0 takes
several.

The deployment is the environment's (the stack sets it): ``BUCKET``; ``ACCOUNTS_TABLE``, ``DOCUMENTS_TABLE``,
``FEED_TABLE``, ``TOKENS_TABLE``; ``CODE_DIGEST``, the SHA-256 of this function's package, which the service's
facts name it by. Its clients and route table are made once an instance, as it starts (``app_of_environment``).
"""

from __future__ import annotations

import base64
import os
from typing import Any

from cad import __version__
from cad._viewer.response import Captured, Request, Response
from cad._viewer.url_norm import request_pathname, request_query

from .app import Facts, HostedApp
from .storage import Store, Tables
from .who import Tokens

__all__ = ["answer", "app_of_environment", "handler", "request_of"]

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


def request_of(event: dict[str, Any]) -> Request:
    """An HTTP API's request (payload 2.0) as the local service's ``Request``."""
    target = event.get("rawPath") or "/"
    if event.get("rawQueryString"):
        target += "?" + event["rawQueryString"]
    headers = {str(name).lower(): str(value) for name, value in (event.get("headers") or {}).items()}
    if event.get("cookies"):
        headers["cookie"] = "; ".join(event["cookies"])
    body = event.get("body") or ""
    data = base64.b64decode(body) if event.get("isBase64Encoded") else body.encode("utf-8")
    method = ((event.get("requestContext") or {}).get("http") or {}).get("method") or "GET"
    return Request(raw_method=method.upper(), path=request_pathname(target), query=request_query(target),
                   headers=headers, read_body=lambda: data)


def answer(app: HostedApp, event: dict[str, Any]) -> dict[str, Any]:
    """The route table's answer to ``event``, as the function's."""
    request = request_of(event)
    captured = _Held()
    app.handle(request, Response(captured, head_only=request.is_head))
    body = captured.wfile.getvalue()
    headers = dict(captured.headers)
    headers.pop("date", None)  # the HTTP API's own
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
    tables = Tables(environ["ACCOUNTS_TABLE"], environ["DOCUMENTS_TABLE"], environ["FEED_TABLE"], environ["TOKENS_TABLE"])
    digest = environ.get("CODE_DIGEST") or "0" * 64
    return HostedApp(Store(s3, dynamodb, environ["BUCKET"], tables), Tokens(dynamodb, tables.tokens),
                     Facts(instance=digest[:16], identity=digest, release=__version__))


_APP: HostedApp | None = None


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """The function's entry: one request of its HTTP API."""
    global _APP
    if _APP is None:
        _APP = app_of_environment()
    return answer(_APP, event)


if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
    _APP = app_of_environment()  # made as the instance starts, before its first request
