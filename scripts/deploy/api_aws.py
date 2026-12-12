#!/usr/bin/env python3
"""Package and deploy a stage of api.texttocad.dev on AWS (apps/api), and set what it is given.

    scripts/deploy/api_aws.py package [--out DIR]
    scripts/deploy/api_aws.py deploy --stage S [--package FILE] [--domain HOST | --no-domain]
    scripts/deploy/api_aws.py certificate --stage S --domain HOST
    scripts/deploy/api_aws.py settings --stage S
    scripts/deploy/api_aws.py delete --stage S

``package`` writes the function's package: the API's own modules (``apps/api/src``, without their tests) and its one
static file (``public/robots.txt``), a zip whose bytes depend on its contents alone. It has no dependency: the AWS
SDK it asks for its settings and its limits is the function's runtime's own.

``deploy`` makes the stack ``texttocad-api-<stage>`` from ``apps/api/template.yaml``: its bucket first where there is
no stack yet, then the package uploaded to the bucket's ``deploy/`` and the whole stack made or changed; then it has
CloudFront forget the feeds it keeps (``/v1/*``), so what a deploy changes is what the next caller reads, and prints
the stack's addresses. ``--domain`` puts the stage on its own host beside CloudFront's own address (the stack's
``Domain`` and ``CertificateArn``): the host's certificate must be issued already (``certificate``), else it refuses,
saying what is missing; ``--no-domain`` takes it off; neither, it is kept as it was. The stage's origin secret, which
CloudFront sends the function with every request, is made the first time and kept with the stage's settings
(``/texttocad-api/<stage>/origin-secret``), and given to the stack from a file, never a command's argument.

``certificate`` finds the host's certificate in us-east-1 (where CloudFront reads them), or requests one, validated
by DNS, and prints its status and the validation record to create at the DNS host; it creates no DNS record. Run by
the owner, on their own credentials.

``settings`` puts what the API is given, SSM parameters under ``/texttocad-api/<stage>/``, from the environment, each
where it is set: PostHog's (``POSTHOG_REGION``, ``POSTHOG_PROJECT_KEY``, ``POSTHOG_PERSONAL_KEY``,
``POSTHOG_PROJECT_ID``, SecureString); the releases the feed holds back (``CAD_HELD_RELEASES``) and the notices it
posts (``CAD_NOTICES``), each taken away where it is set to nothing. It prints their names, never a value. Where the
stage is deployed it then has the function read them (the stack's ``SettingsRevision``, which makes new instances)
and CloudFront forget the feeds: a hold or a notice is everyone's within minutes. The operator's, on their own
credentials: the deploy workflow's role reads no setting but the origin secret.

``delete`` empties the stack's buckets (its packages', and the feedback's screenshots), deletes the stack (never
production's, whose feedback table cannot be deleted with it either) and then the stage's origin secret; the settings
``settings`` put are the operator's, and stay.

Every command uses the AWS credentials and region of the environment it runs in (the AWS CLI's, ``aws`` on PATH).
Nothing here names an account: each resource is found by the stack's name. The role's boundary is as the hosted
service's is (``apps/hosted/deploy-role.yaml``): where the account holds ``texttocad-api-<stage>-boundary``, the
function's role is held within it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hosted_aws  # noqa: E402 -- what the two stacks' deploys share: the AWS CLI, a host's certificate, a template's cut

ROOT = Path(__file__).resolve().parents[2]
API = ROOT / "apps" / "api"
TEMPLATE = API / "template.yaml"
# Where a stage's settings are kept (SSM), and the settings by the environment variable each is put from: PostHog's,
# kept encrypted, and the two plain ones the feed and the notices read (apps/api/src/lambda.mjs's SETTING_NAMES).
SECRETS = {"posthog-region": "POSTHOG_REGION", "posthog-project-key": "POSTHOG_PROJECT_KEY",
           "posthog-personal-key": "POSTHOG_PERSONAL_KEY", "posthog-project-id": "POSTHOG_PROJECT_ID"}
PLAIN = {"held-releases": "CAD_HELD_RELEASES", "notices": "CAD_NOTICES"}
# What CloudFront keeps of the API: the feeds, forgotten by each deploy and each change of a setting.
KEPT = "/v1/*"
# A zip entry's time: fixed, so the package's bytes are its contents'.
_EPOCH = (1980, 1, 1, 0, 0, 0)


def aws(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return hosted_aws.aws(*args, check=check)


def stack(stage: str) -> str:
    return f"texttocad-api-{stage}"


def path(stage: str) -> str:
    """Where the stage's settings are kept."""
    return f"/texttocad-api/{stage}/"


