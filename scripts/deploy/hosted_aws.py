#!/usr/bin/env python3
"""Package and deploy a stage of the hosted service on AWS (apps/hosted/aws), and the operator's few commands on it.

    scripts/deploy/hosted_aws.py package [--out DIR]
    scripts/deploy/hosted_aws.py deploy --stage S [--origin URL] [--mail-from ADDRESS] [--sweep-grace SECONDS]
                                        [--reports-to ADDRESS]
    scripts/deploy/hosted_aws.py secrets --stage S [--new-code-key]
    scripts/deploy/hosted_aws.py token --stage S --email EMAIL --out FILE [--read-only]
    scripts/deploy/hosted_aws.py session --stage S --email EMAIL --out FILE
    scripts/deploy/hosted_aws.py end --stage S --file FILE
    scripts/deploy/hosted_aws.py site --stage S [--origin URL] [--viewer DIR] [--app DIR]
    scripts/deploy/hosted_aws.py seed --stage S --account ACCOUNT [--document ID] FILE...
    scripts/deploy/hosted_aws.py delete --stage S
    scripts/deploy/hosted_aws.py reports --stage S [--show ID] [--most N]
    scripts/deploy/hosted_aws.py takedown --stage S --document ID|LINK --reason REASON [--report ID]
    scripts/deploy/hosted_aws.py restore --stage S --document ID|LINK
    scripts/deploy/hosted_aws.py suspend --stage S --account ID --reason LINE
    scripts/deploy/hosted_aws.py unsuspend --stage S --account ID
    scripts/deploy/hosted_aws.py actions --stage S [--most N]

``package`` builds the API function's package: the service (``apps/hosted/aws/service``) and the modules of cad it
imports, found by importing it, compiled for the function's Python (``RUNTIME``, which uv finds or fetches) and
written as a zip whose bytes depend on its contents alone, with the verb tools' catalogue (``python -m
cad._mcp.catalog --json``, made from this checkout's cad, as ``cad_fun/catalogue.json``, which the MCP server's CAD
work lists); it is then imported with nothing beside it, so a module it
needs and does not carry fails here, not in the function. ``deploy`` makes the stack ``cad-fun-<stage>`` from
``apps/hosted/aws/template.yaml``: its bucket first where there is no stack yet, then the package uploaded to the
bucket's ``deploy/`` and the whole stack made or changed, and prints its addresses. The service's origin (the stack's
``Origin``: the authorization server's issuer) is ``--origin``, else CloudFront's address: a stack made new is
deployed once more with it, as CloudFront's address is known only once it is made. ``--mail-from`` is the address
sign-in codes are mailed from (kept as it was where not given). ``--sweep-grace`` is the sweeper's grace (the stack's
``SweepGraceSeconds``: a day unless a trial shortens it, kept as it was where not given). ``--reports-to`` is the
address a new report is mailed to (the stack's ``ReportsTo``: SNS asks it once to confirm; kept as it was where not
given). The stage's origin secret, which CloudFront sends
the function with every request so the viewer's address it gives can be trusted, is made the first time, kept in SSM
(``/cad-fun/<stage>/origin-secret``, where the function reads it) and given to the stack as a NoEcho parameter, from
a file, never a command's argument. ``delete`` empties the stack's bucket and deletes the stack (never
production's: its tables refuse it). A stage is ``staging``, ``production``, or a trial's own name, a stack of its own
that is deleted when the trial is done.

``secrets``, ``token``, ``session`` and ``seed`` act as the operator, with boto3 (run them as ``uv run --no-project
--with boto3 scripts/deploy/...``). ``secrets`` puts sign-in's secrets, SecureString parameters under
``/cad-fun/<stage>/``, from the environment: ``CAD_GITHUB_CLIENT_ID``, ``CAD_GITHUB_CLIENT_SECRET``,
``CAD_GOOGLE_CLIENT_ID``, ``CAD_GOOGLE_CLIENT_SECRET`` and ``CAD_EMAIL_CODE_KEY``, each where it is set
(``--new-code-key`` makes the last, where the stage has none); it prints their names, never a value. A function instance
reads them as it first needs them: one already running keeps what it read. ``token`` makes a personal token
(``cad_pat_...``) of the account an email address signs in to (made where there is none), with both scopes or
``cad:read`` alone, and writes it to ``--out``, never to the terminal. ``session`` (any stage but production) signs the address in
as a browser would and writes the session's cookie (``cad_session=...``) to ``--out``: a test's way in where no
provider is set up. ``end`` ends the session or the personal token a file of ``session`` or ``token`` holds, and
deletes the file: a test's credential lives no longer than the test. ``site`` builds the stage's static site
(``apps/hosted/aws/site.mjs``, with Node: the front pages naming the stage's origin, ``--origin`` else the stack's
``Origin``; the viewer's page and its files from ``--viewer``, ``apps/web/dist``; the CAD app's page the MCP server
mounts from ``--app``, ``apps/mcp/dist``) and puts it in the bucket's ``site/``, each file with its type and how long
it is kept, the files a page names before the pages: nothing is deleted, so a page loaded before keeps its files.
``seed`` commits files as one document of an account through the service's storage (the first
file the document's own), a new one or, with ``--document``, the next version of the account's document of that id,
and prints its id and link.

The moderation commands are the operator's (``apps/hosted/ABUSE.md``), with boto3 as the others, and need no more
than the stack's ``OperatorPolicy`` allows. ``reports`` lists the newest reports, or ``--show`` one with the state of
the document it names (whose it is, whether it is shared or taken down); ``actions`` lists what operators did.
``takedown`` takes a document down (one of ``cad_fun.moderation.REASONS``, and the report it answers): its files
held, its link dead for everyone but its owner, whose home says why, and its bytes refused a share from any account;
``restore`` undoes it. ``suspend`` refuses every credential of an account with the one line it is told; ``unsuspend``
lifts it. Each writes who ran it (the AWS identity of the credentials), what, to what and when, kept a year.

Every command uses the AWS credentials and region of the environment it runs in (the AWS CLI's, ``aws`` on PATH).
Nothing here names an account: each resource is found by the stack's name.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "apps" / "hosted" / "aws" / "service"
TEMPLATE = ROOT / "apps" / "hosted" / "aws" / "template.yaml"
CAD = ROOT / "packages" / "cad" / "src"
# The function's runtime's Python (template.yaml's Runtime), which the package is compiled for.
RUNTIME = "3.13"
# What the function imports: everything its package carries is what these import.
# The static site's build (Node), which writes the files and their list.
SITE_BUILD = ROOT / "apps" / "hosted" / "aws" / "site.mjs"
ENTRIES = ("cad_fun.function", "cad_fun.app", "cad_fun.storage", "cad_fun.who", "cad_fun.auth.routes", "cad_fun.events",
           "cad_fun.event_socket", "cad_fun.publisher", "cad_fun.mcp", "cad_fun.sweeper")
# Sign-in's secrets: each SSM parameter's name under /cad-fun/<stage>/, and the environment variable it is put from.
SECRETS = {"github-client-id": "CAD_GITHUB_CLIENT_ID", "github-client-secret": "CAD_GITHUB_CLIENT_SECRET",
           "google-client-id": "CAD_GOOGLE_CLIENT_ID", "google-client-secret": "CAD_GOOGLE_CLIENT_SECRET",
           "email-code-key": "CAD_EMAIL_CODE_KEY"}
# A zip entry's time: fixed, so the package's bytes are its contents'.
_EPOCH = (1980, 1, 1, 0, 0, 0)

_IMPORTS = """
import importlib, json, sys
for name in sys.argv[1:]:
    importlib.import_module(name)
