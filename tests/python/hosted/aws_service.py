"""The hosted service's function (apps/hosted/service) over the stand-ins for its clients (``aws_fakes``), called
as its HTTP API calls it: one event in, one answer out. The standard library and cad alone."""

from __future__ import annotations

import base64
import json
from dataclasses import replace
from typing import Any
from urllib.parse import urlencode

from tests.python.support.paths import add_repo_path

SERVICE = add_repo_path("apps", "hosted", "service")

from cad_fun.app import Facts, HostedApp  # noqa: E402
from cad_fun.auth.accounts import Identity  # noqa: E402
from cad_fun.auth.routes import Auth  # noqa: E402
from cad_fun.auth.settings import SesMailer, origins_of, secrets_of, settings_of  # noqa: E402
from cad_fun.auth.store import AuthTables, Table  # noqa: E402
from cad_fun.function import answer, deletion_of, notifier  # noqa: E402
from cad_fun.limits import Limits  # noqa: E402
from cad_fun.moderation import Moderation  # noqa: E402
from cad_fun.reports import Reports  # noqa: E402
from cad_fun.storage import Store, Tables  # noqa: E402
from cad_fun.sweeper import Names, Sweeper  # noqa: E402
from cad_fun.views import Views  # noqa: E402

from tests.python.hosted.aws_fakes import (  # noqa: E402
    FakeDynamoDB, FakeHttp, FakeLambda, FakeS3, FakeSes, FakeSns, FakeSockets, FakeSsm)

TABLES = Tables(accounts="t-accounts", documents="t-documents", feed="t-feed", tokens="t-tokens")
AUTH = AuthTables(identities="t-identities", sessions="t-sessions", codes="t-codes", oauth="t-oauth")
VIEWS = "t-views"
CONNECTIONS = "t-connections"
MODERATION = "t-moderation"
TOPIC = "arn:aws:sns:us-east-2:000000000000:t-reports"
SWEEPER = "t-sweeper"
HOST = "d123.cloudfront.example"
ORIGIN = f"https://{HOST}"
SECRETS = "/cad-fun/test/"
# The stage's origin secret, which CloudFront adds to every request it forwards.
VOUCH = "origin-secret-of-the-test-stage"
BUCKET = "t-bucket"
FACTS = Facts(instance="0123456789abcdef", identity="ab" * 32, release="0.0.0-test")