def package(out: Path) -> tuple[Path, str]:
    """The function's package written to ``out/function.zip`` (the module), and its SHA-256."""
    files = sorted(each for each in (API / "src").glob("*.mjs") if not each.name.endswith(".test.mjs"))
    files.append(API / "public" / "robots.txt")
    if not (API / "src" / "lambda.mjs").is_file():
        raise SystemExit(f"{API / 'src' / 'lambda.mjs'} is not there: the function has no entry")
    out.mkdir(parents=True, exist_ok=True)
    target = out / "function.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for each in files:
            entry = zipfile.ZipInfo(each.relative_to(API).as_posix(), _EPOCH)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, each.read_bytes())
    return target, hashlib.sha256(target.read_bytes()).hexdigest()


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
    """The value the stack's parameter ``name`` has now ("" where it has none, or is not shown)."""
    described = _described(stage) or {}
    return next((each.get("ParameterValue", "") for each in described.get("Parameters", [])
                 if each["ParameterKey"] == name), "")


def boundary(stage: str) -> str:
    """The managed policy the function's role is held within, by its ARN: the account's
    ``texttocad-api-<stage>-boundary``, or "" where it holds none."""
    caller = aws("sts", "get-caller-identity", "--query", "Arn", "--output", "text").stdout.strip().split(":")
    arn = f"arn:{caller[1]}:iam::{caller[4]}:policy/{stack(stage)}-boundary"
    found = aws("iam", "get-policy", "--policy-arn", arn, check=False)
    if found.returncode != 0 and "NoSuchEntity" not in found.stderr:
        raise SystemExit(f"whether the stage has a boundary could not be read:\n{found.stderr.strip()}")
    return arn if found.returncode == 0 else ""


def origin_secret(stage: str) -> str:
    """The stage's origin secret, which CloudFront sends the function with every request and the function reads with
    its settings: made the first time (a SecureString parameter), never shown."""
    name = f"{path(stage)}origin-secret"
    found = aws("ssm", "get-parameter", "--name", name, "--with-decryption", "--query", "Parameter.Value",
                "--output", "text", check=False)
    if found.returncode == 0 and found.stdout.strip():
        return found.stdout.strip()
    if "ParameterNotFound" not in found.stderr:
        raise SystemExit("the origin secret could not be read (ssm get-parameter refused)")
    made = secrets.token_urlsafe(32)
    with tempfile.TemporaryDirectory(prefix="texttocad-api-secret-") as folder:
        asked = Path(folder, "parameter.json")
        hosted_aws._write_secret(asked, json.dumps({"Name": name, "Value": made, "Type": "SecureString", "Overwrite": False}))
        aws("ssm", "put-parameter", "--cli-input-json", f"file://{asked}")
    return made