print(json.dumps(sorted({m.__file__ for m in list(sys.modules.values()) if getattr(m, "__file__", None)})))
"""


def stack(stage: str) -> str:
    return f"cad-fun-{stage}"


def runtime_python() -> str:
    """The interpreter of the function's Python, as uv finds it (fetching it where it must)."""
    found = subprocess.run(["uv", "python", "find", RUNTIME], capture_output=True, text=True)
    if found.returncode != 0:
        subprocess.run(["uv", "python", "install", RUNTIME], check=True)
        found = subprocess.run(["uv", "python", "find", RUNTIME], capture_output=True, text=True, check=True)
    return found.stdout.strip()


def _environment(**more: str) -> dict[str, str]:
    """This process's environment with none of Python's own variables (a test runner's bytecode folder among them)."""
    return {**{key: value for key, value in os.environ.items() if not key.startswith("PYTHON")}, **more}


def _imported(python: str, path: list[Path]) -> list[Path]:
    """Every module file the entries import, run in ``python`` with ``path`` alone beside the standard library (and
    writing no bytecode beside them)."""
    environment = _environment(PYTHONPATH=os.pathsep.join(str(each) for each in path), PYTHONDONTWRITEBYTECODE="1")
    found = subprocess.run([python, "-c", _IMPORTS, *ENTRIES], capture_output=True, text=True, env=environment,
                           cwd=tempfile.gettempdir())
    if found.returncode != 0:
        raise SystemExit(f"the function's modules do not import:\n{found.stderr}")
    return [Path(each) for each in json.loads(found.stdout)]


