"""Who may change a stage of the hosted service on AWS, and with what: the deploy workflow's jobs
(.github/workflows/deploy-hosted-aws.yml), the role they take (apps/hosted/deploy-role.yaml), the boundary every
role of the stack is held within, and the deploy script's forms that build nothing
(scripts/deploy/hosted_aws.py). Read as text, as the files are written: no AWS call is made."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.paths import REPO_ROOT
from tests.python.support.tmp_root import temporary_directory

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "deploy-hosted-aws.yml"
ROLE = REPO_ROOT / "apps" / "hosted" / "deploy-role.yaml"
TEMPLATE = REPO_ROOT / "apps" / "hosted" / "template.yaml"
SCRIPT = REPO_ROOT / "scripts" / "deploy" / "hosted_aws.py"

# What gives a role its powers: each is the deploy role's only on a role held within the stage's boundary.
GIVES = ("iam:CreateRole", "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:PutRolePermissionsBoundary")
# The statements over every resource of the account, and why each cannot name the stage's (the role file's top).
ACCOUNT_WIDE = {
    "Templates": "a template checked and the caller's own identity name no resource",
    "TheAccountsLimits": "the account's limits, read",
    "TheLogsRead": "log groups described by a prefix",
    "TheCertificate": "the certificates' list, read",
    "TheStreamsReader": "a mapping's id is Lambda's: held to the stage's functions by lambda:FunctionArn",
    "CloudFrontMakes": "making names nothing that exists yet",
    "TheRegistrysLogin": "the registry's login names no repository",
    "TheNetwork": "ids of EC2's: held to the stack's by its tag",
    "TheNetworksEndpoint": "an id of EC2's: held to S3's gateway and the stack's network",
    "TheNetworksNames": "ids of Route 53's: held to the stack's by its tag",
    "TheNetworksNamesClosed": "one read of a network's setting, by an id of Route 53's that carries no tag",
}
# The service each kind of resource the template makes is changed through, as a policy names it.
SERVICES = {"S3": "s3", "DynamoDB": "dynamodb", "Lambda": "lambda", "IAM": "iam", "Logs": "logs",
            "ApiGatewayV2": "apigateway", "CloudFront": "cloudfront", "SNS": "sns", "Events": "events", "ECR": "ecr",
            "EC2": "ec2", "Route53Resolver": "route53resolver"}


def _statements(text: str) -> dict[str, str]:
    """Each statement of the file's policies, by its Sid: its lines."""
    found = {}
    for block in re.split(r"(?m)^ +- Sid: ", text)[1:]:
        sid = re.match(r"\w+", block).group(0)
        assert sid not in found, sid
        first, _, rest = block.partition("\n")
        found[sid] = first + "\n" + re.split(r"(?m)^(?:  \w|\w|  #)", rest)[0]
    return found


def _jobs(text: str) -> dict[str, str]:
    body = text.split("\njobs:\n", 1)[1]
    names = re.findall(r"(?m)^  ([a-z][\w-]*):$", body)
    parts = re.split(r"(?m)^  [a-z][\w-]*:$", body)[1:]
    return dict(zip(names, parts, strict=True))


