#!/usr/bin/env python3
"""Package and deploy a stage of the hosted service on AWS (apps/hosted), and the operator's few commands on it.

    scripts/deploy/hosted_aws.py package [--out DIR]
    scripts/deploy/hosted_aws.py image [--library FILE] [--tag NAME] [--save FILE]
    scripts/deploy/hosted_aws.py deploy --stage S [--image [--library FILE | --image-archive FILE]] [--package FILE]
                                        [--origin URL] [--mail-from ADDRESS]
                                        [--sweep-grace SECONDS] [--api-concurrency N] [--account-bytes N]
                                        [--reports-to ADDRESS] [--domain HOST [--former HOST]... | --no-domain]
                                        [--api URL | --no-api]
    scripts/deploy/hosted_aws.py certificate --stage S --domain HOST [--former HOST]...
    scripts/deploy/hosted_aws.py mail --stage S --domain HOST
    scripts/deploy/hosted_aws.py warm --stage S
    scripts/deploy/hosted_aws.py secrets --stage S [--new-code-key]
    scripts/deploy/hosted_aws.py token --stage S --email EMAIL --out FILE [--read-only]
    scripts/deploy/hosted_aws.py session --stage S --email EMAIL --out FILE
    scripts/deploy/hosted_aws.py end --stage S --file FILE
    scripts/deploy/hosted_aws.py site-build --origin URL --out DIR [--docs DIR] [--viewer DIR] [--app DIR] [--only docs]
    scripts/deploy/hosted_aws.py site --stage S [--built DIR | [--origin URL] [--docs DIR] [--viewer DIR] [--app DIR]]
    scripts/deploy/hosted_aws.py seed --stage S --account ACCOUNT [--document ID] FILE...
    scripts/deploy/hosted_aws.py delete --stage S
    scripts/deploy/hosted_aws.py reports --stage S [--show ID] [--most N]
    scripts/deploy/hosted_aws.py takedown --stage S --document ID|LINK --reason REASON [--report ID]
    scripts/deploy/hosted_aws.py restore --stage S --document ID|LINK
    scripts/deploy/hosted_aws.py suspend --stage S --account ID --reason LINE
    scripts/deploy/hosted_aws.py unsuspend --stage S --account ID
    scripts/deploy/hosted_aws.py actions --stage S [--most N]

``package`` builds the API function's package: the service (``apps/hosted/service``) and the modules of cad it
imports, found by importing it, compiled for the function's Python (``RUNTIME``, which uv finds or fetches) and
written as a zip whose bytes depend on its contents alone (the verb tools' catalogue is cad's own module, read off
the command's parsers, which the package carries as it imports it); it is then imported with nothing beside it, so a module it
needs and does not carry fails here, not in the function. A module imported only inside a function, or a branch, of
a carried one is carried too (``later``), and what it imports with it, unless ``RUN_ELSEWHERE`` names that import
and why no function of the stack runs it; a file a carried module reads beside itself is ``BESIDE``.

``deploy`` makes the stack ``cad-fun-<stage>`` from ``apps/hosted/template.yaml``: its bucket first where there is no
stack yet, then the package uploaded to the bucket's ``deploy/`` and the whole stack made or changed, and prints its
addresses. The service's origin (the stack's
``Origin``: the authorization server's issuer) is ``--origin``, else CloudFront's address: a stack made new is
deployed once more with it, as CloudFront's address is known only once it is made. ``--mail-from`` is the address
sign-in codes are mailed from (kept as it was where not given). ``--sweep-grace`` is the sweeper's grace (the stack's
``SweepGraceSeconds``: a day unless a trial shortens it, kept as it was where not given). ``--api-concurrency`` is the
API function's reserved concurrency (the stack's ``ApiConcurrency``: 50 unless given, 0 for none, kept as it was where
not given), from which the function counts the waits it holds (``cad_fun/limits.py``). ``--account-bytes`` is what
an account's documents may hold together (the stack's ``AccountBytes``: no ceiling unless one is given, which 0
says too, kept as it was where not given; ``cad_fun/storage.py``). ``--reports-to`` is the
address a new report is mailed to (the stack's ``ReportsTo``: SNS asks it once to confirm; kept as it was where not
given). ``--domain`` puts the stage on its own host (the stack's ``Domain`` and ``CertificateArn``: CloudFront's alias
and certificate), its origin ``https://<host>`` unless ``--origin`` says another: the host's certificate must be
issued already (``certificate``), else it refuses, saying what is missing; ``--no-domain`` takes the stage back to
CloudFront's own address; neither, the domain is kept as it was. ``--former``, with ``--domain`` and as often as
there are hosts, names the hosts the project's site answered at before (the stack's ``FormerDomains``: CloudFront's
aliases beside the domain, each sending a read on to the same path of the domain, but the one-line installer, which
it answers itself): the certificate must name them too, and a deploy that names the domain without them takes them
off. ``--api`` is the base of the project's API the stage sends a person's feedback to (the stack's ``ApiUrl``, an
https address: the stage's own API, ``https://api.texttocad.dev/v1`` for production's, so a stage's reports never
reach another's); ``--no-api`` takes it away; neither, it is kept as it was. A stage with none offers no feedback.

``certificate`` finds the host's certificate in us-east-1 (where CloudFront reads them), one that names every
``--former`` host too, or requests one, validated by DNS, and prints its status and the validation records to create
at the DNS host, one for each name; it creates no DNS record. ``mail``
makes the host's SES identity in the stage's region (Easy DKIM), and prints its three DKIM records to create at the
DNS host, whether it is verified, and whether the account may yet mail anyone (SES's sandbox); it creates no DNS
record either. Both are run once, by the owner, on their own credentials; run again, each says where things stand. The stage's origin secret, which CloudFront sends
the function with every request so the viewer's address it gives can be trusted, is made the first time, kept in SSM
(``/cad-fun/<stage>/origin-secret``, where the function reads it) and given to the stack as a NoEcho parameter, from
a file, never a command's argument. ``delete`` empties the stack's bucket and its image repository, deletes the
stack (never production's: its tables refuse it) and then the stage's origin secret. A stage is ``staging``, ``production``, or a trial's own name, a
stack of its own that is deleted when the trial is done.

CloudFormation takes 51,200 bytes of a template sent with a request (``TEMPLATE_BYTES``) and 1 MB of one read from
a bucket, and the stack's own bucket is the only one there is; the template is over the first. So a new stage's
stack is first made of the template's bucket alone (``first``: the template cut to that one resource, a few thousand
bytes), and from then on the template is sent through that bucket's ``deploy/``, where the packages are, compact
(``compact``: without its comments and blank lines).

``image`` builds the CAD functions' container image (``apps/hosted/Dockerfile``) with docker, for Linux x86_64:
cad's wheel is built first, by ``scripts/release/wheel_contents.py``, around the native library ``--library`` names
(else ``packages/libcad/dist/libcad.so``, where the package's ``scripts/library.sh`` leaves it: for the image it is
linked in the manylinux_2_28 container, as the workflows' ``libcad-native`` action links it), then the image from that
wheel and the service's package; it prints the image and its size. ``deploy --image`` builds it so, pushes it to the
stack's repository and deploys the build and read functions with it, named by its digest, then warms it (``warm``);
without ``--image`` a deploy leaves the functions the image they have (a stack that never had one has no CAD
functions). ``warm`` asks each CAD function to run once under a tenant no account has (``cad_fun/work/warm.py``):
each builds a model the image carries, so the image is read, the kernel with it, before an account's first task
waits for that; it prints how long each took.

**What is built apart from what is deployed.** Building the package, the image and the site runs code that is not
this repository's (an interpreter fetched, packages installed into the image, the site's dependencies), and
deploying holds credentials that can change the stage; so each build has a form that takes no credential and leaves
a file, and each deploy takes that file: ``package --out DIR`` and ``deploy --package DIR/function.zip``; ``image
--save FILE`` (the image as ``docker save`` writes it) and ``deploy --image --image-archive FILE`` (loaded, pushed);
``site-build --origin URL --out DIR`` (the site rendered for an origin, which ``DIR/ORIGIN`` records) and ``site
--built DIR`` (put, refused where the stage's origin is another). The deploy workflow builds in jobs that hold no
AWS credential and deploys in jobs that run nothing but this script, the AWS CLI and docker's load and push
(``.github/workflows/deploy-hosted-aws.yml``). Without those options each command builds what it deploys, as one
run on a computer does.

**The roles' boundary.** Where the account holds the managed policy ``cad-fun-<stage>-boundary`` (made with the
stage's deploy role, ``apps/hosted/deploy-role.yaml``), ``deploy`` names it to the stack (its ``Boundary``) and
every role of the stack is held within it; a stage with no such policy has roles with no boundary.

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
(``apps/hosted/site.mjs``, with Node: the project's site, which is the docs site's static export built here for the
stage's origin, ``--origin`` else the stack's ``Origin`` (``npm run build:docs`` with ``NEXT_PUBLIC_SITE_URL``; or
``--docs``, an export already built for it); the service's own pages; the viewer's page and its files from
``--viewer``, ``apps/web/dist``; the CAD app's page the MCP server mounts from ``--app``, ``apps/mcp/dist``) and puts
it in the bucket's ``site/``, each file with its type and how long it is kept, the files a page names before the
pages: nothing is deleted, so a page loaded before keeps its files. ``site-build --only docs`` builds the project's
site alone, which ``site --built`` then puts beside the service's pages and the viewer's as they are: how the docs
site is deployed from a ref of its own (``.github/workflows/deploy-docs.yml``).
``seed`` commits files as one document of an account through the service's storage (the first
file the document's own), a new one or, with ``--document``, the next version of the account's document of that id,
and prints its id and link.

The moderation commands are the operator's (``apps/hosted/ABUSE.md``), with boto3 as the others, and need no more
than the stack's ``OperatorPolicy`` allows. ``reports`` lists the newest reports, or ``--show`` one with the state of
the document it names (whose it is, whether it is shared or taken down); ``actions`` lists what operators did.
``takedown`` takes a document down (one of ``cad_fun.moderation.REASONS``, and the report it answers): its files held
where the reason is one the law asks them kept for (``csam``, ``illegal``), its link dead for everyone but its owner,
whose home says why, and its bytes refused a share from any account; ``restore`` undoes it. ``suspend`` refuses every
credential of an account with the one line it is told; ``unsuspend`` lifts it. Each writes who ran it (the AWS identity
of the credentials), what, to what and when, kept a year.

Every command uses the AWS credentials and region of the environment it runs in (the AWS CLI's, ``aws`` on PATH).
Nothing here names an account: each resource is found by the stack's name.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import unicodedata
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "apps" / "hosted" / "service"
TEMPLATE = ROOT / "apps" / "hosted" / "template.yaml"
CAD = ROOT / "packages" / "cad" / "src"
# The function's runtime's Python (template.yaml's Runtime), which the package is compiled for.
RUNTIME = "3.13"
# The static site's build (Node), which writes the files and their list.
SITE_BUILD = ROOT / "apps" / "hosted" / "site.mjs"
# The project's site, the docs site's static export (`npm run build:docs`), and the variable that names the origin
# it is built for.
DOCS_EXPORT = ROOT / "apps" / "docs" / "out"
DOCS_ORIGIN = "NEXT_PUBLIC_SITE_URL"
# What the functions of the package import (template.yaml's handlers, and what they reach): the package carries what
# these import, and what a module of it imports later (``later``) but where ``RUN_ELSEWHERE`` says why not.
ENTRIES = ("cad_fun.function", "cad_fun.app", "cad_fun.storage", "cad_fun.who", "cad_fun.auth.routes", "cad_fun.events",
           "cad_fun.event_socket", "cad_fun.publisher", "cad_fun.mcp", "cad_fun.sweeper", "cad_fun.tasks",
           "cad_fun.verbs")
# The CAD functions' image: its recipe, the native library cad's wheel is built around, and that wheel's platform.
DOCKERFILE = ROOT / "apps" / "hosted" / "Dockerfile"
LIBRARY = ROOT / "packages" / "libcad" / "dist" / "libcad.so"
IMAGE_PLATFORM = "manylinux_2_28_x86_64"
# Sign-in's secrets: each SSM parameter's name under /cad-fun/<stage>/, and the environment variable it is put from.
SECRETS = {"github-client-id": "CAD_GITHUB_CLIENT_ID", "github-client-secret": "CAD_GITHUB_CLIENT_SECRET",
           "google-client-id": "CAD_GOOGLE_CLIENT_ID", "google-client-secret": "CAD_GOOGLE_CLIENT_SECRET",
           "email-code-key": "CAD_EMAIL_CODE_KEY"}
# The most bytes of a template CloudFormation takes with a request (through a bucket, 1 MB): a new stack's first
# template, its bucket alone, is sent so.
TEMPLATE_BYTES = 51_200
# The tenant a warm-up is invoked as (cad_fun/work/warm.py's TENANT: no account's id).
WARM_TENANT = "warm"
# A zip entry's time: fixed, so the package's bytes are its contents'.
_EPOCH = (1980, 1, 1, 0, 0, 0)

# What a carried module imports only as it runs and the package does not carry, by the module that imports it: each
# a line only a computer runs, or the CAD functions, whose image holds cad whole (cad_fun/work), and never one of the
# functions this package is (template.yaml: the API, the event socket, the publisher, the sweeper and the finisher).
# Why, in a few words, then the modules. A module that one of those functions does reach is carried instead, so a
# name here is a judgement, held to the code by tests/python/hosted/test_aws_package.py: every import that is not
# carried is here, and nothing here is carried or no longer imported.
_COMMAND = "the command's own run on a computer: the function reads its parsers alone (cad._mcp.catalog)"
_ENGINE = "the engine's own run, on a computer or in the CAD functions' image"
_VIEWER = "a computer's viewer service; the function answers from its own backend (cad_fun/backend.py)"
_STATE = "cad's state folder on a computer (places); the service keeps an account's settings itself"
_CHECK = "a type's own check, run by the command in its integration's environment"
RUN_ELSEWHERE: dict[str, tuple[str, tuple[str, ...]]] = {
    "cad._cli": (_COMMAND, ("cad._cli.integrations", "cad._engine.facts", "cad._engine.previous", "cad._envs",
                            "cad._envs.base", "cad._internal.streams", "cad._state.places", "cad._telemetry.recorder",
                            "cad._update.auto", "cad._update.check", "cad._update.in_use", "cad._update.launch",
                            "cad._update.plugin_catch_up")),
    "cad._cli.build": (_COMMAND, ("cad._cli.remote", "cad._cli.run", "cad._engine.workers", "cad._envs",
                                  "cad._envs.base")),
    "cad._cli.clone": (_COMMAND, ("cad._account", "cad._account.client", "cad._engine.previous")),
    "cad._cli.delete": (_COMMAND, ("cad._account", "cad._account.client", "cad._engine.client")),
    "cad._cli.document_types": (_COMMAND, ("cad._engine.addresses", "cad._engine.api", "cad._engine.readers",
                                           "cad._envs", "cad._envs.integration_env", "cad._internal.fea.operation",
                                           "cad.kicad._destination")),
    "cad._cli.engine_verbs": (_COMMAND, ("cad._account.client", "cad._cli.remote", "cad._cli.status",
                                         "cad._engine.addresses", "cad._engine.api", "cad._engine.client",
                                         "cad._engine.document", "cad._engine.previous", "cad._engine.progress",
                                         "cad._engine.readers", "cad._engine.record", "cad._engine.worker",
                                         "cad._engine.workers", "cad._envs", "cad._envs.base", "cad._state.places",
                                         "cad._update.launch", "cad._viewer.live")),
    "cad._cli.errors": (_COMMAND, ("cad._engine.client", "cad._envs.kernel_load_hint", "cad._update.auto")),
    "cad._cli.from_function": (_COMMAND, ("cad._telemetry.recorder",)),
    "cad._cli.list_": (_COMMAND, ("cad._account", "cad._account.client")),
    "cad._cli.locate": (_COMMAND, ("cad._account", "cad._account.client", "cad._engine.client")),
    "cad._cli.push": (_COMMAND, ("cad._account", "cad._account.client", "cad._engine.api", "cad._engine.document",
                                 "cad._engine.previous")),
    "cad._cli.reference": ("the docs site's reference (as_docs), never the catalogue's", ("cad._cli.integrations",)),
    "cad._cli.verbs": (_COMMAND, ("cad._cli.remote", "cad._engine.addresses")),
    "cad._documents.drawing": ("a drawing kept in a reader's folder (kept): a computer's, or the image's",
                               ("cad._engine.giving",)),
    "cad._documents.engine": ("an engine verb's operation, run by the command", ("cad._engine.api",)),
    "cad._documents.gsl": ("a GSL model's field, made on a computer: the service keeps no GSL",
                           ("cad._documents.field", "cad.omega._mesh", "cad.omega._shader")),
    "cad._documents.kernel": ("a piece kept in a reader's folder (kept: a computer's, or the image's), and an "
                              "operation run by the command", ("cad._engine.giving", "cad._internal.fea.operation",
                                                               "cad._internal.interference")),
    "cad._documents.kicad": ("a KiCad project's files, listed on a computer: the service keeps no board",
                             ("cad._viewer.kicad_project",)),
    "cad._documents.mesh": ("a GLB's files beside it, listed on a computer for a share", ("cad._engine.export.glb",)),
    "cad._documents.robot": ("a robot's files, listed on a computer: the service keeps no robot",
                             ("cad._viewer.robot_files",)),
    "cad._engine": ("a model's names and a script run as the main module: a model's process",
                    ("cad._engine.model", "cad._engine.reader")),
    "cad._engine.export": (_ENGINE, ("cad._engine.build", "cad._engine.colors", "cad._engine.document",
                                     "cad._engine.export.tree", "cad._engine.mechanism", "cad._engine.mesh",
                                     "cad._engine.previous", "cad._engine.render.stills", "cad._engine.serve",
                                     "cad._libcad")),
    "cad._engine.said": (_ENGINE, ("cad._engine.profiling", "cad._engine.refs", "cad._engine.weights")),
    "cad._engine.snapshot": (_ENGINE, ("cad._engine.addresses", "cad._engine.document", "cad._engine.formats",
                                       "cad._engine.progress", "cad._engine.readers", "cad._engine.refs",
                                       "cad._engine.render.drawing", "cad._engine.render.service",
                                       "cad._engine.render.stills")),
    "cad._internal.document_type": ("a model's call of a type's namespace: a model's process", ("cad._engine.model",)),
    "cad._internal.manufacturing": (_ENGINE, ("cad._engine.api", "cad._engine.checks", "cad._engine.worker",
                                              "cad._internal.dfm.processes", "cad._internal.integrations",
                                              "cad._internal.xml_common", "cad._state.places",
                                              "cad.build123d._dfm_check", "cad.build123d._dfm_dxf",
                                              "cad.trimesh._check")),
    "cad._internal.ranges": (_ENGINE, ("cad._engine.describe", "cad._engine.ranges", "cad._internal.integrations")),
    "cad._internal.verbs": ("the library's export and save, called by a model's script", ("cad._engine.api",)),
    "cad._share.sharing": ("a share made or read on a computer (cad push, cad clone); the service takes its rules "
                           "alone", ("cad._account", "cad._account.client", "cad._engine.client",
                                     "cad._engine.mesh_uri", "cad._engine.previous", "cad._engine.robot_model",
                                     "cad._engine.urdf_source", "cad._share.ignored", "cad._state.places",
                                     "cad.kicad._files", "cad.kicad._models3d", "cad.srdf._validation")),
    "cad._state.folder": (_STATE, ("cad._state.places",)),
    "cad._state.library": (_STATE, ("cad._state.places",)),
    "cad._state.services": ("the remote a computer's account commands reach: the function asks the API alone (a "
                            "person's feedback, forwarded)", ("cad._state.remote",)),
    "cad._state.settings": (_STATE, ("cad._state.places",)),
    "cad._telemetry.observers": ("the usage stats a computer's command and engine count",
                                 ("cad._engine.facts", "cad._engine.record", "cad._envs.base",
                                  "cad._telemetry.recorder", "cad._telemetry.send")),
    "cad._update.notices": ("the notices a computer has read and shows", ("cad._state.places", "cad._update.newest")),
    "cad._viewer.derived": ("a reader's folder, read by a computer's viewer and by the image (cad_fun/work/pieces.py)",
                            ("cad._engine.render.kept",)),
    "cad._viewer.exporting": (_VIEWER, ("cad._state.places",)),
    "cad._viewer.home": (_VIEWER, ("cad._engine.record", "cad._viewer.live")),
    "cad._viewer.http_app": (_VIEWER, ("cad._telemetry.recorder", "cad._update.auto", "cad._update.launch",
                                       "cad._update.newest", "cad._viewer.assets", "cad._viewer.clipboard",
                                       "cad._viewer.live", "cad._viewer.open_in", "cad._viewer.picker",
                                       "cad._viewer.reveal", "cad._viewer.watcher", "cad._viewer.websocket")),
    "cad._viewer.local": (_VIEWER, ("cad._telemetry.recorder", "cad._update.auto", "cad._viewer.live")),
    "cad._viewer.making": ("a reader asked for a job: a computer's, or the image's (making.once)",
                           ("cad._engine.frames", "cad._engine.readers")),
    "cad._viewer.projects": (_VIEWER, ("cad._viewer.live",)),
    "cad._viewer.response": ("a connection upgraded to a WebSocket: a function upgrades none",
                             ("cad._viewer.websocket",)),
    "cad._viewer.whats_new": ("the releases installed on a computer",
                              ("cad._compat.bridge", "cad._compat.bridge.installations", "cad._telemetry.recorder",
                               "cad._update.started")),
    "cad.dxf._check": (_CHECK, ("cad._engine.export.dxf", "cad._internal.findings", "cad._internal.validation_door",
                                "cad._internal.xml_common")),
    "cad.gsl._check": (_CHECK, ("cad._engine.api", "cad._internal.validation_door", "cad._internal.xml_common",
                                "cad.omega._check", "cad.omega._mesh")),
    "cad.kicad._export": (_CHECK, ("cad.kicad._models3d",)),
    "cad.kicad._program": (_CHECK, ("cad.kicad._models3d",)),
    "cad.kicad._schematic": (_CHECK, ("cad._internal.validation_door", "cad._internal.xml_common", "cad.kicad._files")),
    "cad.registry": ("a model's producers and an engine's check, in a model's process or a worker",
                     ("cad.build123d._producers",)),
    "cad.results": ("an FEA result's lines, printed by the command", ("cad._internal.fea.checks",)),
    "cad.srdf._check": (_CHECK, ("cad._internal.validation_door", "cad.srdf._source", "cad.srdf._validation")),
}
# The files a carried module reads beside itself, by the module: the look's environment image, which GET
# /api/look/environment answers. (The viewer's collation table is read by the folder walker alone, a computer's.)
BESIDE = {"cad._engine.render.look": ("studio.hdr",)}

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


def _imported(python: str, path: list[Path], names: tuple[str, ...] = ENTRIES) -> list[Path]:
    """Every module file the modules ``names`` import, run in ``python`` with ``path`` alone beside the standard library
    (and writing no bytecode beside them)."""
    environment = _environment(PYTHONPATH=os.pathsep.join(str(each) for each in path), PYTHONDONTWRITEBYTECODE="1")
    found = subprocess.run([python, "-c", _IMPORTS, *names], capture_output=True, text=True, env=environment,
                           cwd=tempfile.gettempdir())
    if found.returncode != 0:
        raise SystemExit(f"the function's modules do not import:\n{found.stderr}")
    return [Path(each) for each in json.loads(found.stdout)]


def _module(name: str) -> str:
    """The dotted name of the module at ``name``, a ``.py`` file's path below its source root."""
    dotted = name.removesuffix(".py").replace("/", ".")
    return dotted.removesuffix(".__init__")