def _deploy_stack(stage: str, whole: bool = True, **given: str | None) -> None:
    """The stack made or changed: its bucket alone (``whole`` false), else everything, each parameter as ``given``
    names it and any other as the stack has it."""
    print(f"deploying {stack(stage)}{'' if whole else ' (its bucket)'} ...", flush=True)
    overrides = [f"Stage={stage}", *(f"{name}={value}" for name, value in given.items() if value is not None)]
    with tempfile.TemporaryDirectory(prefix="texttocad-api-parameters-") as folder:
        # The parameters from a file of the owner's alone: the origin secret among them is never a command's argument.
        named = Path(folder, "parameters.json")
        hosted_aws._write_secret(named, json.dumps(overrides))
        template = Path(folder, "template.yaml")
        sent = hosted_aws.compact(TEMPLATE.read_text(encoding="utf-8"))
        template.write_text(sent if whole else hosted_aws.first(sent), encoding="utf-8")
        made = subprocess.run(["aws", "cloudformation", "deploy", "--stack-name", stack(stage),
                               "--template-file", str(template), "--capabilities", "CAPABILITY_IAM",
                               "--no-fail-on-empty-changeset", "--tags", "service=texttocad-api", f"stage={stage}",
                               "--parameter-overrides", f"file://{named}"])
    if made.returncode != 0:
        raise SystemExit(f"the stack was not deployed: aws cloudformation describe-stack-events --stack-name {stack(stage)}")


def forget_feeds(stage: str) -> None:
    """CloudFront asked to forget what it keeps of the stage's API (the feeds): the next caller reads the function."""
    distribution = (outputs(stage) or {}).get("Distribution")
    if not distribution:
        return
    aws("cloudfront", "create-invalidation", "--distribution-id", distribution, "--paths", KEPT)
    print(f"CloudFront forgets {KEPT}", flush=True)


def deploy(stage: str, packaged: Path | None = None, domain: str | None = None, no_domain: bool = False) -> None:
    if packaged is not None and not packaged.is_file():
        raise SystemExit(f"no package at {packaged}: api_aws.py package writes one")
    # The domain first: a deploy that names one whose certificate is not issued stops before anything is changed.
    certificate_arn = hosted_aws.issued_certificate(stage, domain, tool="api_aws.py") if domain else None
    if outputs(stage) is None:
        _deploy_stack(stage, whole=False)
    bucket = (outputs(stage) or {})["Bucket"]
    with tempfile.TemporaryDirectory(prefix="texttocad-api-deploy-") as folder:
        target, digest = ((packaged, hashlib.sha256(packaged.read_bytes()).hexdigest()) if packaged is not None
                          else package(Path(folder)))
        key = f"deploy/function-{digest}.zip"
        print(f"the function's package: {target.stat().st_size} bytes, {digest}", flush=True)
        aws("s3api", "put-object", "--bucket", bucket, "--key", key, "--body", str(target))
    host = None  # the domain as the stack has it
    if domain:
        host = domain
    elif no_domain:
        host, certificate_arn = "", ""
    _deploy_stack(stage, CodeKey=key, CodeDigest=digest, OriginSecret=origin_secret(stage), Domain=host,
                  CertificateArn=certificate_arn, Boundary=boundary(stage))
    forget_feeds(stage)
    print(json.dumps(outputs(stage), indent=2))


def put_settings(stage: str, environ=os.environ) -> None:
    """The stage's settings put from the environment (the module); then, where the stage is deployed, read."""
    put, gone = [], []
    with tempfile.TemporaryDirectory(prefix="texttocad-api-settings-") as folder:
        for kind, names in (("SecureString", SECRETS), ("String", PLAIN)):
            for name, variable in names.items():
                if variable not in environ:
                    continue
                value = environ[variable].strip()
                if not value:
                    if kind == "SecureString":
                        raise SystemExit(f"{variable} is set to nothing: a PostHog setting is given a value, or left alone")
                    taken = aws("ssm", "delete-parameter", "--name", f"{path(stage)}{name}", check=False)
                    if taken.returncode != 0 and "ParameterNotFound" not in taken.stderr:
                        raise SystemExit(f"{path(stage)}{name} was not deleted (ssm delete-parameter refused)")
                    gone.append(name)
                    continue
                asked = Path(folder, f"{name}.json")
                # A list of notices may pass the 4 KB a standard parameter holds: the tier it needs, and no more.
                hosted_aws._write_secret(asked, json.dumps({"Name": f"{path(stage)}{name}", "Value": value, "Type": kind,
                                                            "Overwrite": True, "Tier": "Intelligent-Tiering"}))
                aws("ssm", "put-parameter", "--cli-input-json", f"file://{asked}")
                put.append(name)
    if not put and not gone:
        raise SystemExit("nothing to put: set " + ", ".join([*SECRETS.values(), *PLAIN.values()]))
    print(json.dumps({"path": path(stage), "put": put, "deleted": gone}, indent=2))
    if "Function" not in (outputs(stage) or {}):
        print(f"{stack(stage)} is not deployed yet: its first deploy reads them", flush=True)
        return
    # New instances, which read the settings as they start; and nothing of the old ones' answers kept.
    _deploy_stack(stage, SettingsRevision=time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), Boundary=boundary(stage))
    forget_feeds(stage)


