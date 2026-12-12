"""The API on AWS, as it is deployed: its stack (``apps/api/template.yaml``), the script that packages and deploys
it (``scripts/deploy/api_aws.py``), the workflow that runs the script (``.github/workflows/deploy-api.yml``) and what
the deploy role may do to it (``apps/hosted/deploy-role.yaml``). Read as text, as the files are written, and the
script run over a stand-in for the AWS CLI: no AWS call is made. What the function answers is its own tests'
(``apps/api/src/*.test.mjs``)."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tests.python.support.paths import REPO_ROOT
from tests.python.support.tmp_root import temporary_directory

API = REPO_ROOT / "apps" / "api"
TEMPLATE = (API / "template.yaml").read_text(encoding="utf-8")
ENTRY = (API / "src" / "lambda.mjs").read_text(encoding="utf-8")
ROLE = (REPO_ROOT / "apps" / "hosted" / "deploy-role.yaml").read_text(encoding="utf-8")
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
WORKFLOW = (WORKFLOWS / "deploy-api.yml").read_text(encoding="utf-8")
SCRIPT = REPO_ROOT / "scripts" / "deploy" / "api_aws.py"


def _script():
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        spec = importlib.util.spec_from_file_location("api_aws", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(SCRIPT.parent))
    return module


def _resource(name: str) -> str:
    """A resource of the template: its lines."""
    return re.search(rf"(?ms)^  {name}:\n.*?(?=^  \w+:\n|^\w)", TEMPLATE.split("\nResources:\n", 1)[1]).group(0)


def _jobs(text: str) -> dict[str, str]:
    body = text.split("\njobs:\n", 1)[1]
    names = re.findall(r"(?m)^  ([a-z][\w-]*):$", body)
    return dict(zip(names, re.split(r"(?m)^  [a-z][\w-]*:$", body)[1:]))


class TemplateTest(unittest.TestCase):
    def test_the_function_is_reached_through_cloudfront_alone_and_told_only_what_it_reads(self) -> None:
        # The header CloudFront adds is the one the function holds a request to.
        header = re.search(r"export const ORIGIN_SECRET = '([a-z-]+)';", ENTRY).group(1)
        self.assertIn(f"- {{HeaderName: {header}, HeaderValue: !Ref OriginSecret}}", _resource("Distribution"))
        self.assertRegex(TEMPLATE, r"(?m)^  OriginSecret:\n    Type: String\n    NoEcho: true$")
        # Of a request: its type and Origin, and the address and country CloudFront saw. No cookie, no query, and
        # nothing else it sent (no user agent, no x-forwarded-for).
        forwarded = _resource("ForwardedToTheFunction")
        self.assertIn("Headers: [Content-Type, Origin, CloudFront-Viewer-Address, CloudFront-Viewer-Country]", forwarded)
        self.assertIn("CookiesConfig: {CookieBehavior: none}", forwarded)
        self.assertIn("QueryStringsConfig: {QueryStringBehavior: none}", forwarded)
        for name in ("cloudfront-viewer-address", "cloudfront-viewer-country"):
            self.assertIn(name, ENTRY + (API / "src" / "limit.mjs").read_text(encoding="utf-8"))
        behaviour = _resource("Distribution").split("DefaultCacheBehavior:", 1)[1]
        self.assertIn("CachePolicyId: !Ref FeedCache", behaviour)
        self.assertIn("OriginRequestPolicyId: !Ref ForwardedToTheFunction", behaviour)
        self.assertIn("ViewerProtocolPolicy: redirect-to-https", behaviour)
        self.assertIn("AllowedMethods: [GET, HEAD, OPTIONS, PUT, PATCH, POST, DELETE]", behaviour)

    def test_an_answer_is_kept_as_it_says_and_an_error_never(self) -> None:
        # The handler's Cache-Control governs: nothing is kept that does not ask to be (no default, no floor), by
        # its path alone.
        cache = _resource("FeedCache")
        for line in ("MinTTL: 0", "DefaultTTL: 0", "CookiesConfig: {CookieBehavior: none}",
                     "HeadersConfig: {HeaderBehavior: none}", "QueryStringsConfig: {QueryStringBehavior: none}"):
            self.assertIn(line, cache)
        handler = (API / "src" / "handler.mjs").read_text(encoding="utf-8")
        self.assertIn("'public, s-maxage=300, stale-while-revalidate=60, stale-if-error=604800'", handler)
        # CloudFront keeps an error ten seconds unless told: every one it can name is told none.
        errors = dict(re.findall(r"\{ErrorCode: (\d+), ErrorCachingMinTTL: (\d+)\}", _resource("Distribution")))
        self.assertEqual(set(errors), {"400", "403", "404", "405", "414", "416", "500", "501", "502", "503", "504"})
        self.assertEqual(set(errors.values()), {"0"})

    def test_no_request_is_logged(self) -> None:
        # No access log of the HTTP API's or CloudFront's, and Lambda's own line for each invocation is off.
        self.assertNotIn("AccessLogSettings", TEMPLATE)
        self.assertNotRegex(TEMPLATE, r"(?m)^ +Logging:")
        self.assertIn("SystemLogLevel: WARN", _resource("Api"))
        # Its own lines are deleted within 7 days, as the software's privacy notice says.
        self.assertIn("RetentionInDays: 7 ", _resource("ApiLog"))
        notice = (REPO_ROOT / "apps" / "docs" / "src" / "app" / "privacy-policy" / "page.tsx").read_text(encoding="utf-8")
        self.assertIn("they are deleted within 7 days", notice)

    def test_the_function_may_write_its_log_count_its_limits_keep_feedback_and_read_its_settings(self) -> None:
        role = _resource("ApiRole")
        self.assertIn("PermissionsBoundary: !If [HasBoundary, !Ref Boundary, !Ref AWS::NoValue]", role)
        policy = role.split("Policies:", 1)[1]
        self.assertEqual(set(re.findall(r"\b([a-z0-9]+:[A-Z][A-Za-z]+)\b", policy)),
                         {"logs:CreateLogStream", "logs:PutLogEvents", "dynamodb:UpdateItem", "dynamodb:PutItem",
                          "s3:PutObject", "s3:DeleteObject", "ssm:GetParametersByPath"})
        # Each on its own resource: a count on the limits, a report on the feedback table, a screenshot in its bucket;
        # nothing of feedback is ever read back.
        statements = re.findall(r"(?ms)^              - Effect: Allow.*?(?=^              - |\Z)", policy)
        by_action = {tuple(re.findall(r"\b([a-z0-9]+:[A-Z][A-Za-z]+)\b", each)): each for each in statements}
        self.assertIn("Resource: !GetAtt Limits.Arn", by_action[("dynamodb:UpdateItem",)])
        self.assertIn("Resource: !GetAtt Feedback.Arn", by_action[("dynamodb:PutItem",)])
        self.assertIn('Resource: !Sub "${FeedbackFiles.Arn}/*"', by_action[("s3:PutObject", "s3:DeleteObject")])
        self.assertNotRegex(policy, r"s3:GetObject|s3:ListBucket|dynamodb:(?:GetItem|Scan|Query)")
        self.assertNotIn('"*"', policy)
        self.assertIn(":parameter/texttocad-api/${Stage}/\"", policy)
        function = _resource("Api")
        for line in ("Runtime: nodejs22.x", "Handler: src/lambda.handler", "SETTINGS_PATH: !Sub /texttocad-api/${Stage}/",
                     "LIMITS_TABLE: !Ref Limits", "FEEDBACK_TABLE: !Ref Feedback", "FEEDBACK_BUCKET: !Ref FeedbackFiles",
                     "CODE_DIGEST: !Ref CodeDigest", "SETTINGS_REVISION: !Ref SettingsRevision"):
            self.assertIn(line, function)
        # Each table and bucket the function is given is one its entry reads.
        for name in ("LIMITS_TABLE", "FEEDBACK_TABLE", "FEEDBACK_BUCKET"):
            self.assertRegex(ENTRY, rf"\b{name}\b", name)
        # The limits' table deletes a count by its `expires`, and is paid by the request.
        limits = _resource("Limits")
        self.assertIn("TimeToLiveSpecification: {AttributeName: expires, Enabled: true}", limits)
        self.assertIn("BillingMode: PAY_PER_REQUEST", limits)
        # Each setting the function reads is one the script puts, or the origin secret it makes.
        script = _script()
        named = dict(re.findall(r"(?m)^  '?([a-z-]+)'?: '([A-Z_]+)',$", ENTRY.split("SETTING_NAMES = {", 1)[1].split("};", 1)[0]))
        self.assertEqual(named, {**script.SECRETS, **script.PLAIN, "origin-secret": "ORIGIN_SECRET"})
        self.assertEqual(script.path("staging"), "/texttocad-api/staging/")

    def test_feedback_is_kept_privately_encrypted_and_until_dealt_with(self) -> None:
        table = _resource("Feedback")
        for line in ("Type: AWS::DynamoDB::Table", "BillingMode: PAY_PER_REQUEST", "- {AttributeName: id, KeyType: HASH}",
                     "DeletionProtectionEnabled: !If [IsProduction, true, false]",
                     "PointInTimeRecoverySpecification: {PointInTimeRecoveryEnabled: !If [IsProduction, true, false]}"):
            self.assertIn(line, table)
        # Kept until dealt with or asked to be deleted (the privacy policy): nothing expires it. DynamoDB encrypts
        # every table at rest; no setting turns that off.
        self.assertNotIn("TimeToLive", table)
        self.assertNotRegex(table, r"SSEEnabled: false")
        self.assertIn("IsProduction: !Equals [!Ref Stage, production]", TEMPLATE)
        files = _resource("FeedbackFiles")
        for line in ("Type: AWS::S3::Bucket", "Rules: [{ObjectOwnership: BucketOwnerEnforced}]", "BlockPublicAcls: true",
                     "BlockPublicPolicy: true", "IgnorePublicAcls: true", "RestrictPublicBuckets: true",
                     "- ServerSideEncryptionByDefault: {SSEAlgorithm: AES256}"):
            self.assertIn(line, files)
        self.assertNotIn("Expiration", files)
        self.assertNotIn("WebsiteConfiguration", files)
        # Its one policy denies all but TLS, and grants nothing.
        policy = _resource("FeedbackFilesPolicy")
        self.assertIn("Bucket: !Ref FeedbackFiles", policy)
        self.assertEqual(re.findall(r"Effect: (\w+)", policy), ["Deny"])
        self.assertIn('Condition: {Bool: {"aws:SecureTransport": "false"}}', policy)
        # What an item holds, as the template says it, is every field the function writes and its status.
        feedback = (API / "src" / "feedback.mjs").read_text(encoding="utf-8")
        columns = re.findall(r"'(\w+)'", re.search(r"(?s)export const COLUMNS = \[(.*?)\];", feedback).group(1))
        said = re.search(r"(?ms)^  # id -> (.*?)^  Feedback:\n", TEMPLATE).group(1)
        for name in [*columns[1:], "status"]:
            self.assertRegex(said, rf"\b{name}\b", name)
        outputs = TEMPLATE.split("\nOutputs:\n", 1)[1]
        self.assertIn("FeedbackTable:", outputs)
        self.assertIn("FeedbackBucket:", outputs)

    def test_the_stack_stands_alone(self) -> None:
        # Nothing of the hosted service's stack is named: no import, no export, no parameter that is its.
        self.assertNotRegex(TEMPLATE, r"ImportValue|Export:|cad-fun")
        kinds = set(re.findall(r"Type: (AWS::\w+::\w+)", TEMPLATE))
        self.assertEqual(kinds, {
            "AWS::S3::Bucket", "AWS::S3::BucketPolicy", "AWS::DynamoDB::Table", "AWS::Logs::LogGroup", "AWS::IAM::Role", "AWS::Lambda::Function",
            "AWS::Lambda::Permission", "AWS::ApiGatewayV2::Api", "AWS::ApiGatewayV2::Integration",
            "AWS::ApiGatewayV2::Route", "AWS::ApiGatewayV2::Stage", "AWS::CloudFront::CachePolicy",
            "AWS::CloudFront::OriginRequestPolicy", "AWS::CloudFront::Distribution"})
        # A new stage is its bucket alone first; the whole template, sent in the call, fits what a call takes.
        script = _script()
        sent = script.hosted_aws.compact(TEMPLATE)
        self.assertLess(len(sent.encode()), script.hosted_aws.TEMPLATE_BYTES)
        first = script.hosted_aws.first(sent)
        self.assertEqual(re.findall(r"(?m)^  (\w+):$", first.split("\nResources:\n", 1)[1].split("\nOutputs:\n")[0]), ["Bucket"])
        for name in re.findall(r"(?m)^  (\w+):\n    Type: AWS::", TEMPLATE):
            if name != "Bucket":
                self.assertIn("Condition: HasCode", _resource(name), name)


class ScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        self.script = _script()

    def test_the_package_is_the_apis_own_modules_and_its_one_file_and_its_bytes_are_its_contents(self) -> None:
        with temporary_directory(prefix="api-package-") as folder:
            one, digest = self.script.package(Path(folder, "a"))
            two, again = self.script.package(Path(folder, "b"))
            self.assertEqual(digest, again)
            self.assertEqual(one.read_bytes(), two.read_bytes())
            with zipfile.ZipFile(one) as archive:
                names = archive.namelist()
        sources = sorted(f"src/{each.name}" for each in (API / "src").glob("*.mjs") if not each.name.endswith(".test.mjs"))
        self.assertEqual(names, [*sources, "public/robots.txt"])
        self.assertIn("src/lambda.mjs", names)
        self.assertIn("src/aws.mjs", names)
        # Nothing to install: what the function imports is its own, Node's, or the runtime's AWS SDK.
        imported = set()
        for each in (API / "src").glob("*.mjs"):
            if not each.name.endswith(".test.mjs"):
                text = each.read_text(encoding="utf-8")
                imported |= set(re.findall(r"""(?m)^(?:import|export)\b[^;]*?\bfrom\s+['"]([^'"]+)['"];""", text))
                imported |= set(re.findall(r"""\bimport\(\s*['"]([^'"]+)['"]\s*\)""", text))
        self.assertEqual({name for name in imported if not name.startswith(("./", "node:"))},
                         {"@aws-sdk/client-ssm", "@aws-sdk/client-dynamodb", "@aws-sdk/client-s3"})
        self.assertNotIn("dependencies", json.loads((API / "package.json").read_text(encoding="utf-8")))

    def _run(self, stack: dict | None, call, *, secret: bool = True):
        """``call`` run over a stand-in for the AWS CLI: what was asked, and each stack deploy's parameters."""
        script, asked, deployed = self.script, [], []
        state = {"stack": stack}

        def aws(*args: str, check: bool = True, **_more) -> subprocess.CompletedProcess:
            asked.append(args)
            if args[:2] == ("cloudformation", "describe-stacks"):
                if state["stack"] is None:
                    return subprocess.CompletedProcess(args, 254, "", "Stack with id x does not exist")
                return subprocess.CompletedProcess(args, 0, json.dumps({"Stacks": [state["stack"]]}), "")
            if args[:2] == ("sts", "get-caller-identity"):
                return subprocess.CompletedProcess(args, 0, "arn:aws:sts::000000000000:assumed-role/x/y\n", "")
            if args[:2] == ("iam", "get-policy"):
                return subprocess.CompletedProcess(args, 0, "{}", "")
            if args[:2] == ("ssm", "get-parameter"):
                return subprocess.CompletedProcess(args, 0 if secret else 254, "kept-secret\n" if secret else "",
                                                   "" if secret else "ParameterNotFound")
            return subprocess.CompletedProcess(args, 0, "{}", "")

        def run(command, **_more):
            named = next(each for each in command if each.startswith("file://") and each.endswith("parameters.json"))
            template = Path(command[command.index("--template-file") + 1]).read_text(encoding="utf-8")
            deployed.append({"parameters": json.loads(Path(named[len("file://"):]).read_text(encoding="utf-8")),
                             "whole": "AWS::Lambda::Function" in template, "command": command})
            outputs = [{"OutputKey": "Bucket", "OutputValue": "the-bucket"}]
            if deployed[-1]["whole"]:
                outputs += [{"OutputKey": "Distribution", "OutputValue": "EDIST"}, {"OutputKey": "Function", "OutputValue": "f"}]
            state["stack"] = {"Outputs": outputs, "Parameters": []}
            return subprocess.CompletedProcess(command, 0)

        with mock.patch.object(script.hosted_aws, "aws", aws), mock.patch.object(script.subprocess, "run", run), \
                mock.patch("builtins.print"):
            call(script)
        return asked, deployed

    def test_a_first_deploy_makes_the_bucket_then_the_stack_and_has_cloudfront_forget_the_feeds(self) -> None:
        asked, deployed = self._run(None, lambda script: script.deploy("staging"), secret=False)
        self.assertEqual([each["whole"] for each in deployed], [False, True])
        self.assertEqual(deployed[0]["parameters"], ["Stage=staging"])
        given = dict(each.split("=", 1) for each in deployed[1]["parameters"])
        put = next(each for each in asked if each[:2] == ("s3api", "put-object"))
        key = put[put.index("--key") + 1]
        self.assertRegex(key, r"^deploy/function-[0-9a-f]{64}\.zip$")
        self.assertEqual(put[put.index("--bucket") + 1], "the-bucket")
        self.assertEqual({name: given[name] for name in ("Stage", "CodeKey", "CodeDigest", "Boundary")},
                         {"Stage": "staging", "CodeKey": key, "CodeDigest": key[len("deploy/function-"):-len(".zip")],
                          "Boundary": "arn:aws:iam::000000000000:policy/texttocad-api-staging-boundary"})
        # The origin secret is made where the stage has none, kept with its settings, and given to the stack from a
        # file: never a command's argument, never printed.
        made = given["OriginSecret"]
        self.assertGreaterEqual(len(made), 40)
        for each in asked:
            self.assertNotIn(made, " ".join(each))
        self.assertNotIn(made, " ".join(deployed[1]["command"]))
        self.assertTrue(any(each[:2] == ("ssm", "put-parameter") for each in asked))
        # A deploy that names no domain leaves the stack's as it is, and its settings' revision too.
        self.assertFalse({"Domain", "CertificateArn", "SettingsRevision"} & set(given))
        self.assertEqual(asked[-2][:2], ("cloudfront", "create-invalidation"))
        self.assertEqual(asked[-2][2:], ("--distribution-id", "EDIST", "--paths", "/v1/*"))
        self.assertIn("service=texttocad-api", deployed[1]["command"])
        self.assertEqual(deployed[1]["command"][deployed[1]["command"].index("--stack-name") + 1], "texttocad-api-staging")

    def test_a_later_deploy_keeps_the_secret_and_a_domain_is_given_or_taken_off_only_when_named(self) -> None:
        there = {"Outputs": [{"OutputKey": "Bucket", "OutputValue": "the-bucket"}], "Parameters": []}
        asked, deployed = self._run(dict(there), lambda script: script.deploy("staging"))
        self.assertEqual([each["whole"] for each in deployed], [True])
        self.assertIn("OriginSecret=kept-secret", deployed[0]["parameters"])
        self.assertFalse(any(each[:2] == ("ssm", "put-parameter") for each in asked))
        _, deployed = self._run(dict(there), lambda script: script.deploy("staging", no_domain=True))
        self.assertTrue({"Domain=", "CertificateArn="} <= set(deployed[0]["parameters"]))
        # A domain's certificate is found before anything is changed: with none issued, nothing is deployed.
        with mock.patch.object(self.script.hosted_aws, "certificates", lambda domain, former=(): []):
            with self.assertRaises(SystemExit) as refused:
                self._run(dict(there), lambda script: script.deploy("staging", domain="api.example.com"))
        self.assertIn("scripts/deploy/api_aws.py certificate --stage staging --domain api.example.com", str(refused.exception))
        issued = [{"Status": "ISSUED", "CertificateArn": "arn:aws:acm:us-east-1:000000000000:certificate/abc"}]
        with mock.patch.object(self.script.hosted_aws, "certificates", lambda domain, former=(): issued):
            _, deployed = self._run(dict(there), lambda script: script.deploy("staging", domain="api.example.com"))
        self.assertTrue({"Domain=api.example.com", f"CertificateArn={issued[0]['CertificateArn']}"} <= set(deployed[0]["parameters"]))

    def test_settings_are_put_by_name_never_shown_and_then_read(self) -> None:
        there = {"Outputs": [{"OutputKey": "Bucket", "OutputValue": "b"}, {"OutputKey": "Function", "OutputValue": "f"},
                             {"OutputKey": "Distribution", "OutputValue": "EDIST"}], "Parameters": []}
        environ = {"POSTHOG_PROJECT_KEY": "phc_secret", "CAD_HELD_RELEASES": "0.12.3", "CAD_NOTICES": " "}
        printed = []
        script = self.script
        put = []

        def call(script):
            real = script.hosted_aws.aws

            def aws(*args: str, check: bool = True, **more):
                if args[:2] == ("ssm", "put-parameter"):
                    put.append(json.loads(Path(args[-1][len("file://"):]).read_text(encoding="utf-8")))
                return real(*args, check=check, **more)

            with mock.patch.object(script.hosted_aws, "aws", aws), mock.patch("builtins.print", lambda *a, **k: printed.append(a)):
                script.put_settings("staging", environ)

        asked, deployed = self._run(dict(there), call)
        self.assertEqual([(each["Name"], each["Type"], each["Overwrite"]) for each in put],
                         [("/texttocad-api/staging/posthog-project-key", "SecureString", True),
                          ("/texttocad-api/staging/held-releases", "String", True)])
        # A plain setting set to nothing is taken away; the values are in no command and in nothing printed.
        self.assertIn(("ssm", "delete-parameter", "--name", "/texttocad-api/staging/notices"), asked)
        said = " ".join(str(part) for line in printed for part in line) + " ".join(" ".join(each) for each in asked)
        self.assertNotIn("phc_secret", said)
        self.assertIn('"put": [\n    "posthog-project-key",\n    "held-releases"\n  ]', said)
        # The function is given a new revision, which makes its instances anew, and CloudFront forgets the feeds.
        given = dict(each.split("=", 1) for each in deployed[0]["parameters"])
        self.assertRegex(given["SettingsRevision"], r"^\d{8}T\d{6}Z$")
        self.assertFalse({"OriginSecret", "CodeKey", "Domain"} & set(given))
        self.assertTrue(any(each[:2] == ("cloudfront", "create-invalidation") for each in asked))
        # A PostHog setting is never blanked, and a run that sets nothing says what it reads.
        for environ, said in (({"POSTHOG_REGION": ""}, "POSTHOG_REGION is set to nothing"), ({}, "nothing to put: set POSTHOG_REGION")):
            with self.assertRaises(SystemExit) as refused:
                self._run(dict(there), lambda script, environ=environ: script.put_settings("staging", environ))
            self.assertIn(said, str(refused.exception))

    def test_production_is_never_deleted(self) -> None:
        with self.assertRaises(SystemExit) as refused:
            self._run(None, lambda script: script.delete("production"))
        self.assertIn("production is not deleted", str(refused.exception))

    def test_a_stage_deleted_has_both_its_buckets_emptied_first(self) -> None:
        there = {"Outputs": [{"OutputKey": "Bucket", "OutputValue": "the-bucket"},
                             {"OutputKey": "FeedbackBucket", "OutputValue": "the-feedback"}], "Parameters": []}
        asked, _ = self._run(there, lambda script: script.delete("staging"))
        emptied = [each[2] for each in asked if each[:2] == ("s3", "rm")]
        self.assertEqual(emptied, ["s3://the-bucket", "s3://the-feedback"])
        self.assertLess(max(asked.index(each) for each in asked if each[:2] == ("s3", "rm")),
                        asked.index(next(each for each in asked if each[:2] == ("cloudformation", "delete-stack"))))


class RoleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = re.search(r"(?ms)^  DeployApi:\n.*?(?=^Outputs:)", ROLE).group(0)
        self.boundary = re.search(r"(?ms)^  ApiBoundary:\n.*?(?=^  #|^  \w+:\n)", ROLE).group(0)

    def test_the_deploy_role_changes_the_apis_stack_and_nothing_else_of_the_account_by_it(self) -> None:
        self.assertIn("ManagedPolicyName: !Sub cad-fun-${Stage}-deploy-api", self.policy)
        named = re.findall(r"arn:\$\{AWS::Partition\}:\S+", self.policy)
        self.assertTrue(named)
        for each in named:
            if ":apigateway:" in each:
                continue  # named by API Gateway's own ids: held to the stack by its tag, below
            self.assertRegex(each, r"texttocad-api[-/]\$\{Stage\}", each)
        self.assertNotIn('Resource: "*"', self.policy)
        self.assertIn('StringEqualsIfExists: {"aws:ResourceTag/aws:cloudformation:stack-name": !Sub "texttocad-api-${Stage}"}',
                      self.policy)
        # The one setting it reads or makes is the origin secret: PostHog's keys are the operator's.
        self.assertEqual(re.findall(r"parameter/texttocad-api/\$\{Stage\}/(\S*)\"", self.policy), ["origin-secret"])
        self.assertNotRegex(self.policy, r"ssm:GetParametersByPath|ssm:DeleteParameter|kms:")
        # Its role is made only within the API's own boundary.
        self.assertIn('Condition: {StringEquals: {"iam:PermissionsBoundary": !Ref ApiBoundary}}', self.policy)
        # Every kind of resource the template makes is one the role reaches; CloudFront's are the edge policy's.
        for action in ("cloudformation:CreateChangeSet", "s3:CreateBucket", "s3:PutBucket*", "s3:DeleteBucketPolicy",
                       "dynamodb:CreateTable", "dynamodb:UpdateContinuousBackups", "logs:CreateLogGroup",
                       "lambda:CreateFunction", "iam:CreateRole", "iam:PassRole", "apigateway:POST"):
            self.assertIn(action, self.policy)
        # Both buckets are the stack's, by the names CloudFormation gives them; the role reaches no object of the
        # feedback's, and no item of any table.
        for bucket in ("bucket", "feedbackfiles"):
            self.assertIn(f'"arn:${{AWS::Partition}}:s3:::texttocad-api-${{Stage}}-{bucket}-*"', self.policy)
        self.assertNotRegex(self.policy, r"feedbackfiles-\*/|dynamodb:(?:GetItem|PutItem|Scan|Query|UpdateItem)")
        for action in ("cloudfront:CreateCachePolicy", "cloudfront:CreateOriginRequestPolicy", "cloudfront:CreateInvalidation",
                       "cloudfront:UpdateCachePolicy", "cloudfront:UpdateOriginRequestPolicy"):
            self.assertIn(action, ROLE.split("  DeployEdge:\n", 1)[1].split("  DeployCadFunctions:\n")[0])

    def test_the_apis_boundary_is_what_its_function_does(self) -> None:
        self.assertIn("ManagedPolicyName: !Sub texttocad-api-${Stage}-boundary", self.boundary)
        allowed = set(re.findall(r"\b([a-z0-9]+:[A-Z][A-Za-z]+)\b", self.boundary))
        role = re.search(r"(?ms)^  ApiRole:\n.*?(?=^  \w+:\n)", TEMPLATE).group(0).split("Policies:", 1)[1]
        self.assertEqual(allowed, set(re.findall(r"\b([a-z0-9]+:[A-Z][A-Za-z]+)\b", role)))
        self.assertNotIn('"*"', self.boundary)
        self.assertNotIn("cad-fun", self.boundary)