def catalogue(python: str) -> bytes:
    """The verb tools' catalogue the MCP server lists, made by this checkout's cad in ``python``: the tools the
    hosted server offers (``cad._mcp.catalog.as_json``)."""
    made = subprocess.run([python, "-m", "cad._mcp.catalog", "--json"], capture_output=True,
                          env=_environment(PYTHONPATH=str(CAD), PYTHONDONTWRITEBYTECODE="1"), cwd=tempfile.gettempdir())
    if made.returncode != 0:
        raise SystemExit(f"the verb tools' catalogue is not made:\n{made.stderr.decode(errors='replace')}")
    return made.stdout


def _version() -> str:
    with open(CAD.parent / "pyproject.toml", "rb") as handle:
        return tomllib.load(handle)["project"]["version"]


def package(out: Path, *, python: str | None = None) -> tuple[Path, str]:
    """The function's package, written in ``out`` as ``function.zip``: its path and SHA-256."""
    python = python or runtime_python()
    files: dict[str, bytes] = {}
    for module in _imported(python, [SERVICE, CAD]):
        for root in (SERVICE, CAD):
            if module.is_relative_to(root):
                files[module.relative_to(root).as_posix()] = module.read_bytes()
    if not any(name.startswith("cad/") for name in files):
        raise SystemExit("the function imports no module of cad: its package would not be the service")
    files["cad_fun/catalogue.json"] = catalogue(python)
    version = _version()
    # What cad reads its own version from, beside its package (cad._internal.version.declared_version).
    files[f"cad-{version}.dist-info/METADATA"] = f"Metadata-Version: 2.1\nName: cad\nVersion: {version}\n".encode()
    with tempfile.TemporaryDirectory(prefix="cad-fun-package-") as staging:
        tree = Path(staging, "tree")
        for name, data in files.items():
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            (tree / name).write_bytes(data)
        # Compiled for the function's Python, checked by nothing at a start: a start reads no source to load one.
        subprocess.run([python, "-m", "compileall", "-q", "--invalidation-mode", "unchecked-hash", "-d", ".",
                        str(tree)], check=True, capture_output=True, env=_environment())
        _imported(python, [tree])  # it imports with nothing beside it
        out.mkdir(parents=True, exist_ok=True)
        target = out / "function.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for path in sorted(tree.rglob("*")):
                if path.is_file():
                    entry = zipfile.ZipInfo(path.relative_to(tree).as_posix(), _EPOCH)
                    entry.external_attr = 0o644 << 16
                    entry.compress_type = zipfile.ZIP_DEFLATED
                    archive.writestr(entry, path.read_bytes())
    return target, hashlib.sha256(target.read_bytes()).hexdigest()


# --- AWS ---------------------------------------------------------------------------------------------------------