def delete(stage: str) -> None:
    if stage == "production":
        raise SystemExit("production is not deleted by this command")
    found = outputs(stage)
    if found is None:
        print(f"there is no stack {stack(stage)}")
    else:
        # Its buckets emptied first, or the stack's delete fails on them: the packages', and the feedback's
        # screenshots (a stage that is not production's holds only what was sent to try it).
        for bucket in (found["Bucket"], found.get("FeedbackBucket")):
            if bucket:
                aws("s3", "rm", f"s3://{bucket}", "--recursive", "--only-show-errors")
        aws("cloudformation", "delete-stack", "--stack-name", stack(stage))
        aws("cloudformation", "wait", "stack-delete-complete", "--stack-name", stack(stage))
        print(f"deleted {stack(stage)}")
    name = f"{path(stage)}origin-secret"
    gone = aws("ssm", "delete-parameter", "--name", name, check=False)
    if gone.returncode == 0:
        print(f"deleted {name}")
    elif "ParameterNotFound" not in gone.stderr:
        raise SystemExit(f"{name} was not deleted (ssm delete-parameter refused)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    packaged = commands.add_parser("package", help="build the function's package")
    packaged.add_argument("--out", type=Path, default=ROOT / "tmp" / "api-aws")
    for name, text in (("deploy", "package, then make or change the stage's stack"),
                       ("certificate", "find or request a host's certificate (us-east-1), and print its DNS record"),
                       ("settings", "put the API's settings from the environment (never printed), and have them read"),
                       ("delete", "empty the stage's bucket and delete its stack (not production)")):
        command = commands.add_parser(name, help=text)
        command.add_argument("--stage", required=True, type=hosted_aws._stage, metavar="STAGE")
        if name == "deploy":
            command.add_argument("--package", type=Path, metavar="FILE",
                                 help="the function's package as package wrote it, uploaded and not built")
            placed = command.add_mutually_exclusive_group()
            placed.add_argument("--domain", type=hosted_aws._host, metavar="HOST",
                                help="put the stage on its own host, whose certificate is issued (certificate)")
            placed.add_argument("--no-domain", action="store_true", help="take the stage's own host off")
        if name == "certificate":
            command.add_argument("--domain", required=True, type=hosted_aws._host, metavar="HOST",
                                 help="the stage's own host")
    arguments = parser.parse_args(argv)
    if arguments.command == "package":
        target, digest = package(arguments.out)
        print(f"{target} {target.stat().st_size} bytes sha256 {digest}")
    elif arguments.command == "deploy":
        deploy(arguments.stage, arguments.package, arguments.domain, arguments.no_domain)
    elif arguments.command == "certificate":
        hosted_aws.certificate(arguments.stage, arguments.domain, service="texttocad-api")
    elif arguments.command == "settings":
        put_settings(arguments.stage)
    else:
        delete(arguments.stage)
    return 0


if __name__ == "__main__":
    sys.exit(main())