def _source(module: str) -> bool:
    """Whether ``module`` is a module of the service's or of cad's source."""
    path = module.replace(".", "/")
    return any((root / f"{path}.py").is_file() or (root / path / "__init__.py").is_file() for root in (SERVICE, CAD))


def later(files: dict[str, Path]) -> list[tuple[str, int, str]]:
    """Every import of a module of cad's or the service's that a module of ``files`` (its module files, by their path
    below their source root) makes only as it runs -- inside a function, or a branch, ``if TYPE_CHECKING`` apart,
    which never runs -- of a module ``files`` does not hold: ``(importer, line, module)``."""
    held = {_module(name) for name in files if name.endswith(".py")}
    found: list[tuple[str, int, str]] = []
    for name, path in sorted(files.items()):
        if not name.endswith(".py"):
            continue
        importer = _module(name)
        package = importer if name.endswith("__init__.py") else importer.rpartition(".")[0]

        def walk(node: ast.AST, inside: bool) -> None:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.If) and ast.unparse(child.test).endswith("TYPE_CHECKING"):
                    continue
                deferred = inside or not isinstance(node, (ast.Module, ast.ClassDef))
                if deferred and isinstance(child, ast.Import):
                    named = [alias.name for alias in child.names]
                elif deferred and isinstance(child, ast.ImportFrom):
                    base = child.module or ""
                    if child.level:
                        parts = package.split(".")[:len(package.split(".")) - child.level + 1]
                        base = ".".join([*parts, *([child.module] if child.module else [])])
                    named = [base, *(f"{base}.{alias.name}" for alias in child.names
                                     if _source(f"{base}.{alias.name}"))]
                else:
                    named = []
                found.extend((importer, child.lineno, module) for module in named
                             if module.partition(".")[0] in ("cad", "cad_fun") and module not in held)
                walk(child, deferred)

        walk(ast.parse(path.read_bytes(), name), False)
    return found


