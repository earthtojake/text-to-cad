#!/usr/bin/env python3
"""Package and deploy a stage of the hosted service on AWS (apps/hosted/aws), and the operator's few commands on it.

    scripts/deploy/hosted_aws.py package [--out DIR]
    scripts/deploy/hosted_aws.py deploy --stage S
    scripts/deploy/hosted_aws.py token --stage S --account ACCOUNT
    scripts/deploy/hosted_aws.py seed --stage S --account ACCOUNT [--document ID] FILE...
    scripts/deploy/hosted_aws.py delete --stage S

``package`` builds the API function's package: the service (``apps/hosted/aws/service``) and the modules of cad it
imports, found by importing it, compiled for the function's Python (``RUNTIME``, which uv finds or fetches) and
written as a zip whose bytes depend on its contents alone; it is then imported with nothing beside it, so a module it
needs and does not carry fails here, not in the function. ``deploy`` makes the stack ``cad-fun-<stage>`` from
``apps/hosted/aws/template.yaml``: its bucket first where there is no stack yet, then the package uploaded to the
bucket's ``deploy/`` and the whole stack made or changed, and prints its addresses. ``delete`` empties the stack's
bucket and deletes the stack (never production's: its tables refuse it). A stage is ``staging``, ``production``, or a
trial's own name, a stack of its own that is deleted when the trial is done.

``token`` and ``seed`` act as the operator, with boto3 (run them as ``uv run --no-project --with boto3 scripts/deploy/...``):
``token`` keeps a new bearer token for an account and prints it, once; ``seed`` commits files as one document of an
account through the service's storage (the first file the document's own), a new one or, with ``--document``, the
next version of the account's document of that id, and prints its id and link.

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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "apps" / "hosted" / "aws" / "service"
TEMPLATE = ROOT / "apps" / "hosted" / "aws" / "template.yaml"
CAD = ROOT / "packages" / "cad" / "src"
# The function's runtime's Python (template.yaml's Runtime), which the package is compiled for.
RUNTIME = "3.13"
# What the function imports: everything its package carries is what these import.
ENTRIES = ("cad_fun.function", "cad_fun.app", "cad_fun.storage", "cad_fun.who", "cad_fun.events",
           "cad_fun.event_socket", "cad_fun.publisher")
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


def outputs(stage: str) -> dict[str, str] | None:
    """The stack's outputs, or None where there is no stack."""
    found = aws("cloudformation", "describe-stacks", "--stack-name", stack(stage), "--output", "json", check=False)
    if found.returncode != 0:
        if "does not exist" in found.stderr:
            return None
        raise SystemExit(found.stderr)
    described = json.loads(found.stdout)["Stacks"][0]
    return {each["OutputKey"]: each["OutputValue"] for each in described.get("Outputs", [])}


def _deploy_stack(stage: str, key: str = "", digest: str = "") -> None:
    print(f"deploying {stack(stage)}{' (its bucket and tables)' if not key else ''} ...", flush=True)
    made = subprocess.run(["aws", "cloudformation", "deploy", "--stack-name", stack(stage),
                           "--template-file", str(TEMPLATE), "--capabilities", "CAPABILITY_IAM",
                           "--no-fail-on-empty-changeset", "--tags", "service=cad-fun", f"stage={stage}",
                           "--parameter-overrides", f"Stage={stage}", f"CodeKey={key}", f"CodeDigest={digest}"])
    if made.returncode != 0:
        raise SystemExit(f"the stack was not deployed: aws cloudformation describe-stack-events --stack-name {stack(stage)}")


def deploy(stage: str) -> None:
    if outputs(stage) is None:
        _deploy_stack(stage)
    bucket = (outputs(stage) or {})["Bucket"]
    with tempfile.TemporaryDirectory(prefix="cad-fun-deploy-") as folder:
        target, digest = package(Path(folder))
        key = f"deploy/function-{digest}.zip"
        print(f"the function's package: {target.stat().st_size} bytes, {digest}", flush=True)
        aws("s3api", "put-object", "--bucket", bucket, "--key", key, "--body", str(target))
    _deploy_stack(stage, key, digest)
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


def _store(stage: str):
    """The service's storage over the stack's bucket and tables, as the operator."""
    try:
        import boto3
    except ImportError:
        raise SystemExit("this command needs boto3: uv run --no-project --with boto3 scripts/deploy/hosted_aws.py ...") from None
    sys.path[:0] = [str(SERVICE), str(CAD)]
    from cad_fun.storage import Store, Tables

    found = outputs(stage)
    if found is None:
        raise SystemExit(f"there is no stack {stack(stage)}")
    tables = Tables(found["AccountsTable"], found["DocumentsTable"], found["FeedTable"], found["TokensTable"])
    return Store(boto3.client("s3"), boto3.client("dynamodb"), found["Bucket"], tables), found


def token(stage: str, account: str) -> None:
    from_store, _found = _store(stage)
    from cad_fun.who import Tokens

    made = f"cad_{secrets.token_urlsafe(32)}"
    Tokens(from_store.dynamodb, from_store.tables.tokens).issue(account, made)
    print(made)


def seed(stage: str, account: str, paths: list[str], document: str | None = None) -> None:
    store, found = _store(stage)
    files = []
    for path in paths:
        files.append((Path(path).name, store.put_blob(account, Path(path).read_bytes())))
    record = store.commit(account, files, document=document)
    print(json.dumps({"id": record["id"], "version": record["version"],
                      "link": f"{found.get('Address', '')}/p/{record['id']}"}, indent=2))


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
                       ("token", "keep a new bearer token for an account and print it once"),
                       ("seed", "commit files as one document of an account, or as its next version")):
        command = commands.add_parser(name, help=text)
        command.add_argument("--stage", required=True, type=_stage, metavar="STAGE")
        if name in ("token", "seed"):
            command.add_argument("--account", required=True)
        if name == "seed":
            command.add_argument("--document", help="the account's document these files are the next version of")
            command.add_argument("files", nargs="+")
    arguments = parser.parse_args(argv)
    if arguments.command == "package":
        target, digest = package(arguments.out)
        print(f"{target} {target.stat().st_size} bytes sha256 {digest}")
    elif arguments.command == "deploy":
        deploy(arguments.stage)
    elif arguments.command == "delete":
        delete(arguments.stage)
    elif arguments.command == "token":
        token(arguments.stage, arguments.account)
    else:
        seed(arguments.stage, arguments.account, arguments.files, arguments.document)
    return 0


if __name__ == "__main__":
    sys.exit(main())