def aws(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    if shutil.which("aws") is None:
        raise SystemExit("the AWS CLI (aws) is not on PATH")
    return subprocess.run(["aws", *args], capture_output=True, text=True, check=check)


def _described(stage: str) -> dict | None:
    found = aws("cloudformation", "describe-stacks", "--stack-name", stack(stage), "--output", "json", check=False)
    if found.returncode != 0:
        if "does not exist" in found.stderr:
            return None
        raise SystemExit(found.stderr)
    return json.loads(found.stdout)["Stacks"][0]


def outputs(stage: str) -> dict[str, str] | None:
    """The stack's outputs, or None where there is no stack."""
    described = _described(stage)
    if described is None:
        return None
    return {each["OutputKey"]: each["OutputValue"] for each in described.get("Outputs", [])}


def parameter(stage: str, name: str) -> str:
    """The value the stack's parameter ``name`` has now ("" where it has none)."""
    described = _described(stage) or {}
    return next((each.get("ParameterValue", "") for each in described.get("Parameters", [])
                 if each["ParameterKey"] == name), "")


def uncommented(template: str) -> str:
    """The template without its whole-line comments, which are for its readers: what CloudFormation is sent, which
    takes a template of at most 51,200 bytes in the call. A block's text (``|``, a function's code) is kept as it is."""
    kept, block = [], None
    for line in template.splitlines(keepends=True):
        indent = len(line) - len(line.lstrip(" "))
        if block is not None and (not line.strip() or indent > block):
            kept.append(line)
            continue
        block = None
        if line.lstrip().startswith("#"):
            continue
        kept.append(line)
        if line.rstrip().endswith(("|", "|-", ">", ">-")):
            block = indent
    return "".join(kept)


def _deploy_stack(stage: str, key: str = "", digest: str = "", bucket: str = "", **more: str | None) -> None:
    print(f"deploying {stack(stage)}{' (its bucket and tables)' if not key else ''} ...", flush=True)
    given = [f"Stage={stage}", f"CodeKey={key}", f"CodeDigest={digest}",
             *(f"{name}={value}" for name, value in more.items() if value is not None)]
    with tempfile.TemporaryDirectory(prefix="cad-fun-parameters-") as folder:
        # The parameters from a file of the owner's alone: the origin secret among them is never a command's argument.
        overrides = Path(folder, "parameters.json")
        _write_secret(overrides, json.dumps(given))
        sent = Path(folder, "template.yaml")
        sent.write_text(uncommented(TEMPLATE.read_text(encoding="utf-8")), encoding="utf-8")
        # Once the stack's bucket is there, the template goes through it (under deploy/, deleted in a month): a
        # template sent in the call is held to 51,200 bytes.
        through = ["--s3-bucket", bucket, "--s3-prefix", "deploy/templates"] if bucket else []
        made = subprocess.run(["aws", "cloudformation", "deploy", "--stack-name", stack(stage),
                               "--template-file", str(sent), *through, "--capabilities", "CAPABILITY_IAM",
                               "--no-fail-on-empty-changeset", "--tags", "service=cad-fun", f"stage={stage}",
                               "--parameter-overrides", f"file://{overrides}"])
    if made.returncode != 0:
        raise SystemExit(f"the stack was not deployed: aws cloudformation describe-stack-events --stack-name {stack(stage)}")


def origin_secret(stage: str) -> str:
    """The stage's origin secret, which CloudFront sends the function with every request: made the first time (a
    SecureString parameter, ``/cad-fun/<stage>/origin-secret``), never shown."""
    name = f"/cad-fun/{stage}/origin-secret"
    found = aws("ssm", "get-parameter", "--name", name, "--with-decryption", "--query", "Parameter.Value",
                "--output", "text", check=False)
    if found.returncode == 0 and found.stdout.strip():
        return found.stdout.strip()
    if "ParameterNotFound" not in found.stderr:
        raise SystemExit("the origin secret could not be read (ssm get-parameter refused)")
    made = secrets.token_urlsafe(32)
    with tempfile.TemporaryDirectory(prefix="cad-fun-secret-") as folder:
        asked = Path(folder, "parameter.json")
        _write_secret(asked, json.dumps({"Name": name, "Value": made, "Type": "SecureString", "Overwrite": False}))
        aws("ssm", "put-parameter", "--cli-input-json", f"file://{asked}")
    return made


def deploy(stage: str, origin: str | None = None, mail_from: str | None = None, sweep_grace: int | None = None,
           reports_to: str | None = None) -> None:
    if outputs(stage) is None:
        _deploy_stack(stage)
    found = outputs(stage) or {}
    bucket = found["Bucket"]
    with tempfile.TemporaryDirectory(prefix="cad-fun-deploy-") as folder:
        target, digest = package(Path(folder))
        key = f"deploy/function-{digest}.zip"
        print(f"the function's package: {target.stat().st_size} bytes, {digest}", flush=True)
        aws("s3api", "put-object", "--bucket", bucket, "--key", key, "--body", str(target))
    origin = origin or parameter(stage, "Origin") or found.get("Address", "")
    vouch = origin_secret(stage)
    grace = str(sweep_grace) if sweep_grace is not None else None
    _deploy_stack(stage, key, digest, bucket, Origin=origin, MailFrom=mail_from, OriginSecret=vouch,
                  SweepGraceSeconds=grace, ReportsTo=reports_to)
    address = (outputs(stage) or {}).get("Address")
    if not origin and address:  # a stack made new: CloudFront's address, known now
        _deploy_stack(stage, key, digest, bucket, Origin=address, OriginSecret=vouch)
    print(json.dumps(outputs(stage), indent=2))


def delete(stage: str) -> None:
    if stage == "production":
        raise SystemExit("production is not deleted by this command")
    found = outputs(stage)
    if found is None:
        print(f"there is no stack {stack(stage)}")
        return
    aws("s3", "rm", f"s3://{found['Bucket']}", "--recursive", "--only-show-errors")
    aws("cloudformation", "delete-stack", "--stack-name", stack(stage))
    aws("cloudformation", "wait", "stack-delete-complete", "--stack-name", stack(stage))
    print(f"deleted {stack(stage)}")


def _boto3():
    try:
        import boto3
    except ImportError:
        raise SystemExit("this command needs boto3: uv run --no-project --with boto3 scripts/deploy/hosted_aws.py ...") from None
    return boto3


def _store(stage: str):
    """The service's storage over the stack's bucket and tables, as the operator."""
    boto3 = _boto3()
    sys.path[:0] = [str(SERVICE), str(CAD)]
    from cad_fun.storage import Store, Tables

    found = outputs(stage)
    if found is None:
        raise SystemExit(f"there is no stack {stack(stage)}")
    tables = Tables(found["AccountsTable"], found["DocumentsTable"], found["FeedTable"], found["TokensTable"])
    return Store(boto3.client("s3"), boto3.client("dynamodb"), found["Bucket"], tables), found


def _signed_in(stage: str, email: str):
    """The account ``email`` signs in to as an email code would sign it in (made where there is none), and the
    stack's sign-in tables: ``(account, accounts, dynamodb, found)``."""
    store, found = _store(stage)
    from cad_fun.auth.accounts import Accounts, Identity, normal_email, plausible_email

    address = normal_email(email)
    if not plausible_email(address):
        raise SystemExit(f"{email} is no email address")
    accounts = Accounts(store.dynamodb, found["AccountsTable"], found["IdentitiesTable"])
    return accounts.sign_in(Identity("email", address, address, "")), store.dynamodb, found


def _write_secret(path: Path, text: str) -> None:
    """``text`` written to ``path`` alone (read and written by its owner only), never shown."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text + "\n")
    os.chmod(path, 0o600)


def put_secrets(stage: str, new_code_key: bool) -> None:
    ssm = _boto3().client("ssm")
    path = f"/cad-fun/{stage}/"
    held = {each["Name"][len(path):] for page in ssm.get_paginator("describe_parameters").paginate(
        ParameterFilters=[{"Key": "Path", "Option": "OneLevel", "Values": [path.rstrip("/")]}])
        for each in page["Parameters"]}
    given = {name: os.environ.get(variable, "") for name, variable in SECRETS.items()}
    if new_code_key and not given["email-code-key"] and "email-code-key" not in held:
        given["email-code-key"] = secrets.token_urlsafe(32)
    put = [name for name, value in given.items() if value]
    for name in put:
        ssm.put_parameter(Name=path + name, Value=given[name], Type="SecureString", Overwrite=True)
    print(json.dumps({"put": put, "held": sorted(held | set(put)),
                      "missing": sorted(set(SECRETS) - held - set(put))}, indent=2))


def token(stage: str, email: str, out: Path, read_only: bool) -> None:
    account, dynamodb, found = _signed_in(stage, email)
    from cad_fun.auth.tokens import Tokens

    made = Tokens(dynamodb, found["TokensTable"]).make(account, {
        "name": "operator", "days": 30, "scopes": ["cad:read"] if read_only else ["cad:read", "cad:build"]})
    _write_secret(out, made["token"])
    print(json.dumps({"account": account, "token": made["id"], "scopes": made["scopes"], "expires": made["expires"],
                      "written": str(out)}, indent=2))


def session(stage: str, email: str, out: Path) -> None:
    if stage == "production":
        raise SystemExit("a session is made this way on any stage but production")
    account, dynamodb, found = _signed_in(stage, email)
    from cad_fun.auth.accounts import Accounts
    from cad_fun.auth.sessions import COOKIE, Sessions

    started = Sessions(dynamodb, found["SessionsTable"],
                       Accounts(dynamodb, found["AccountsTable"], found["IdentitiesTable"])).start(account)
    _write_secret(out, f"{COOKIE}={started}")
    print(json.dumps({"account": account, "written": str(out)}, indent=2))


def end(stage: str, path: Path) -> None:
    """The session or personal token ``path`` holds ended, and the file deleted."""
    store, found = _store(stage)
    from cad_fun.auth.accounts import Accounts
    from cad_fun.auth.sessions import COOKIE, Sessions
    from cad_fun.auth.tokens import PREFIX
    from cad_fun.storage import item
    from cad_fun.who import digest

    held = path.read_text(encoding="utf-8").strip()
    if held.startswith(f"{COOKIE}="):
        Sessions(store.dynamodb, found["SessionsTable"],
                 Accounts(store.dynamodb, found["AccountsTable"], found["IdentitiesTable"])).end(held.split("=", 1)[1])
        what = "session"
    elif held.startswith(PREFIX):  # the tokens table keeps its digest alone
        store.dynamodb.delete_item(TableName=found["TokensTable"], Key=item({"digest": digest(held)}))
        what = "token"
    else:
        raise SystemExit(f"{path} holds no session cookie and no personal token")
    path.unlink()
    print(json.dumps({"ended": what, "deleted": str(path)}))


def site(stage: str, viewer: Path, app: Path, origin: str | None = None) -> None:
    """The stage's static site built and put in its bucket (the module)."""
    found = outputs(stage)
    if found is None:
        raise SystemExit(f"there is no stack {stack(stage)}")
    origin = (origin or parameter(stage, "Origin") or found.get("Address", "")).rstrip("/")
    if shutil.which("node") is None:
        raise SystemExit("Node (node) is not on PATH: the static site is built with it")
    with tempfile.TemporaryDirectory(prefix="cad-fun-site-") as folder:
        built = subprocess.run(["node", str(SITE_BUILD), "--origin", origin, "--out", folder, "--viewer", str(viewer),
                                "--app", str(app)])
        if built.returncode != 0:
            raise SystemExit("the static site was not built")
        listed = json.loads(Path(folder, "site.json").read_text(encoding="utf-8"))
        # What a page names first, then the pages: a page put never names a file not there yet.
        pages = [each for each in listed if each["type"].startswith("text/html")]
        files = [each for each in listed if not each["type"].startswith("text/html")]

        def put(each: dict) -> None:
            aws("s3api", "put-object", "--bucket", found["Bucket"], "--key", f"site/{each['path']}",
                "--body", str(Path(folder, each["path"])), "--content-type", each["type"],
                "--cache-control", each["cache"])

        for group in (files, pages):
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(put, group))
        size = sum(Path(folder, each["path"]).stat().st_size for each in listed)
    print(f"put {len(listed)} files ({size} bytes) in site/ for {origin}", flush=True)