def _carried(python: str) -> tuple[tuple[str, ...], dict[str, Path]]:
    """What the package carries: the modules it imports first (``ENTRIES``, and each module a carried one imports
    later but where ``RUN_ELSEWHERE`` says why not), and the files of what that imports, by their path below their
    source root."""
    names = ENTRIES
    while True:
        files = {module.relative_to(root).as_posix(): module for module in _imported(python, [SERVICE, CAD], names)
                 for root in (SERVICE, CAD) if module.is_relative_to(root)}
        wanted = sorted({module for importer, _line, module in later(files)
                         if module not in RUN_ELSEWHERE.get(importer, ("", ()))[1]})
        if not wanted:
            return names, files
        if set(wanted) & set(names):
            raise SystemExit(f"imported, these are still no module file the package can carry: {wanted}")
        names = (*names, *wanted)


def _version() -> str:
    with open(CAD.parent / "pyproject.toml", "rb") as handle:
        return tomllib.load(handle)["project"]["version"]


def package(out: Path, *, python: str | None = None) -> tuple[Path, str]:
    """The function's package, written in ``out`` as ``function.zip``: its path and SHA-256."""
    python = python or runtime_python()
    names, carried = _carried(python)
    files = {name: path.read_bytes() for name, path in carried.items()}
    for name, path in carried.items():
        for beside in BESIDE.get(_module(name), ()):
            files[f"{name.rpartition('/')[0]}/{beside}"] = (path.parent / beside).read_bytes()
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
        try:
            _imported(python, [tree], names)  # it imports with nothing beside it
        except SystemExit as failed:
            later_ones = ", ".join(names[len(ENTRIES):]) or "none"
            raise SystemExit(f"{failed}\ncarried as modules of it import them later: {later_ones} (an import no "
                             "function of the stack runs is named in RUN_ELSEWHERE instead)") from None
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


