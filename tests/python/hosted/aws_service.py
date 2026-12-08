"""The hosted service's function (apps/hosted/aws/service) over the stand-ins for S3 and DynamoDB (``aws_fakes``),
called as its HTTP API calls it: one event in, one answer out. The standard library and cad alone."""

from __future__ import annotations

import base64
import json
from typing import Any
from urllib.parse import urlencode

from tests.python.support.paths import add_repo_path

SERVICE = add_repo_path("apps", "hosted", "aws", "service")

from cad_fun.app import Facts, HostedApp  # noqa: E402
from cad_fun.function import answer  # noqa: E402
from cad_fun.storage import Store, Tables  # noqa: E402
from cad_fun.who import Tokens  # noqa: E402

from tests.python.hosted.aws_fakes import FakeDynamoDB, FakeS3  # noqa: E402

TABLES = Tables(accounts="t-accounts", documents="t-documents", feed="t-feed", tokens="t-tokens")
BUCKET = "t-bucket"
FACTS = Facts(instance="0123456789abcdef", identity="ab" * 32, release="0.0.0-test")


class Clock:
    """A clock a test moves: each read a millisecond on."""

    def __init__(self, now: float = 1_800_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        self.now += 0.001
        return self.now


class Service:
    """The function's route table and store over fresh stand-ins, and a token for each account a test names."""

    def __init__(self) -> None:
        self.s3 = FakeS3()
        self.dynamodb = FakeDynamoDB({"accounts": TABLES.accounts, "documents": TABLES.documents,
                                      "feed": TABLES.feed, "tokens": TABLES.tokens})
        self.clock = Clock()
        self.store = Store(self.s3, self.dynamodb, BUCKET, TABLES, clock=self.clock)
        self.tokens = Tokens(self.dynamodb, TABLES.tokens, clock=self.clock)
        self.app = HostedApp(self.store, self.tokens, FACTS)

    def token(self, account: str) -> str:
        token = f"cad_test_{account}"
        self.tokens.issue(account, token)
        return token

    def document(self, account: str, files: dict[str, bytes], **options: Any) -> dict[str, Any]:
        """A document of ``account`` committed through the store: its files' bytes sent, then the version."""
        shas = [(name, self.store.put_blob(account, data)) for name, data in files.items()]
        return self.store.commit(account, shas, **options)

    def call(self, method: str, path: str, *, token: str | None = None, query: dict[str, str] | None = None,
             headers: dict[str, str] | None = None, body: bytes | None = None, cookies: list[str] | None = None,
             host: str = "d123.cloudfront.example") -> dict[str, Any]:
        """The function's answer to a request of its URL, as CloudFront forwards one (its host in
        ``x-forwarded-host``)."""
        sent = {"x-forwarded-host": host, "host": "abc.execute-api.us-east-2.amazonaws.com", **(headers or {})}
        if token is not None:
            sent["authorization"] = f"Bearer {token}"
        event = {"version": "2.0", "rawPath": path, "rawQueryString": urlencode(query or {}), "headers": sent,
                 "requestContext": {"http": {"method": method, "path": path}}, "isBase64Encoded": body is not None,
                 "body": base64.b64encode(body).decode() if body is not None else None}
        if cookies:
            event["cookies"] = cookies
        return answer(self.app, event)


def payload(answered: dict[str, Any]) -> Any:
    """An answer's JSON."""
    assert answered["headers"]["content-type"].startswith("application/json"), answered["headers"]
    return json.loads(answered["body"])