class WorkflowTest(unittest.TestCase):
    def test_what_builds_holds_no_credential_and_what_holds_one_builds_nothing(self) -> None:
        jobs = _jobs(WORKFLOW)
        self.assertEqual(list(jobs), ["build", "deploy"])
        self.assertNotIn("id-token", jobs["build"])
        self.assertNotRegex(jobs["build"], r"(?m)^    environment:")
        self.assertIn("scripts/test/test-api.sh", jobs["build"])
        self.assertIn('api_aws.py package --out "$RUNNER_TEMP/package"', jobs["build"])
        self.assertIn("    needs: build\n", jobs["deploy"])
        self.assertIn("      id-token: write", jobs["deploy"])
        self.assertIn("    environment: hosted-${{ inputs.environment || 'production' }}\n", jobs["deploy"])
        self.assertIn('api_aws.py deploy --stage "$TARGET" --package "$RUNNER_TEMP/package/function.zip"', jobs["deploy"])
        self.assertNotRegex(jobs["deploy"], r"\bnpm |\bnpx |\bnode ")
        for path in ("/v1/health", "/v1/releases", "/v1/versions", "/v1/notices"):
            self.assertIn(path, jobs["deploy"])
        for each in re.findall(r"uses: (\S+)", WORKFLOW):
            if not each.startswith(("actions/", "./")):
                self.assertRegex(each, r"@[0-9a-f]{40}$")

    def test_nothing_deploys_anywhere_but_aws(self) -> None:
        for path in sorted(WORKFLOWS.glob("*.yml")):
            with self.subTest(workflow=path.name):
                self.assertNotRegex(path.read_text(encoding="utf-8"), r"(?i)cloudflare|wrangler")
        for gone in ("apps/api/wrangler.jsonc", "apps/docs/wrangler.jsonc", "apps/api/src/worker.mjs"):
            self.assertFalse((REPO_ROOT / gone).exists(), gone)
        lock = (REPO_ROOT / "package-lock.json").read_text(encoding="utf-8")
        for name in ("wrangler", "workerd", "@cloudflare/"):
            self.assertFalse(f'"node_modules/{name}' in lock, name)


if __name__ == "__main__":
    unittest.main()