def aws(*args: str, check: bool = True, environment: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    if shutil.which("aws") is None:
        raise SystemExit("the AWS CLI (aws) is not on PATH")
    return subprocess.run(["aws", *args], capture_output=True, text=True, check=check,
                          env={**os.environ, **environment} if environment else None)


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


# --- the CAD functions' image --------------------------------------------------------------------------------------


def image(tag: str, library: Path | None = None, save: Path | None = None) -> str:
    """The CAD functions' image, built with docker as ``tag`` (the module): its id. ``save``: written there too, as
    ``docker save`` writes it, for a deploy that builds nothing (``deploy --image-archive``)."""
    library = library or LIBRARY
    if not library.is_file():
        raise SystemExit(f"no native library at {library}: packages/libcad/scripts/library.sh links it (for the image, "
                         "in the manylinux_2_28 container, as .github/actions/libcad-native does), or name one with "
                         "--library")
    if shutil.which("docker") is None:
        raise SystemExit("docker is not on PATH: the image is built with it")
    with tempfile.TemporaryDirectory(prefix="cad-fun-image-") as folder:
        context = Path(folder)
        built = subprocess.run([sys.executable, str(ROOT / "scripts" / "release" / "wheel_contents.py"), "build",
                                str(context / "wheels"), "--library", str(library), "--platform", IMAGE_PLATFORM],
                               capture_output=True, text=True, env=_environment())
        if built.returncode != 0 or not list((context / "wheels").glob("cad-*.whl")):
            raise SystemExit(f"cad's wheel was not built:\n{built.stdout}{built.stderr}")
        print(f"cad's wheel: {next((context / 'wheels').glob('cad-*.whl')).name}", flush=True)
        shutil.copytree(SERVICE, context / "service", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copy(DOCKERFILE, context / "Dockerfile")
        # One manifest, of the kind a function takes: no provenance attestation beside it.
        made = subprocess.run(["docker", "build", "--platform", "linux/amd64", "--provenance=false", "--tag", tag,
                               str(context)])
        if made.returncode != 0:
            raise SystemExit("the image was not built")
    found = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}} {{.Size}}", tag], capture_output=True,
                           text=True, check=True).stdout.split()
    print(f"the image: {tag} {found[0]} {int(found[1])} bytes", flush=True)
    if save is not None:
        save.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["docker", "save", "--output", str(save), tag], check=True)
        print(f"saved {save} ({save.stat().st_size} bytes)", flush=True)
    return found[0]


def loaded_image(archive: Path, tag: str) -> str:
    """The image an archive of ``image --save`` holds, loaded and named ``tag`` here: its id. Nothing is built."""
    if not archive.is_file():
        raise SystemExit(f"no image archive at {archive}: hosted_aws.py image --save writes one")
    if shutil.which("docker") is None:
        raise SystemExit("docker is not on PATH: the image is loaded and pushed with it")
    said = subprocess.run(["docker", "load", "--input", str(archive)], capture_output=True, text=True)
    named = re.findall(r"^Loaded image(?: ID)?: (\S+)$", said.stdout, re.M)
    if said.returncode != 0 or len(named) != 1:
        raise SystemExit(f"{archive} did not load as one image:\n{said.stdout}{said.stderr}")
    subprocess.run(["docker", "tag", named[0], tag], check=True)
    found = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}} {{.Size}}", tag], capture_output=True,
                           text=True, check=True).stdout.split()
    print(f"the image: {tag} {found[0]} {int(found[1])} bytes, loaded from {archive.name}", flush=True)
    return found[0]


def push_image(stage: str, repository: str, library: Path | None = None, archive: Path | None = None) -> str:
    """The image built (or, with ``archive``, loaded from what ``image --save`` wrote) and pushed to the stack's
    ``repository``: its name there by its digest, as the stack takes it. The registry's login is kept in a folder of
    its own, gone with this call."""
    local = f"cad-fun-{stage}:latest"
    made = loaded_image(archive, local) if archive is not None else image(local, library)
    tag = f"{repository}:{made.removeprefix('sha256:')[:16]}"
    registry = repository.split("/")[0]
    password = aws("ecr", "get-login-password").stdout
    with tempfile.TemporaryDirectory(prefix="cad-fun-docker-") as config:
        environment = {**os.environ, "DOCKER_CONFIG": config}
        subprocess.run(["docker", "login", "--username", "AWS", "--password-stdin", registry], input=password,
                       text=True, check=True, capture_output=True, env=environment)
        subprocess.run(["docker", "tag", local, tag], check=True)
        if subprocess.run(["docker", "push", "--quiet", tag], env=environment).returncode != 0:
            raise SystemExit("the image was not pushed")
    subprocess.run(["docker", "rmi", tag], capture_output=True)
    digest = aws("ecr", "describe-images", "--repository-name", repository.split("/", 1)[1], "--image-ids",
                 f"imageTag={tag.rsplit(':', 1)[1]}", "--query", "imageDetails[0].imageDigest", "--output",
                 "text").stdout.strip()
    print(f"pushed {repository}@{digest}", flush=True)
    return f"{repository}@{digest}"