class Clock:
    """A clock a test moves: each read a millisecond on."""

    def __init__(self, now: float = 1_800_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        self.now += 0.001
        return self.now


#: The stage's own API a person's feedback goes to, as the stack's ``API_URL`` names it: an address nothing answers at
#: (a test that sends one gives its own receiver).
FEEDBACK_API = "http://127.0.0.1:9/v1"


class Service:
    """The function's route table, sign-in, store, moderation and limits over fresh stand-ins (``secrets``: SSM's parameters under the
    stage's path, by name; ``origin``: the stack's ``ORIGIN``; ``api``: its ``API_URL``, "" for a stage with none), and a token for each account a test names. Its
    sweeper (``sweeper``) is called as the stack calls it: by a deletion, without waiting (``functions``, which
    ``sweeps`` runs), and by its schedule (``scheduled``)."""

    def __init__(self, *, secrets: dict[str, str] | None = None, origin: str = "", mail: bool = True,
                 ssm: FakeSsm | None = None, work: Any = None, api: str = FEEDBACK_API) -> None:
        self.clock = Clock()
        self.s3 = FakeS3(self.clock)
        self.dynamodb = FakeDynamoDB({"accounts": TABLES.accounts, "documents": TABLES.documents,
                                      "feed": TABLES.feed, "tokens": TABLES.tokens, "identities": AUTH.identities,
                                      "sessions": AUTH.sessions, "codes": AUTH.codes, "oauth": AUTH.oauth,
                                      "views": VIEWS, "connections": CONNECTIONS, "moderation": MODERATION})
        given = {"origin-secret": VOUCH, **(secrets or {})}
        self.ssm = ssm or FakeSsm({SECRETS + name: value for name, value in given.items()})
        self.ses = FakeSes()
        self.http = FakeHttp()
        self.slept: list[float] = []
        # The store holds every share to the moderation table's takedowns itself, as each function's does.
        self.store = Store(self.s3, self.dynamodb, BUCKET, replace(TABLES, moderation=MODERATION), clock=self.clock,
                           sleep=self.sleep)
        held = []

        def settings():
            if not held:
                held.append(settings_of(secrets_of(self.ssm, SECRETS)))
            return held[0]

        self.auth = Auth(dynamodb=self.dynamodb, tables=TABLES, auth=AUTH, store=self.store, settings=settings,
                         mailer=SesMailer(self.ses, "login@cad.example") if mail else None, http=self.http,
                         origins=origins_of({"ORIGIN": origin}), clock=self.clock)
        self.views = Views(self.dynamodb, VIEWS, clock=self.clock)
        # Moderation: its table, the store's shares held to it, the limits and the report form, told by a topic.
        self.moderation = Moderation(self.dynamodb, MODERATION, self.store, clock=self.clock)
        self.limits = Limits(Table(self.dynamodb, AUTH.codes), self.clock)
        self.sns = FakeSns()
        self.reports = Reports(self.moderation, self.store.site_file, self.limits, notifier(self.sns, TOPIC), "test")
        # ``work``: the task mechanism, or what makes it over this service's store (``aws_tasks.TaskService``).
        self.app = HostedApp(self.store, self.auth, FACTS, auth=self.auth, views=self.views,
                             work=work(self.store) if callable(work) else work, limits=self.limits, reports=self.reports,
                             api=api)
        self.functions = FakeLambda()
        self.auth.start_deletion = deletion_of(self.functions, SWEEPER)
        self.sockets = FakeSockets()
        self.sweeper = Sweeper(self.store, Names(AUTH.identities, AUTH.sessions, AUTH.oauth, VIEWS, CONNECTIONS),
                               sockets=self.sockets, again=lambda event: self.functions.invoke(
                                   FunctionName=SWEEPER, InvocationType="Event", Payload=json.dumps(event).encode()))

    def sleep(self, seconds: float) -> None:
        """The store's pause: the clock moved on by it."""
        self.slept.append(seconds)
        self.clock.now += seconds

    def sweeps(self, seconds: float = 300.0) -> list[dict]:
        """Each call of the sweeper a deletion asked for, run in turn (each given ``seconds``), with those it asks
        for itself: what each said."""
        said = []
        while self.functions.invoked:
            name, event = self.functions.invoked.pop(0)
            assert name == SWEEPER, name
            said.append(self.sweeper.run(event, self.clock() + seconds))
        return said

    def scheduled(self, seconds: float = 300.0) -> dict:
        """The sweeper's scheduled call: what it said of each account."""
        return self.sweeper.run({"source": "aws.events"}, self.clock() + seconds)

    def account(self, name: str, email: str | None = None) -> str:
        """The account a GitHub identity named ``name`` signs in to (made the first time)."""
        return self.auth.accounts.sign_in(Identity("github", f"id-{name}", email or f"{name}@example.com", name))

    def token(self, account: str, scopes: list[str] | None = None) -> str:
        """A personal token of ``account`` (``cad:read`` and ``cad:build`` unless ``scopes`` says)."""
        given = {"name": f"test {account}", "days": None, **({"scopes": scopes} if scopes is not None else {})}
        return self.auth.tokens.make(account, given)["token"]

    def session(self, account: str) -> str:
        """The session cookie of a browser signed in to ``account`` (``cad_session=<token>``)."""
        return f"cad_session={self.auth.sessions.start(account)}"

    def document(self, account: str, files: dict[str, bytes], **options: Any) -> dict[str, Any]:
        """A document of ``account`` committed through the store: its files' bytes sent, then the version."""
        shas = [(name, self.store.put_blob(account, data)) for name, data in files.items()]
        return self.store.commit(account, shas, **options)

    def call(self, method: str, path: str, *, token: str | None = None, query: dict[str, str] | None = None,
             headers: dict[str, str] | None = None, body: bytes | None = None, cookies: list[str] | None = None,
             host: str = HOST, viewer: str = "203.0.113.7", direct: bool = False) -> dict[str, Any]:
        """The function's answer to a request of its URL, as CloudFront forwards one (its host in
        ``x-forwarded-host``, the viewer's address in ``x-viewer-address``, the origin secret beside it), or with
        ``direct`` as a caller of the HTTP API's own address sends it, naming ``viewer`` itself."""
        sent = {"x-forwarded-host": host, "host": "abc.execute-api.us-east-2.amazonaws.com",
                "x-viewer-address": viewer, **({} if direct else {"x-cad-origin-secret": VOUCH}), **(headers or {})}
        if token is not None:
            sent["authorization"] = f"Bearer {token}"
        event = {"version": "2.0", "rawPath": path, "rawQueryString": urlencode(query or {}), "headers": sent,
                 "requestContext": {"http": {"method": method, "path": path, "sourceIp": "198.51.100.1"}},
                 "isBase64Encoded": body is not None,
                 "body": base64.b64encode(body).decode() if body is not None else None}
        if cookies:
            event["cookies"] = cookies
        return answer(self.app, event)


def payload(answered: dict[str, Any]) -> Any:
    """An answer's JSON."""
    assert answered["headers"]["content-type"].startswith("application/json"), answered["headers"]
    return json.loads(answered["body"])


def cookies(answered: dict[str, Any]) -> dict[str, str]:
    """The cookies an answer sets, by name: each one's whole line."""
    return {line.split("=", 1)[0]: line for line in answered.get("cookies", [])}