def _script():
    spec = importlib.util.spec_from_file_location("hosted_aws_deploy", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WorkflowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.jobs = _jobs(self.text)

    def test_what_builds_holds_no_credential_and_what_holds_one_builds_nothing(self) -> None:
        self.assertEqual(list(self.jobs), ["build", "deploy", "site", "publish"])
        top = self.text.split("\njobs:\n", 1)[0]
        self.assertNotIn("id-token", re.sub(r"(?m)^#.*$", "", top))  # no job has the token unless it says so
        credentialed = {name for name, job in self.jobs.items() if "configure-aws-credentials" in job}
        self.assertEqual(credentialed, {"deploy", "publish"})
        for name, job in self.jobs.items():
            with self.subTest(job=name):
                if name in credentialed:
                    self.assertRegex(job, r"(?m)^    environment: hosted-aws-")
                    self.assertRegex(job, r"(?m)^      id-token: write")
                    # Nothing installed, built or fetched beside the repository and what the build jobs left.
                    for word in ("npm ", "setup-deps", "setup-uv", "uv ", "pip ", "libcad-", "docker build",
                                 "hosted_aws.py image", "hosted_aws.py package", "site-build", "setup-node",
                                 "setup-python"):
                        self.assertNotIn(word, job)
                    runs = re.findall(r"(?m)^        run: (?:[>|]-?\n)?((?:.+\n)+?)(?=\n|      - |\Z)", job)
                    self.assertTrue(runs)
                    uses = set(re.findall(r"uses: (\S+)", job))
                    self.assertEqual({each.split("@")[0] for each in uses},
                                     {"actions/checkout", "actions/download-artifact",
                                      "aws-actions/configure-aws-credentials"})
                else:
                    self.assertNotIn("id-token", job)
                    self.assertNotRegex(job, r"(?m)^    environment:")
                    self.assertNotIn("vars.AWS_", job)
                    self.assertNotIn("aws ", re.sub(r"(?m)^\s*#.*$", "", job))
        # What the credentialed jobs deploy is what the others built, handed over.
        self.assertIn('--package "$RUNNER_TEMP/package/function.zip"', self.jobs["deploy"])
        self.assertIn('--image --image-archive "$RUNNER_TEMP/image/cad-fun.tar"', self.jobs["deploy"])
        self.assertIn('site --stage "$TARGET" --built "$RUNNER_TEMP/site"', self.jobs["publish"])
        self.assertIn("image --save", self.jobs["build"])
        self.assertIn("site-build --origin", self.jobs["site"])

    def test_an_action_that_is_not_githubs_own_is_named_by_its_commit(self) -> None:
        used = re.findall(r"uses: (\S+)", self.text)
        others = [each for each in used if not each.startswith(("actions/", "./"))]
        self.assertEqual({each.split("@")[0] for each in others},
                         {"astral-sh/setup-uv", "aws-actions/configure-aws-credentials"})
        for each in others:
            with self.subTest(action=each):
                self.assertRegex(each, r"@[0-9a-f]{40}$")

    def test_the_viewers_page_is_built_without_a_module_of_libcad(self) -> None:
        # A page of the service draws a document from the pieces the service makes: the deploy builds no module of
        # libcad's core and requires none.
        self.assertNotIn("libcad-wasm", self.text)
        self.assertNotIn("CAD_VIEWCORE", self.text)
        self.assertIn("libcad-native", self.jobs["build"])  # the CAD functions' image holds the native library


class RoleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = ROLE.read_text(encoding="utf-8")
        self.boundary, self.role = re.search(r"(?ms)^  Boundary:\n.*?(?=^  Role:\n)", self.text).group(0), \
            self.text.split("\n  Role:\n", 1)[1].split("\nOutputs:\n")[0]
        self.statements = _statements(self.role)
        self.template = TEMPLATE.read_text(encoding="utf-8")

    def test_a_role_is_made_or_changed_only_within_the_stages_boundary(self) -> None:
        granting = {sid: text for sid, text in self.statements.items() if any(action in text for action in GIVES)}
        self.assertEqual(set(granting), {"TheFunctionsRoleWithinTheBoundary", "TheCadFunctionsRolesWithinTheBoundary",
                                         "TheApisRoleWithinItsBoundary"})
        for sid, text in granting.items():
            with self.subTest(statement=sid):
                # The API's stack is another, and its one role is held within a boundary of its own.
                of, boundary = ("texttocad-api", "ApiBoundary") if sid.startswith("TheApis") else ("cad-fun", "Boundary")
                self.assertIn(f'Condition: {{StringEquals: {{"iam:PermissionsBoundary": !Ref {boundary}}}}}', text)
                self.assertRegex(text, rf"role/{of}-\$\{{Stage\}}-\w+Role-\*")
                self.assertEqual(len(re.findall(r":role/", text)), len(re.findall(rf":role/{of}-", text)))
        # Nothing takes a boundary off, attaches another policy, or changes who may take a role.
        for action in ("iam:DeleteRolePermissionsBoundary", "iam:AttachRolePolicy", "iam:DetachRolePolicy",
                       "iam:UpdateAssumeRolePolicy", "iam:UpdateRole", "iam:CreateUser", "iam:*", "iam:Put*"):
            self.assertNotIn(action, self.role)
        # It changes neither the boundary, its own policies nor itself: the policies it may write are the operator's.
        writes = [text for text in self.statements.values()
                  if re.search(r"iam:(Create|Delete|Tag|Untag)Policy|iam:CreatePolicyVersion", text)]
        self.assertEqual(len(writes), 1)
        self.assertIn("policy/cad-fun-${Stage}-OperatorPolicy-*", writes[0])
        for text in self.statements.values():
            if "iam:" in text and "Role" in text:
                self.assertNotIn("-deploy", text)
        self.assertIn("ManagedPolicyName: !Sub cad-fun-${Stage}-boundary", self.boundary)
        of_the_boundary = [text for text in self.statements.values() if "Resource: !Ref Boundary" in text]
        self.assertEqual(len(of_the_boundary), 1)  # the conditions aside, it reads it and no more
        self.assertIn("Action: [iam:GetPolicy, iam:ListEntitiesForPolicy]\n", of_the_boundary[0])
        self.assertRegex(self.text, r"(?m)^      ManagedPolicyArns: \[!Ref DeployStack, !Ref DeployFunctions, "
                                    r"!Ref DeployEdge, !Ref DeployCadFunctions, !Ref DeployApi\]$")
        self.assertNotRegex(self.role, r"(?m)^      Policies:")  # a role's own policies hold 10,240 characters

    def test_the_template_puts_the_boundary_on_every_role_it_makes(self) -> None:
        roles = re.findall(r"(?m)^  (\w+):\n    Type: AWS::IAM::Role\n(?:    .*\n)*?    Properties:\n(.*)\n", self.template)
        self.assertEqual([name for name, _ in roles],
                         ["ApiRole", "SweeperRole", "EventsRole", "PublisherRole", "BuildRole", "ReadRole"])
        for name, first in roles:
            with self.subTest(role=name):
                self.assertEqual(first.strip(), "PermissionsBoundary: !If [HasBoundary, !Ref Boundary, !Ref AWS::NoValue]")
                self.assertRegex(self.role, rf"role/cad-fun-\$\{{Stage\}}-{name}-\*")
        # The deploy script names the stage's boundary to the stack wherever the account holds one.
        script = _script()
        asked = []

        def aws(*args: str, check: bool = True, **_more) -> subprocess.CompletedProcess:
            asked.append(args)
            if args[:2] == ("sts", "get-caller-identity"):
                return subprocess.CompletedProcess(args, 0, "arn:aws:sts::000000000000:assumed-role/x/y\n", "")
            there = args[-1].endswith("policy/cad-fun-held-boundary")
            return subprocess.CompletedProcess(args, 0 if there else 254, "{}", "" if there else "NoSuchEntity")

        with mock.patch.object(script, "aws", aws):
            self.assertEqual(script.boundary("held"), "arn:aws:iam::000000000000:policy/cad-fun-held-boundary")
            self.assertEqual(script.boundary("free"), "")

    def test_the_boundary_is_the_stages_own_resources(self) -> None:
        statements = _statements(self.boundary)
        wide = {sid for sid, text in statements.items() if re.search(r'Resource: "\*"', text)}
        self.assertEqual(wide, {"TheStreamsList", "TheStagesMail", "WhatIsNamedByNoStage"})
        # Mail is from the stage's one address, which the role's stack is given: from none where it is given none.
        self.assertIn('Condition: {StringEquals: {"ses:FromAddress": !If [HasMailFrom, !Ref MailFrom, '
                      '"nobody@mail.invalid"]}}', statements["TheStagesMail"])
        self.assertEqual([sid for sid, text in statements.items() if "ses:" in text], ["TheStagesMail"])
        self.assertRegex(self.text, r'(?m)^  HasMailFrom: !Not \[!Equals \[!Ref MailFrom, ""\]\]$')
        for sid in set(statements) - wide:
            with self.subTest(statement=sid):
                named = re.findall(r"arn:\$\{AWS::Partition\}:\S+", statements[sid])
                self.assertTrue(named)
                for each in named:
                    self.assertRegex(each, r"cad-fun[-/]\$\{Stage\}")
        # No IAM, no stack changed, no function's code, nothing of another service: what a stage's function does.
        actions = set(re.findall(r"\b([a-z0-9-]+:[A-Z][A-Za-z*]+)", self.boundary))
        services = {action.split(":")[0] for action in actions}
        self.assertEqual(services, {"s3", "dynamodb", "lambda", "logs", "ssm", "sns", "cloudformation", "ses",
                                    "execute-api", "ec2"})
        self.assertEqual({action for action in actions if action.startswith(("lambda:", "cloudformation:"))},
                         {"lambda:InvokeFunction", "cloudformation:DescribeStacks"})
        # Every action a role or policy of the template allows is inside it.
        allowed = set()
        for block in re.split(r"(?m)^ +- Effect: Allow\n", self.template)[1:]:
            head = re.split(r"(?m)^ +(?:- Effect|Resource|Principal)", block)[0]
            if "Principal" in block.split("Resource")[0] or "sts:AssumeRole" in head:
                continue  # a resource's own policy, or who may take a role
            allowed |= set(re.findall(r"\b((?:s3|dynamodb|lambda|logs|ssm|sns|cloudformation|ses|execute-api|ec2|ecr)"
                                      r":[A-Za-z]+)", head))
        self.assertTrue({"s3:GetObject", "dynamodb:BatchWriteItem", "ec2:CreateNetworkInterface"} <= allowed)
        self.assertEqual(allowed - actions, set())

    def test_what_is_over_the_whole_account_is_what_cannot_be_named_and_is_held_to_the_stack(self) -> None:
        wide = {sid for sid, text in self.statements.items() if re.search(r'Resource: "\*"', text)}
        self.assertEqual(wide, set(ACCOUNT_WIDE))
        tag = 'StringEqualsIfExists: {"aws:ResourceTag/aws:cloudformation:stack-name": !Sub "cad-fun-${Stage}"}'
        for sid in ("TheNetwork", "TheNetworksNames", "TheApis"):
            with self.subTest(statement=sid):
                self.assertIn(tag, self.statements[sid])
        self.assertIn('"aws:ResourceTag/aws:cloudformation:stack-name": !Sub "cad-fun-${Stage}"',
                      self.statements["TheNetworksEndpoint"])
        # An endpoint made is S3's gateway and no other: one to another service is paid by the hour.
        self.assertIn('"ec2:VpceServiceName": !Sub "com.amazonaws.${AWS::Region}.s3"',
                      self.statements["TheNetworksEndpoint"])
        self.assertEqual([sid for sid, text in self.statements.items() if "ec2:CreateVpcEndpoint" in text],
                         ["TheNetworksEndpoint"])
        for action in ("ec2:CreateNatGateway", "ec2:AllocateAddress", "ec2:CreateInternetGateway", "ec2:RunInstances",
                       "ec2:*"):
            self.assertNotIn(action, self.role)
        # CloudFront says no tags: what the stack made there is changed by its ARNs, once the role is given them,
        # and nothing that changes or deletes one is among what is over the account for good.
        self.assertRegex(self.text, r'(?m)^  HasEdge: !Not \[!Equals \[!Join \["", !Ref Edge\], ""\]\]$')
        self.assertIn('Resource: !If [HasEdge, !Ref Edge, "*"]', self.statements["CloudFront"])
        for sid, text in self.statements.items():
            if sid not in ("CloudFront", "CloudFrontNames"):  # the second names no distribution: below
                self.assertNotRegex(text, r"cloudfront:(Update|Delete)(Distribution|OriginAccessControl|ResponseHeaders)")
        self.assertNotRegex(self.statements["CloudFrontNames"], r"cloudfront:Delete|distribution/")
        # Logs and CloudFront's functions are named by the stage.
        self.assertIn("log-group:/aws/lambda/cad-fun-${Stage}-*", self.statements["TheLog"])
        self.assertIn("function/cad-fun-${Stage}-*", self.statements["CloudFrontsFunctions"])
        self.assertIn("cloudfront:ListTagsForResource", self.statements["CloudFrontsFunctions"])  # CloudFormation's read

    def test_the_role_reaches_every_kind_of_resource_the_template_makes(self) -> None:
        kinds = set(re.findall(r"Type: AWS::(\w+)::\w+", self.template))
        self.assertEqual(kinds, set(SERVICES))
        for kind in kinds:
            with self.subTest(kind=kind):
                self.assertRegex(self.role, rf"\b{SERVICES[kind]}:[A-Z]")


class NamesTest(unittest.TestCase):
    """The CAD functions' network answers one name."""

    def setUp(self) -> None:
        self.template = TEMPLATE.read_text(encoding="utf-8")

    def resource(self, logical: str) -> str:
        return re.search(rf"\n  {logical}:.*?\n(?=  \S|\S)", self.template, re.S).group(0)

    def test_the_networks_resolver_answers_the_buckets_name_and_no_other(self) -> None:
        self.assertIn('Domains: [!Sub "${Bucket}.s3.${AWS::Region}.amazonaws.com."]', self.resource("WorkNames"))
        self.assertIn('Domains: ["*."]', self.resource("WorkOtherNames"))
        rules = self.resource("WorkNamesRules")
        allowed, blocked = rules.split("- Priority: 200")
        self.assertIn("Action: ALLOW", allowed)
        self.assertIn("FirewallDomainListId: !Ref WorkNames\n", allowed)
        self.assertNotIn("ALLOW", blocked)
        self.assertIn("Action: BLOCK", blocked)
        self.assertIn("FirewallDomainListId: !Ref WorkOtherNames\n", blocked)
        self.assertEqual(len(re.findall(r"Action: (?:ALLOW|ALERT)", self.template)), 1)
        held = self.resource("WorkNamesHeld")
        self.assertIn("FirewallRuleGroupId: !Ref WorkNamesRules", held)
        self.assertIn("VpcId: !Ref WorkNetwork", held)
        # No function is in the network before its names are held, and nothing of it is there without the functions.
        for function in ("Build", "Read"):
            self.assertRegex(self.resource(function), r"DependsOn: \[.*\bWorkNamesHeld\b.*\]")
        for logical in ("WorkNames", "WorkOtherNames", "WorkNamesRules", "WorkNamesHeld"):
            self.assertIn("Condition: HasWork", self.resource(logical))
        self.assertEqual(len(re.findall(r"Type: AWS::EC2::VPC\n", self.template)), 1)  # the one network there is


    def test_a_deploy_reads_that_the_networks_resolver_fails_closed_and_stops_where_it_does_not(self) -> None:
        # Where the firewall cannot be asked no name is answered. The stack cannot say so (CloudFormation's
        # resource for the setting refuses a network's own value, which this is), and says which network it is.
        self.assertNotIn("AWS::Route53Resolver::FirewallConfig\n", self.template)
        self.assertRegex(self.template, r"(?m)^  WorkNetwork:\n    Condition: HasWork\n(?:    .*\n)*?    Value: !Ref "
                                        r"WorkNetwork$")
        # So every deploy reads it, and stops where it is anything else. The deploy role may read it, and no more.
        script = _script()
        asked = []

        def aws(setting: str):
            def run(*args: str, **_more) -> subprocess.CompletedProcess:
                asked.append(args)
                return subprocess.CompletedProcess(args, 0, setting + "\n", "")
            return run

        with mock.patch.object(script, "outputs", lambda stage: {"WorkNetwork": "vpc-1"}), mock.patch("builtins.print"):
            with mock.patch.object(script, "aws", aws("DISABLED")):
                script.names_closed("staging")
            self.assertEqual(asked[-1][:4], ("route53resolver", "get-firewall-config", "--resource-id", "vpc-1"))
            for setting in ("ENABLED", "USE_LOCAL_RESOURCE_SETTING", ""):
                with mock.patch.object(script, "aws", aws(setting)), self.assertRaises(SystemExit) as stopped:
                    script.names_closed("staging")
                self.assertIn("does not fail closed", str(stopped.exception))
        with mock.patch.object(script, "outputs", lambda stage: {"Bucket": "b"}), \
                mock.patch.object(script, "aws", side_effect=AssertionError("no network to ask of")):
            script.names_closed("staging")  # a stack with no CAD functions
        role = ROLE.read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"route53resolver:GetFirewallConfig\n", role)), 1)
        self.assertNotIn("route53resolver:UpdateFirewallConfig", role)


class ScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        self.script = _script()
        folder = temporary_directory(prefix="deploy-")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_a_site_built_for_another_origin_is_not_put(self) -> None:
        built = self.folder / "site"
        built.mkdir()
        (built / "site.json").write_text(json.dumps([{"path": "index.html", "type": "text/html; charset=utf-8",
                                                      "cache": "no-cache"}]), encoding="utf-8")
        (built / "index.html").write_text("<!doctype html>", encoding="utf-8")
        put = []

        def aws(*args: str, **_more) -> subprocess.CompletedProcess:
            put.append(args)
            return subprocess.CompletedProcess(args, 0, "E123\n" if "describe-stack-resource" in args else "", "")

        with mock.patch.object(self.script, "outputs", lambda stage: {"Bucket": "b", "Address": "https://a.example"}), \
                mock.patch.object(self.script, "parameter", lambda stage, name: "https://cad.example"), \
                mock.patch.object(self.script, "aws", aws), \
                mock.patch.object(self.script.subprocess, "run", side_effect=AssertionError("nothing is built")), \
                mock.patch("builtins.print"):
            with self.assertRaises(SystemExit) as refused:  # built for no origin it says
                self.script.site("staging", self.folder, self.folder, built=built)
            self.assertIn("was built for no origin", str(refused.exception))
            (built / self.script.SITE_ORIGIN).write_text("https://other.example\n", encoding="utf-8")
            with self.assertRaises(SystemExit) as refused:
                self.script.site("staging", self.folder, self.folder, built=built)
            self.assertIn("https://other.example, and the stage's origin is https://cad.example", str(refused.exception))
            self.assertEqual(put, [])
            (built / self.script.SITE_ORIGIN).write_text("https://cad.example\n", encoding="utf-8")
            self.script.site("staging", self.folder, self.folder, built=built)
        self.assertEqual([args[:2] + (args[args.index("--key") + 1],) for args in put if "--key" in args],
                         [("s3api", "put-object", "site/index.html")])  # the site's files, and not the note beside them
        # Then the distribution forgets its copies, so a file put again under its name (an icon) is read anew at once.
        self.assertEqual([args for args in put if args[0] == "cloudfront"],
                         [("cloudfront", "create-invalidation", "--distribution-id", "E123", "--paths", "/*",
                           "--output", "json")])

    def test_a_deploy_takes_what_was_built_apart_and_builds_nothing(self) -> None:
        package = self.folder / "function.zip"
        package.write_bytes(b"a package")
        archive = self.folder / "cad-fun.tar"
        archive.write_bytes(b"an image")
        ran, deployed, closed = [], [], []

        def run(command, **_more) -> subprocess.CompletedProcess:
            ran.append(command[:3])
            out = {"load": "Loaded image: cad-fun:latest\n", "image": "sha256:abc 12\n"}.get(command[1], "")
            return subprocess.CompletedProcess(command, 0, out, "")

        def aws(*args: str, **_more) -> subprocess.CompletedProcess:
            out = "sha256:digest\n" if args[:2] == ("ecr", "describe-images") else "word"
            return subprocess.CompletedProcess(args, 0, out, "")

        found = {"Bucket": "b", "ImagesRepository": "registry.example/cad-fun-staging", "Address": "https://a.example"}
        with mock.patch.object(self.script, "outputs", lambda stage: found), \
                mock.patch.object(self.script, "parameter", lambda stage, name: "https://cad.example"), \
                mock.patch.object(self.script, "aws", aws), \
                mock.patch.object(self.script, "origin_secret", lambda stage: "s"), \
                mock.patch.object(self.script, "warm", lambda stage: None), \
                mock.patch.object(self.script, "names_closed", lambda stage: closed.append(stage)), \
                mock.patch.object(self.script, "package", side_effect=AssertionError("no package is built")), \
                mock.patch.object(self.script, "image", side_effect=AssertionError("no image is built")), \
                mock.patch.object(self.script, "_deploy_stack", lambda *given, **more: deployed.append((given, more))), \
                mock.patch.object(self.script.shutil, "which", lambda name: f"/usr/bin/{name}"), \
                mock.patch.object(self.script.subprocess, "run", run), \
                mock.patch("builtins.print"):
            self.script.deploy("staging", with_image=True, image_archive=archive, packaged=package)
            with self.assertRaises(SystemExit):
                self.script.deploy("staging", image_archive=archive)  # an archive is what --image deploys
        self.assertEqual([each[:2] for each in ran if each[0] == "docker"],
                         [["docker", "load"], ["docker", "tag"], ["docker", "image"], ["docker", "login"],
                          ["docker", "tag"], ["docker", "push"], ["docker", "rmi"]])
        [(given, more)] = deployed
        digest = __import__("hashlib").sha256(b"a package").hexdigest()
        self.assertEqual(given[1:3], (f"deploy/function-{digest}.zip", digest))
        self.assertEqual(more["ImageUri"], "registry.example/cad-fun-staging@sha256:digest")
        self.assertEqual(closed, ["staging"], "a deploy reads that its network fails closed")


if __name__ == "__main__":
    unittest.main()