def _empty_repository(stage: str) -> None:
    """Every image of the stage's repository deleted (none where there is no repository)."""
    listed = aws("ecr", "list-images", "--repository-name", stack(stage), "--query", "imageIds[*]", "--output", "json",
                 check=False)
    images = json.loads(listed.stdout) if listed.returncode == 0 and listed.stdout.strip() else []
    for start in range(0, len(images), 100):
        aws("ecr", "batch-delete-image", "--repository-name", stack(stage), "--image-ids",
            json.dumps(images[start:start + 100]))


def _code(line: str) -> str:
    """A template's line without the comment at its end: what precedes a ``#`` that follows a space outside a quoted
    scalar (YAML's own rule for where a comment begins)."""
    quote, at = "", 0
    while at < len(line):
        character = line[at]
        if quote == "'" and line[at:at + 2] == "''" or quote == '"' and character == "\\":
            at += 1  # a quote doubled in a single-quoted scalar, an escape in a double-quoted one: the next is its
        elif quote:
            if character == quote:
                quote = ""
        elif character in "'\"" and (at == 0 or line[at - 1] in " [{,:"):
            quote = character  # a quote opens a scalar only where one may begin
        elif character == "#" and at and line[at - 1] in " \t":
            return line[:at].rstrip()
        at += 1
    return line.rstrip()


def compact(text: str) -> str:
    """A template without what only its reader needs: its blank lines and its comments, a line's own and one at a
    line's end. A block scalar's lines (after ``|`` or ``>``: a CloudFront function's code, a description) are the
    template's, and stay as they are. What CloudFormation reads of it is the same."""
    kept: list[str] = []
    block: int | None = None  # the indent of the line that opened the block scalar being read
    for line in text.splitlines():
        indent = len(line) - len(line.lstrip(" "))
        if block is not None:
            if not line.strip() or indent > block:
                kept.append(line)
                continue
            block = None
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        line = _code(line)
        if re.search(r"(?:^|[\s:])[|>][+-]?\d?$", line):
            block = indent
        kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept) + "\n"


def first(text: str) -> str:
    """A template cut to its bucket: every top-level section as it is, but ``Resources`` and ``Outputs``, which keep
    their ``Bucket`` alone. What a new stage's stack is made as; the whole template then changes nothing of it."""
    kept: list[str] = []
    section, keeping = "", True
    for line in text.splitlines():
        if line[:1] not in (" ", ""):
            section, keeping = line.split(":")[0], True
        elif section in ("Resources", "Outputs") and line.startswith("  ") and line[2:3] != " ":
            keeping = line.rstrip() == "  Bucket:"
        if keeping:
            kept.append(line)
    return "\n".join(kept) + "\n"


_BOUNDARIES: dict[str, str] = {}


def boundary(stage: str) -> str:
    """The managed policy the stage's roles are held within (the module), by its ARN: the account's
    ``cad-fun-<stage>-boundary``, or "" where it holds none."""
    if stage not in _BOUNDARIES:
        caller = aws("sts", "get-caller-identity", "--query", "Arn", "--output", "text").stdout.strip().split(":")
        arn = f"arn:{caller[1]}:iam::{caller[4]}:policy/{stack(stage)}-boundary"
        found = aws("iam", "get-policy", "--policy-arn", arn, check=False)
        if found.returncode != 0 and "NoSuchEntity" not in found.stderr:
            raise SystemExit(f"whether the stage has a boundary could not be read:\n{found.stderr.strip()}")
        _BOUNDARIES[stage] = arn if found.returncode == 0 else ""
    return _BOUNDARIES[stage]