def seed(stage: str, account: str, paths: list[str], document: str | None = None) -> None:
    store, found = _store(stage)
    files = []
    for path in paths:
        files.append((Path(path).name, store.put_blob(account, Path(path).read_bytes())))
    record = store.commit(account, files, document=document)
    print(json.dumps({"id": record["id"], "version": record["version"],
                      "link": f"{found.get('Address', '')}/p/{record['id']}"}, indent=2))


# --- moderation: the operator's commands ------------------------------------------------------------------------------


def _moderation(stage: str):
    """The stack's moderation (``cad_fun.moderation``) over its store, as the operator, and who the operator is (the
    AWS identity of the credentials)."""
    store, found = _store(stage)
    from cad_fun.moderation import Moderation

    moderation = Moderation(store.dynamodb, found["ModerationTable"], store)
    store.share_check = moderation.check_share
    return moderation, found, _boto3().client("sts").get_caller_identity()["Arn"]


def _document_named(given: str) -> str:
    """A document's id, given itself or by its link (``.../p/<id>``)."""
    from cad_fun.reports import document_of

    found = given if re.fullmatch(r"[0-9a-f-]{36}", given) else document_of(given)
    if not found:
        raise SystemExit(f"{given} is no document's id or link")
    return found


def _printed(value) -> None:
    print(json.dumps(value, indent=2, default=str, ensure_ascii=False))