def _deploy_stack(stage: str, key: str = "", digest: str = "", bucket: str = "", **more: str | None) -> None:
    print(f"deploying {stack(stage)}{' (its bucket)' if not bucket else ''} ...", flush=True)
    given = [f"Stage={stage}", f"CodeKey={key}", f"CodeDigest={digest}", f"Boundary={boundary(stage)}",
             *(f"{name}={value}" for name, value in more.items() if value is not None)]
    with tempfile.TemporaryDirectory(prefix="cad-fun-parameters-") as folder:
        # The parameters from a file of the owner's alone: the origin secret among them is never a command's argument.
        overrides = Path(folder, "parameters.json")
        _write_secret(overrides, json.dumps(given))
        template = Path(folder, "template.yaml")
        sent = compact(TEMPLATE.read_text(encoding="utf-8"))
        # A stack with no bucket yet is made of its bucket alone, which a call takes; once the bucket is there the
        # template goes through it (under deploy/, deleted in a month): a template sent in the call is held to
        # 51,200 bytes, and the whole one is over that.
        template.write_text(sent if bucket else first(sent), encoding="utf-8")
        through = ["--s3-bucket", bucket, "--s3-prefix", "deploy/templates"] if bucket else []
        made = subprocess.run(["aws", "cloudformation", "deploy", "--stack-name", stack(stage),
                               "--template-file", str(template), *through, "--capabilities", "CAPABILITY_IAM",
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


def warm(stage: str) -> None:
    """Each CAD function of the stage asked to run once (the module), and how long each took."""
    found = outputs(stage) or {}
    if "BuildFunction" not in found:
        raise SystemExit(f"{stack(stage)} has no CAD functions: deploy --image makes them")
    for which in ("BuildFunction", "ReadFunction"):
        began = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="cad-fun-warm-") as folder:
            said, sent = Path(folder, "answer.json"), Path(folder, "asked.json")
            sent.write_text('{"warm": true}', encoding="utf-8")
            # Asked once and waited for: a warm-up that is slow is not asked again beside itself.
            asked = aws("lambda", "invoke", "--function-name", found[which], "--tenant-id", WARM_TENANT,
                        "--payload", f"fileb://{sent}", "--cli-read-timeout", "0", "--cli-connect-timeout", "10",
                        str(said), check=False, environment={"AWS_MAX_ATTEMPTS": "1"})
            answer = json.loads(said.read_text(encoding="utf-8")) if said.is_file() and said.stat().st_size else {}
        took = time.monotonic() - began
        if asked.returncode != 0 or not isinstance(answer, dict) or answer.get("built") is not True \
                or answer.get("read") is False:
            raise SystemExit(f"{found[which]} was not warmed after {took:.1f} s: "
                             f"{(asked.stderr or json.dumps(answer))[-800:]}")
        print(f"warmed {found[which]} in {took:.1f} s (its build {answer.get('build')} s"
              + (f", its inspect {answer['inspect']} s" if "inspect" in answer else "")
              + f"; a {'new' if answer.get('cold') is not False else 'running'} instance)", flush=True)


# --- a stage's own domain ----------------------------------------------------------------------------------------

# Where CloudFront reads certificates from, whatever the stage's region.
CERTIFICATE_REGION = "us-east-1"
# The certificates' key types a lookup lists (ACM lists RSA_2048 alone unless asked), each one CloudFront takes.
_KEY_TYPES = "keyTypes=RSA_2048,EC_prime256v1"
# What a certificate's status says to do next.
_LIVE = ("ISSUED", "PENDING_VALIDATION")


def _host(name: str) -> str:
    """A stage's own host: one DNS name, lower-case, no scheme, no path (the template's ``Domain``)."""
    name = name.strip().lower().rstrip(".")
    if not re.fullmatch(r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", name):
        raise argparse.ArgumentTypeError(f"{name!r} is no host's name: say it as example.com, with no scheme or path")
    return name


def _api(address: str) -> str:
    """The base of the project's API a stage's feedback goes to: one https address, no trailing slash (the
    template's ``ApiUrl``)."""
    address = address.strip().rstrip("/")
    if not re.fullmatch(r"https://[^\s/]+(/[^\s]*)?", address):
        raise argparse.ArgumentTypeError(f"{address!r} is no API's base: say it as https://api.example.com/v1")
    return address


def _json(found: subprocess.CompletedProcess) -> dict:
    return json.loads(found.stdout) if found.stdout.strip() else {}


def certificates(domain: str, former: tuple[str, ...] = ()) -> list[dict]:
    """The account's certificates of ``domain`` in us-east-1 (ACM's summaries) that name every host of ``former``
    too, the issued first, then the pending."""
    found = _json(aws("acm", "list-certificates", "--region", CERTIFICATE_REGION, "--includes", _KEY_TYPES,
                      "--output", "json"))
    mine = [each for each in found.get("CertificateSummaryList", []) if each.get("DomainName") == domain
            and set(former) <= set(each.get("SubjectAlternativeNameSummaries") or ())]
    return sorted(mine, key=lambda each: (_LIVE + (each.get("Status"),)).index(each.get("Status")))


def _described_certificate(arn: str) -> dict:
    return _json(aws("acm", "describe-certificate", "--region", CERTIFICATE_REGION, "--certificate-arn", arn,
                     "--output", "json")).get("Certificate", {})


def _named(domain: str, former: tuple[str, ...]) -> str:
    """The command's words for a domain and its former hosts."""
    return " ".join([f"--domain {domain}", *(f"--former {each}" for each in former)])


def issued_certificate(stage: str, domain: str, former: tuple[str, ...] = (), *, tool: str = "hosted_aws.py") -> str:
    """The ARN of ``domain``'s issued certificate, one that names every host of ``former`` too; refuses, saying what
    is missing, where it has none (``tool``: the deploy script whose ``certificate`` requests one)."""
    found = certificates(domain, former)
    issued = next((each for each in found if each.get("Status") == "ISSUED"), None)
    if issued is not None:
        return issued["CertificateArn"]
    asked = f"scripts/deploy/{tool} certificate --stage {stage} {_named(domain, former)}"
    names = " and ".join([domain, *former])
    pending = next((each for each in found if each.get("Status") == "PENDING_VALIDATION"), None)
    if pending is not None:
        raise SystemExit(f"the certificate of {names} is not issued yet: ACM waits for its validation record at the "
                         f"DNS host ({asked} prints it and says when it is issued); deploy again once it is")
    raise SystemExit(f"there is no certificate of {names} in {CERTIFICATE_REGION}: {asked} requests one")


def certificate(stage: str, domain: str, former: tuple[str, ...] = (), *, wait: float = 60.0, sleep=time.sleep,
                service: str = "cad-fun") -> dict:
    """``domain``'s certificate (the module), which names every host of ``former`` too, requested where the account
    has none that is issued or pending: what it is, and the records to create, one for each name. ``service`` is
    the tag a requested one carries: the stack it is for."""
    found = [each for each in certificates(domain, former) if each.get("Status") in _LIVE]
    requested = not found
    if requested:
        names = hashlib.sha256(",".join([domain, *former]).encode()).hexdigest()
        token = re.sub(r"[^a-z0-9]", "", f"cadfun{stage}{domain}" if not former else f"cadfun{stage}{names}")[:32]
        also = ["--subject-alternative-names", *former] if former else []
        arn = _json(aws("acm", "request-certificate", "--region", CERTIFICATE_REGION, "--domain-name", domain, *also,
                        "--validation-method", "DNS", "--key-algorithm", "RSA_2048", "--idempotency-token", token,
                        "--tags", f"Key=service,Value={service}", f"Key=stage,Value={stage}",
                        "--output", "json"))["CertificateArn"]
    else:
        arn = found[0]["CertificateArn"]
    # ACM names the validation record a few seconds after a request: asked again until it does.
    until = time.monotonic() + wait
    while True:
        described = _described_certificate(arn)
        options = described.get("DomainValidationOptions") or []
        named = bool(options) and all(each.get("ResourceRecord") for each in options)
        if named or described.get("Status") != "PENDING_VALIDATION" or time.monotonic() >= until:
            break
        sleep(2)
    status = described.get("Status", "unknown")
    records = [{"type": each["ResourceRecord"]["Type"], "name": each["ResourceRecord"]["Name"].rstrip("."),
                "value": each["ResourceRecord"]["Value"].rstrip(".")}
               for each in options if each.get("ResourceRecord")]
    if status == "ISSUED":
        then = (f"issued: deploy --stage {stage} {_named(domain, former)}; keep the validation record, which ACM "
                "renews the certificate by")
    elif status == "PENDING_VALIDATION":
        then = ("create each record at the DNS host, as given and DNS only (not proxied), then run this again: it "
                "says ISSUED once ACM has seen it, usually within minutes")
    else:
        then = f"{status}: this certificate will not be issued; delete it in ACM ({CERTIFICATE_REGION}) and run this again"
    said = {"domain": domain, **({"former": list(former)} if former else {}), "certificate": arn,
            "region": CERTIFICATE_REGION, "status": status, "requested": requested, "records": records, "next": then}
    print(json.dumps(said, indent=2))
    return said


def mail(stage: str, domain: str) -> dict:
    """``domain``'s SES identity in the stage's region (the module), made where there is none, with Easy DKIM: its
    records, whether it is verified, and whether the account is still in SES's sandbox."""
    found = aws("sesv2", "get-email-identity", "--email-identity", domain, "--output", "json", check=False)
    made = False
    if found.returncode != 0:
        if "NotFoundException" not in found.stderr:
            raise SystemExit(f"SES's identity of {domain} could not be read: {found.stderr.strip()[-400:]}")
        aws("sesv2", "create-email-identity", "--email-identity", domain, "--tags", "Key=service,Value=cad-fun",
            f"Key=stage,Value={stage}", "--output", "json")
        made = True
        found = aws("sesv2", "get-email-identity", "--email-identity", domain, "--output", "json")
    identity = _json(found)
    dkim = identity.get("DkimAttributes") or {}
    records = [{"type": "CNAME", "name": f"{token}._domainkey.{domain}", "value": f"{token}.dkim.amazonses.com"}
               for token in dkim.get("Tokens") or ()]
    account = _json(aws("sesv2", "get-account", "--output", "json"))
    sandbox = not account.get("ProductionAccessEnabled", False)
    verified = bool(identity.get("VerifiedForSendingStatus"))
    then = []
    if not verified:
        then.append("create each record at the DNS host, as given and DNS only (not proxied), then run this again: "
                    "SES verifies the domain once it sees them, usually within an hour")
    if sandbox:
        then.append("the account is in SES's sandbox, which mails verified addresses alone: the owner asks AWS for "
                    "production access before anyone else is mailed a code")
    if verified and not sandbox:
        then.append(f"ready: deploy --stage {stage} --mail-from login@{domain}")
    said = {"domain": domain, "made": made, "verified": verified, "dkim": dkim.get("Status", "unknown"),
            "records": records, "sandbox": sandbox, "next": "; ".join(then)}
    print(json.dumps(said, indent=2))
    return said


def deploy(stage: str, origin: str | None = None, mail_from: str | None = None, with_image: bool = False,
           library: Path | None = None, sweep_grace: int | None = None, reports_to: str | None = None,
           api_concurrency: int | None = None, domain: str | None = None, no_domain: bool = False,
           account_bytes: int | None = None, image_archive: Path | None = None,
           packaged: Path | None = None, former: tuple[str, ...] = (), api: str | None = None,
           no_api: bool = False) -> None:
    if former and not domain:
        raise SystemExit("--former names hosts beside the stage's domain: give --domain too")
    if image_archive is not None and not with_image:
        raise SystemExit("--image-archive is the image --image deploys: give both")
    if packaged is not None and not packaged.is_file():
        raise SystemExit(f"no package at {packaged}: hosted_aws.py package writes one")
    # The domain first: a deploy that names one whose certificate is not issued stops before anything is changed.
    certificate_arn = issued_certificate(stage, domain, former) if domain else None
    if outputs(stage) is None:
        _deploy_stack(stage)
    found = outputs(stage) or {}
    bucket = found["Bucket"]
    image_uri = None  # as the stack has it
    if with_image:
        if "ImagesRepository" not in found:  # a stack with no repository yet: that first, the rest as it is
            _deploy_stack(stage, parameter(stage, "CodeKey"), parameter(stage, "CodeDigest"), bucket)
            found = outputs(stage) or {}
        image_uri = push_image(stage, found["ImagesRepository"], library, image_archive)
    with tempfile.TemporaryDirectory(prefix="cad-fun-deploy-") as folder:
        target, digest = ((packaged, hashlib.sha256(packaged.read_bytes()).hexdigest()) if packaged is not None
                          else package(Path(folder)))
        key = f"deploy/function-{digest}.zip"
        print(f"the function's package: {target.stat().st_size} bytes, {digest}", flush=True)
        aws("s3api", "put-object", "--bucket", bucket, "--key", key, "--body", str(target))
    host = formerly = None  # the domain, and the hosts before it, as the stack has them
    if domain:
        host, formerly, origin = domain, ",".join(former), origin or f"https://{domain}"
    elif no_domain:  # back to CloudFront's own address
        host, formerly, certificate_arn = "", "", ""
        origin = origin or found.get("DistributionAddress") or found.get("Address", "")
    origin = origin or parameter(stage, "Origin") or found.get("Address", "")
    vouch = origin_secret(stage)
    grace = str(sweep_grace) if sweep_grace is not None else None
    concurrency = str(api_concurrency) if api_concurrency is not None else None
    _deploy_stack(stage, key, digest, bucket, Origin=origin, MailFrom=mail_from, OriginSecret=vouch, ImageUri=image_uri,
                  SweepGraceSeconds=grace, ReportsTo=reports_to, ApiConcurrency=concurrency, Domain=host,
                  FormerDomains=formerly, CertificateArn=certificate_arn,
                  AccountBytes=str(account_bytes) if account_bytes is not None else None,
                  ApiUrl=api if api else "" if no_api else None)
    address = (outputs(stage) or {}).get("Address")
    if not origin and address:  # a stack made new: CloudFront's address, known now
        _deploy_stack(stage, key, digest, bucket, Origin=address, OriginSecret=vouch)
    print(json.dumps(outputs(stage), indent=2))
    if mail_from and boundary(stage):
        print(f"the stage's boundary lets its roles mail from the address its role's stack was given (MailFrom): "
              f"that must be {mail_from} too", flush=True)
    names_closed(stage)
    if with_image:
        warm(stage)


def names_closed(stage: str) -> None:
    """The CAD functions' network answers no name where its DNS Firewall cannot be asked (it fails closed, as a
    network is made), read from AWS itself: a deploy fails where it is not so. Nothing in the stack holds the
    setting (CloudFormation's resource for it takes no network's own value), so one set open by hand is found here
    and nowhere else."""
    network = (outputs(stage) or {}).get("WorkNetwork")
    if not network:
        return  # a stack with no CAD functions has no network
    found = aws("route53resolver", "get-firewall-config", "--resource-id", network, "--query",
                "FirewallConfig.FirewallFailOpen", "--output", "text").stdout.strip()
    if found != "DISABLED":
        raise SystemExit(f"the CAD functions' network ({network}) does not fail closed: its DNS Firewall's fail-open "
                         f"setting is {found or 'unread'}, and while the firewall cannot be asked its resolver answers "
                         "every name. Set it back (aws route53resolver update-firewall-config --resource-id "
                         f"{network} --firewall-fail-open DISABLED) and find out who changed it.")
    print(f"the CAD functions' network ({network}) fails closed", flush=True)


def delete(stage: str) -> None:
    if stage == "production":
        raise SystemExit("production is not deleted by this command")
    found = outputs(stage)
    if found is None:
        print(f"there is no stack {stack(stage)}")
    else:
        aws("s3", "rm", f"s3://{found['Bucket']}", "--recursive", "--only-show-errors")
        _empty_repository(stage)
        aws("cloudformation", "delete-stack", "--stack-name", stack(stage))
        aws("cloudformation", "wait", "stack-delete-complete", "--stack-name", stack(stage))
        print(f"deleted {stack(stage)}")
    # The origin secret the deploy made, which no stack owns: gone with the stage, and where a stack was deleted
    # without it. What ``secrets`` put under the stage's path is the operator's, and stays.
    name = f"/cad-fun/{stage}/origin-secret"
    gone = aws("ssm", "delete-parameter", "--name", name, check=False)
    if gone.returncode == 0:
        print(f"deleted {name}")
    elif "ParameterNotFound" not in gone.stderr:
        raise SystemExit(f"{name} was not deleted (ssm delete-parameter refused)")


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
    # The moderation table too: what a takedown withholds is withheld from the operator's own changes.
    tables = Tables(found["AccountsTable"], found["DocumentsTable"], found["FeedTable"], found["TokensTable"],
                    found.get("ModerationTable", ""))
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


#: Beside a built site's files: the origin it was built for (no file of the site: ``site.json`` lists those).
SITE_ORIGIN = "ORIGIN"


def site_build(origin: str, out: Path, viewer: Path, app: Path, docs: Path | None = None,
               only: str | None = None) -> None:
    """The static site built for ``origin`` into ``out`` (the module), with Node and no AWS credential: the docs
    site's export built for that origin first, unless ``docs`` is one already built for it. ``only``: ``docs``, the
    project's site alone."""
    if shutil.which("node") is None:
        raise SystemExit("Node (node) is not on PATH: the static site is built with it")
    origin = origin.rstrip("/")
    if docs is None:
        docs = DOCS_EXPORT
        exported = subprocess.run(["npm", "run", "build:docs"], cwd=ROOT,
                                  env={**os.environ, DOCS_ORIGIN: origin, "NEXT_TELEMETRY_DISABLED": "1"})
        if exported.returncode != 0:
            raise SystemExit("the docs site was not built")
    built = subprocess.run(["node", str(SITE_BUILD), "--origin", origin, "--out", str(out), "--docs", str(docs),
                            "--viewer", str(viewer), "--app", str(app), *(["--only", only] if only else [])])
    if built.returncode != 0:
        raise SystemExit("the static site was not built")
    Path(out, SITE_ORIGIN).write_text(origin + "\n", encoding="utf-8")


def site(stage: str, viewer: Path, app: Path, origin: str | None = None, built: Path | None = None,
         docs: Path | None = None) -> None:
    """The stage's static site built and put in its bucket (the module); with ``built``, what ``site-build`` left
    there is put, and nothing is built."""
    found = outputs(stage)
    if found is None:
        raise SystemExit(f"there is no stack {stack(stage)}")
    origin = (origin or parameter(stage, "Origin") or found.get("Address", "")).rstrip("/")
    with tempfile.TemporaryDirectory(prefix="cad-fun-site-") as folder:
        if built is None:
            site_build(origin, Path(folder), viewer, app, docs)
        else:
            folder = str(built)
            made_for = Path(folder, SITE_ORIGIN).read_text(encoding="utf-8").strip() \
                if Path(folder, SITE_ORIGIN).is_file() else ""
            if made_for != origin:
                raise SystemExit(f"{built} was built for {made_for or 'no origin'}, and the stage's origin is {origin}: "
                                 "build it again for that one (site-build --origin)")
        listed = json.loads(Path(folder, "site.json").read_text(encoding="utf-8"))
        # What a page names first, then the pages: a page put never names a file not there yet.
        pages = [each for each in listed if each["type"].startswith("text/html")]
        files = [each for each in listed if not each["type"].startswith("text/html")]

        def put(each: dict) -> None:
            aws("s3api", "put-object", "--bucket", found["Bucket"], "--key", f"site/{each['path']}",
                "--body", str(Path(folder, each.get("file", each["path"]))), "--content-type", each["type"],
                "--cache-control", each["cache"])

        for group in (files, pages):
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(put, group))
        size = sum(Path(folder, each.get("file", each["path"])).stat().st_size for each in listed)
    print(f"put {len(listed)} files ({size} bytes) in site/ for {origin}", flush=True)
    forget_site(stage)


def forget_site(stage: str) -> None:
    """The distribution's copies of the site forgotten, so a file put again under its name (an icon, a logo: kept a
    day by whoever read it) is read anew from the bucket at once. A file named by its content is a new name when it
    changes, and a page is asked again each time: neither needs it, and one path covers all (``/*``, one of the
    invalidation paths CloudFront gives a month without charge)."""
    distribution = aws("cloudformation", "describe-stack-resource", "--stack-name", stack(stage),
                       "--logical-resource-id", "Distribution", "--query",
                       "StackResourceDetail.PhysicalResourceId", "--output", "text", check=False)
    if distribution.returncode != 0 or not distribution.stdout.strip():
        print(f"the distribution's copies were not forgotten: {distribution.stderr.strip() or 'no Distribution'}",
              flush=True)
        return
    aws("cloudfront", "create-invalidation", "--distribution-id", distribution.stdout.strip(), "--paths", "/*",
        "--output", "json")
    print("the distribution forgets its copies of the site (/*)", flush=True)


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
    return moderation, found, _boto3().client("sts").get_caller_identity()["Arn"]


def _document_named(given: str) -> str:
    """A document's id, given itself or by its link (``.../p/<id>``)."""
    from cad_fun.reports import document_of

    found = given if re.fullmatch(r"[0-9a-f-]{36}", given) else document_of(given)
    if not found:
        raise SystemExit(f"{given} is no document's id or link")
    return found


def _printed(value) -> None:
    """``value`` as JSON for the operator's terminal: any control or format character escaped (JSON escapes C0's;
    C1's, such as U+009B, and the bidi overrides are escaped here too), so nothing a reporter typed acts on it."""
    text = json.dumps(value, indent=2, default=str, ensure_ascii=False)
    print("".join(f"\\u{ord(char):04x}" if char not in "\n" and unicodedata.category(char) in ("Cc", "Cf", "Zl", "Zp")
                  else char for char in text))


def _report_shown(report: dict, address: str) -> dict:
    """A report as the operator is shown it: its document's link the service's own, built from the id, never the
    address the reporter gave."""
    document = report.get("document")
    return {**report, "link": f"{address.rstrip('/')}/p/{document}" if document else None}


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
            _printed(_report_shown(report, found.get("Address", "")))
        elif command == "reports":
            _printed([_report_shown(each, found.get("Address", "")) for each in moderation.reports(arguments.most)])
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
                                     "docstring, and apps/hosted/README.md.")
    commands = parser.add_subparsers(dest="command", required=True)
    packaged = commands.add_parser("package", help="build the function's package")
    packaged.add_argument("--out", type=Path, default=ROOT / "tmp" / "hosted-aws")
    imaged = commands.add_parser("image", help="build the CAD functions' container image")
    imaged.add_argument("--library", type=Path, help="the native library cad's wheel is built around")
    imaged.add_argument("--tag", default="cad-fun:latest", help="the image's name here")
    imaged.add_argument("--save", type=Path, metavar="FILE", help="write the image there too, as docker save does")
    rendered = commands.add_parser("site-build", help="build the static site for an origin, with no AWS credential")
    rendered.add_argument("--origin", required=True, help="the origin the pages name (https://<host>)")
    rendered.add_argument("--out", type=Path, required=True, help="where the site is written")
    rendered.add_argument("--docs", type=Path, metavar="DIR",
                          help="the docs site's export, built for the origin already; built here without")
    rendered.add_argument("--viewer", type=Path, default=ROOT / "apps" / "web" / "dist")
    rendered.add_argument("--app", type=Path, default=ROOT / "apps" / "mcp" / "dist")
    rendered.add_argument("--only", choices=["docs"], help="the project's site alone: no service page, no viewer")
    for name, text in (("deploy", "package, then make or change the stage's stack"),
                       ("warm", "ask each CAD function to run once, so its image is read before an account waits"),
                       ("delete", "empty the stage's bucket and repository and delete its stack (not production)"),
                       ("secrets", "put sign-in's secrets from the environment (never printed)"),
                       ("token", "make a personal token of an email's account, written to a file"),
                       ("session", "sign an email in as a browser, its cookie written to a file (not production)"),
                       ("end", "end the session or personal token a file holds, and delete the file"),
                       ("site", "build the static site and put it in the stage's bucket"),
                       ("certificate", "find or request a host's certificate (us-east-1), and print its DNS record"),
                       ("mail", "make a host's SES identity (Easy DKIM), and print its DNS records and standing"),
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
            command.add_argument("--image", action="store_true",
                                 help="build the CAD functions' image, push it and deploy the functions with it")
            command.add_argument("--library", type=Path, help="with --image: the native library cad's wheel is built around")
            command.add_argument("--image-archive", type=Path, metavar="FILE",
                                 help="with --image: the image as image --save wrote it, loaded and not built")
            command.add_argument("--package", type=Path, metavar="FILE",
                                 help="the function's package as package wrote it, uploaded and not built")
            command.add_argument("--origin", help="the service's origin; CloudFront's address by default")
            command.add_argument("--mail-from", help="the address sign-in codes are mailed from")
            command.add_argument("--sweep-grace", type=int, metavar="SECONDS",
                                 help="how old unnamed bytes must be before the sweep takes them (a day by default)")
            command.add_argument("--api-concurrency", type=int, metavar="N",
                                 help="the API function's reserved concurrency (50 by default; 0 reserves none)")
            command.add_argument("--account-bytes", type=int, metavar="N",
                                 help="what an account's documents may hold together, in bytes (no ceiling by "
                                      "default, which 0 says too)")
            command.add_argument("--reports-to", metavar="ADDRESS", help="the address a new report is mailed to")
            placed = command.add_mutually_exclusive_group()
            placed.add_argument("--domain", type=_host, metavar="HOST",
                                help="put the stage on its own host, whose certificate is issued (certificate)")
            placed.add_argument("--no-domain", action="store_true", help="take the stage back to CloudFront's address")
            fed = command.add_mutually_exclusive_group()
            fed.add_argument("--api", type=_api, metavar="URL",
                             help="the base of the project's API this stage sends feedback to (its own)")
            fed.add_argument("--no-api", action="store_true", help="send no feedback: the stage offers none")
        if name in ("certificate", "mail"):
            command.add_argument("--domain", required=True, type=_host, metavar="HOST", help="the stage's own host")
        if name in ("certificate", "deploy"):
            command.add_argument("--former", type=_host, metavar="HOST", action="append", default=[],
                                 help="a host the site answered at before, sent on to the domain (as often as there are)")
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
            command.add_argument("--docs", type=Path, metavar="DIR",
                                 help="the docs site's export, built for the origin already; built here without")
            command.add_argument("--viewer", type=Path, default=ROOT / "apps" / "web" / "dist")
            command.add_argument("--app", type=Path, default=ROOT / "apps" / "mcp" / "dist")
            command.add_argument("--built", type=Path, metavar="DIR",
                                 help="what site-build left: put it, and build nothing")
        if name == "seed":
            command.add_argument("--account", required=True)
            command.add_argument("--document", help="the account's document these files are the next version of")
            command.add_argument("files", nargs="+")
    arguments = parser.parse_args(argv)
    if arguments.command == "package":
        target, digest = package(arguments.out)
        print(f"{target} {target.stat().st_size} bytes sha256 {digest}")
    elif arguments.command == "image":
        image(arguments.tag, arguments.library, arguments.save)
    elif arguments.command == "site-build":
        site_build(arguments.origin, arguments.out, arguments.viewer, arguments.app, arguments.docs, arguments.only)
    elif arguments.command == "deploy":
        deploy(arguments.stage, arguments.origin, arguments.mail_from, arguments.image, arguments.library,
               arguments.sweep_grace, arguments.reports_to, arguments.api_concurrency, arguments.domain,
               arguments.no_domain, arguments.account_bytes, arguments.image_archive, arguments.package,
               tuple(arguments.former), arguments.api, arguments.no_api)
    elif arguments.command == "certificate":
        certificate(arguments.stage, arguments.domain, tuple(arguments.former))
    elif arguments.command == "mail":
        mail(arguments.stage, arguments.domain)
    elif arguments.command == "warm":
        warm(arguments.stage)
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
        site(arguments.stage, arguments.viewer, arguments.app, arguments.origin, arguments.built, arguments.docs)
    elif arguments.command in ("reports", "actions", "takedown", "restore", "suspend", "unsuspend"):
        moderate(arguments)
    else:
        seed(arguments.stage, arguments.account, arguments.files, arguments.document)
    return 0


if __name__ == "__main__":
    sys.exit(main())