def moderate(arguments) -> None:
    """The moderation commands (the module)."""
    moderation, found, by = _moderation(arguments.stage)
    command = arguments.command
    try:
        if command == "reports" and arguments.show:
            report = moderation.report_of(arguments.show)
            if report is None:
                raise SystemExit(f"no report {arguments.show}")
            record = moderation.store.document(report["document"]) if report.get("document") else None
            report["now"] = None if record is None else {
                "account": record["account"], "name": record["name"], "shared": bool(record.get("shared")),
                "taken_down": record.get("taken_down") or None}
            report["takedown"] = moderation.takedown_of(report["document"]) if report.get("document") else None
            _printed(report)
        elif command == "reports":
            _printed(moderation.reports(arguments.most))
        elif command == "actions":
            _printed(moderation.actions(arguments.most))
        elif command == "takedown":
            _printed(moderation.takedown(_document_named(arguments.document), arguments.reason, by, arguments.report))
        elif command == "restore":
            _printed(moderation.restore(_document_named(arguments.document), by))
        elif command == "suspend":
            moderation.suspend(found["AccountsTable"], arguments.account, arguments.reason, by)
            print(f"suspended {arguments.account}")
        elif command == "unsuspend":
            moderation.unsuspend(found["AccountsTable"], arguments.account, by)
            print(f"lifted the suspension of {arguments.account}")
    except (LookupError, ValueError) as refused:
        raise SystemExit(str(refused).strip("'\"")) from None


def _stage(name: str) -> str:
    """A stage's name: staging, production, or a trial's own (the template's ``Stage``)."""
    if not re.fullmatch(r"[a-z][a-z0-9]{0,15}", name):
        raise argparse.ArgumentTypeError(f"{name!r} is no stage's name: a lower-case letter, then up to 15 letters and digits")
    return name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog="Usage and behaviour: the module's "
                                     "docstring, and apps/hosted/aws/README.md.")
    commands = parser.add_subparsers(dest="command", required=True)
    packaged = commands.add_parser("package", help="build the function's package")
    packaged.add_argument("--out", type=Path, default=ROOT / "tmp" / "hosted-aws")
    for name, text in (("deploy", "package, then make or change the stage's stack"),
                       ("delete", "empty the stage's bucket and delete its stack (not production)"),
                       ("secrets", "put sign-in's secrets from the environment (never printed)"),
                       ("token", "make a personal token of an email's account, written to a file"),
                       ("session", "sign an email in as a browser, its cookie written to a file (not production)"),
                       ("end", "end the session or personal token a file holds, and delete the file"),
                       ("site", "build the static site and put it in the stage's bucket"),
                       ("seed", "commit files as one document of an account, or as its next version"),
                       ("reports", "list the newest reports, or show one"),
                       ("actions", "list what operators did"),
                       ("takedown", "take a document down"),
                       ("restore", "undo a document's takedown"),
                       ("suspend", "suspend an account"),
                       ("unsuspend", "lift an account's suspension")):
        command = commands.add_parser(name, help=text)
        command.add_argument("--stage", required=True, type=_stage, metavar="STAGE")
        if name == "deploy":
            command.add_argument("--origin", help="the service's origin; CloudFront's address by default")
            command.add_argument("--mail-from", help="the address sign-in codes are mailed from")
            command.add_argument("--sweep-grace", type=int, metavar="SECONDS",
                                 help="how old unnamed bytes must be before the sweep takes them (a day by default)")
            command.add_argument("--reports-to", metavar="ADDRESS", help="the address a new report is mailed to")
        if name in ("reports", "actions"):
            command.add_argument("--most", type=int, default=50, help="how many, the newest first")
        if name == "reports":
            command.add_argument("--show", metavar="ID", help="one report, with its document's state")
        if name in ("takedown", "restore"):
            command.add_argument("--document", required=True, metavar="ID|LINK")
        if name == "takedown":
            from_service = SERVICE / "cad_fun" / "moderation.py"
            reasons = re.findall(r'^    "([a-z]+)": "', from_service.read_text(encoding="utf-8"), re.MULTILINE)
            command.add_argument("--reason", required=True, choices=reasons)
            command.add_argument("--report", metavar="ID", help="the report it answers")
        if name in ("suspend", "unsuspend"):
            command.add_argument("--account", required=True, metavar="ID")
        if name == "suspend":
            command.add_argument("--reason", required=True, metavar="LINE",
                                 help="the one line the account is told (200 characters at most)")
        if name == "secrets":
            command.add_argument("--new-code-key", action="store_true", help="make the email codes' key if none")
        if name in ("token", "session"):
            command.add_argument("--email", required=True)
            command.add_argument("--out", type=Path, required=True)
        if name == "token":
            command.add_argument("--read-only", action="store_true", help="cad:read alone")
        if name == "end":
            command.add_argument("--file", type=Path, required=True)
        if name == "site":
            command.add_argument("--origin", help="the origin the pages name; the stack's Origin by default")
            command.add_argument("--viewer", type=Path, default=ROOT / "apps" / "web" / "dist")
            command.add_argument("--app", type=Path, default=ROOT / "apps" / "mcp" / "dist")
        if name == "seed":
            command.add_argument("--account", required=True)
            command.add_argument("--document", help="the account's document these files are the next version of")
            command.add_argument("files", nargs="+")
    arguments = parser.parse_args(argv)
    if arguments.command == "package":
        target, digest = package(arguments.out)
        print(f"{target} {target.stat().st_size} bytes sha256 {digest}")
    elif arguments.command == "deploy":
        deploy(arguments.stage, arguments.origin, arguments.mail_from, arguments.sweep_grace, arguments.reports_to)
    elif arguments.command == "delete":
        delete(arguments.stage)
    elif arguments.command == "secrets":
        put_secrets(arguments.stage, arguments.new_code_key)
    elif arguments.command == "token":
        token(arguments.stage, arguments.email, arguments.out, arguments.read_only)
    elif arguments.command == "session":
        session(arguments.stage, arguments.email, arguments.out)
    elif arguments.command == "end":
        end(arguments.stage, arguments.file)
    elif arguments.command == "site":
        site(arguments.stage, arguments.viewer, arguments.app, arguments.origin)
    elif arguments.command in ("reports", "actions", "takedown", "restore", "suspend", "unsuspend"):
        moderate(arguments)
    else:
        seed(arguments.stage, arguments.account, arguments.files, arguments.document)
    return 0


if __name__ == "__main__":
    sys.exit(main())
