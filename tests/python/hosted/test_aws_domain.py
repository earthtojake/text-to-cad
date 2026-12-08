"""A stage on its own domain (apps/hosted/aws/template.yaml, scripts/deploy/hosted_aws.py): the template's alias and
certificate, the one canonical address CloudFront's functions hold every request to, and the deploy script's
``certificate``, ``deploy --domain`` and ``mail`` over a stand-in for the AWS CLI. Nothing here asks AWS."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from tests.python.support.paths import REPO_ROOT

TEMPLATE = REPO_ROOT / "apps" / "hosted" / "aws" / "template.yaml"
DEPLOY_ROLE = REPO_ROOT / "apps" / "hosted" / "aws" / "deploy-role.yaml"
SCRIPT = REPO_ROOT / "scripts" / "deploy" / "hosted_aws.py"
HOST = "cad.example"
ARN = "arn:aws:acm:us-east-1:000000000000:certificate/0f0e0d0c-0000-4000-8000-000000000001"
RECORD = {"Name": "_a1b2c3.cad.example.", "Type": "CNAME", "Value": "_d4e5f6.acm-validations.aws."}


def script() -> Any:
    spec = importlib.util.spec_from_file_location("hosted_aws_domain", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeAws:
    """The AWS CLI as the script runs it (``aws(*args)``), answering ACM's and SES's calls from what it holds, and
    recording each call."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.certificates: list[dict[str, Any]] = []  # each {"arn", "domain", "status", "named"}
        self.identities: dict[str, dict[str, Any]] = {}
        self.production = False

    def __call__(self, *args: str, check: bool = True, environment: Any = None) -> subprocess.CompletedProcess:
        self.calls.append(args)
        service, operation = args[0], args[1]
        answer = getattr(self, f"{service}_{operation}".replace("-", "_"))(self._options(args[2:]))
        code, out, err = answer if isinstance(answer, tuple) else (0, answer, "")
        if check and code:
            raise subprocess.CalledProcessError(code, ["aws", *args], out, err)
        return subprocess.CompletedProcess(["aws", *args], code, json.dumps(out) if out is not None else "", err)

    @staticmethod
    def _options(args: tuple[str, ...]) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        name = None
        for each in args:
            if each.startswith("--"):
                name = each[2:]
                found.setdefault(name, [])
            elif name is not None:
                found[name].append(each)
        return found

    def _certificate(self, arn: str) -> dict[str, Any]:
        return next(each for each in self.certificates if each["arn"] == arn)

    def acm_list_certificates(self, options: dict[str, list[str]]) -> dict[str, Any]:
        assert options["region"] == ["us-east-1"], options
        return {"CertificateSummaryList": [{"CertificateArn": each["arn"], "DomainName": each["domain"],
                                            "Status": each["status"]} for each in self.certificates]}

    def acm_request_certificate(self, options: dict[str, list[str]]) -> dict[str, Any]:
        assert options["region"] == ["us-east-1"] and options["validation-method"] == ["DNS"], options
        self.certificates.append({"arn": ARN, "domain": options["domain-name"][0], "status": "PENDING_VALIDATION",
                                  "named": 1})
        return {"CertificateArn": ARN}

    def acm_describe_certificate(self, options: dict[str, list[str]]) -> dict[str, Any]:
        held = self._certificate(options["certificate-arn"][0])
        held["named"] -= 1  # ACM names the record a moment after a request
        option = {"DomainName": held["domain"], "ValidationMethod": "DNS"}
        if held["named"] < 0:
            option["ResourceRecord"] = RECORD
        return {"Certificate": {"CertificateArn": held["arn"], "Status": held["status"],
                                "DomainValidationOptions": [option]}}

    def sesv2_get_email_identity(self, options: dict[str, list[str]]) -> Any:
        held = self.identities.get(options["email-identity"][0])
        if held is None:
            return 254, None, "An error occurred (NotFoundException) when calling the GetEmailIdentity operation"
        return held

    def sesv2_create_email_identity(self, options: dict[str, list[str]]) -> dict[str, Any]:
        domain = options["email-identity"][0]
        self.identities[domain] = {"IdentityType": "DOMAIN", "VerifiedForSendingStatus": False,
                                   "DkimAttributes": {"Status": "PENDING", "Tokens": ["t1", "t2", "t3"],
                                                      "SigningAttributesOrigin": "AWS_SES"}}
        return {"VerifiedForSendingStatus": False}

    def sesv2_get_account(self, options: dict[str, list[str]]) -> dict[str, Any]:
        return {"ProductionAccessEnabled": self.production, "SendingEnabled": True}


class CertificateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.script, self.aws = script(), FakeAws()
        self.script.aws = self.aws

    def asked(self, *args: str) -> dict[str, Any]:
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            said = self.script.certificate(*args, sleep=lambda _seconds: None)
        self.assertEqual(json.loads(printed.getvalue()), said)
        return said

    def test_a_certificate_is_requested_once_by_dns_and_its_record_printed(self) -> None:
        said = self.asked("staging", HOST)
        self.assertEqual((said["requested"], said["status"], said["certificate"], said["region"]),
                         (True, "PENDING_VALIDATION", ARN, "us-east-1"))
        self.assertEqual(said["records"], [{"type": "CNAME", "name": "_a1b2c3.cad.example",
                                            "value": "_d4e5f6.acm-validations.aws"}])
        self.assertIn("DNS only (not proxied)", said["next"])
        requested = [call for call in self.aws.calls if call[1] == "request-certificate"]
        self.assertEqual(len(requested), 1)
        self.assertIn("Key=stage,Value=staging", requested[0])
        # Asked again: the same certificate, no second request; once issued, it says to deploy.
        self.assertFalse(self.asked("staging", HOST)["requested"])
        self.aws.certificates[0]["status"] = "ISSUED"
        issued = self.asked("staging", HOST)
        self.assertEqual((issued["status"], issued["requested"]), ("ISSUED", False))
        self.assertIn(f"deploy --stage staging --domain {HOST}", issued["next"])
        self.assertEqual(len([call for call in self.aws.calls if call[1] == "request-certificate"]), 1)
        # Nothing but ACM was asked: no DNS record is made here.
        self.assertEqual({call[0] for call in self.aws.calls}, {"acm"})

    def test_one_that_failed_is_not_reused(self) -> None:
        self.aws.certificates.append({"arn": "arn:failed", "domain": HOST, "status": "FAILED", "named": 0})
        self.assertTrue(self.asked("staging", HOST)["requested"])

    def test_a_host_is_one_dns_name(self) -> None:
        self.assertEqual(self.script._host("Cad.Example."), HOST)
        for bad in ("https://cad.example", "cad.example/x", "localhost", "-cad.example", ""):
            with self.subTest(bad=bad), self.assertRaises(Exception):
                self.script._host(bad)


class DeployTest(unittest.TestCase):
    """``deploy --domain``: the certificate found first, then the stack's parameters as it passes them."""

    FOUND = {
        "Bucket": "b",
        "Address": "https://d111.cloudfront.net",
        "DistributionAddress": "https://d111.cloudfront.net",
    }

    def setUp(self) -> None:
        self.script, self.aws = script(), FakeAws()
        self.script.aws = self.aws
        self.deployed: list[dict[str, Any]] = []
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        zipped = Path(folder.name, "function.zip")
        zipped.write_bytes(b"zip")
        self.script.package = lambda out: (zipped, "digest")
        self.script.outputs = lambda stage: dict(self.FOUND)
        self.script.parameter = lambda stage, name: {"Origin": "https://d111.cloudfront.net"}.get(name, "")
        self.script.origin_secret = lambda stage: "vouch"
        self.script._deploy_stack = lambda stage, key="", digest="", bucket="", **more: self.deployed.append(more)
        self.aws.s3api_put_object = lambda options: {}

    def deploy(self, **options: Any) -> dict[str, Any]:
        with contextlib.redirect_stdout(io.StringIO()):
            self.script.deploy("staging", **options)
        return self.deployed[-1]

    def test_a_domain_whose_certificate_is_not_issued_is_refused_before_anything_changes(self) -> None:
        with self.assertRaisesRegex(SystemExit, f"there is no certificate of {HOST} in us-east-1: .*certificate "
                                                f"--stage staging --domain {HOST} requests one"):
            self.deploy(domain=HOST)
        self.aws.certificates.append({"arn": ARN, "domain": HOST, "status": "PENDING_VALIDATION", "named": 0})
        with self.assertRaisesRegex(SystemExit, f"the certificate of {HOST} is not issued yet"):
            self.deploy(domain=HOST)
        self.assertEqual(self.deployed, [])

    def test_with_its_certificate_issued_the_domain_and_its_origin_are_the_stacks(self) -> None:
        self.aws.certificates += [{"arn": "arn:other", "domain": "other.example", "status": "ISSUED", "named": 0},
                                  {"arn": ARN, "domain": HOST, "status": "ISSUED", "named": 0}]
        given = self.deploy(domain=HOST)
        self.assertEqual((given["Domain"], given["CertificateArn"], given["Origin"]), (HOST, ARN, f"https://{HOST}"))
        self.assertEqual(self.deploy(domain=HOST, origin="https://elsewhere.example")["Origin"],
                         "https://elsewhere.example")
        # Not named: kept as the stack has it (CloudFormation's previous value).
        kept = self.deploy()
        self.assertEqual((kept["Domain"], kept["CertificateArn"]), (None, None))
        # Taken back: no alias, and CloudFront's own address the origin.
        back = self.deploy(no_domain=True)
        self.assertEqual((back["Domain"], back["CertificateArn"], back["Origin"]),
                         ("", "", "https://d111.cloudfront.net"))

    def test_the_command_line_takes_one_or_the_other(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.script.main(["deploy", "--stage", "staging", "--domain", HOST, "--no-domain"])
        for command in ("certificate", "mail"):
            with self.subTest(command=command), contextlib.redirect_stdout(io.StringIO()) as printed, \
                    self.assertRaises(SystemExit) as ended:
                self.script.main([command, "--help"])
            self.assertEqual(ended.exception.code, 0)
            self.assertIn("--domain HOST", printed.getvalue())


class MailTest(unittest.TestCase):
    def setUp(self) -> None:
        self.script, self.aws = script(), FakeAws()
        self.script.aws = self.aws

    def asked(self) -> dict[str, Any]:
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            said = self.script.mail("staging", HOST)
        self.assertEqual(json.loads(printed.getvalue()), said)
        return said

    def test_the_identity_is_made_once_and_its_three_records_printed(self) -> None:
        said = self.asked()
        found = (said["made"], said["verified"], said["dkim"], said["sandbox"])
        self.assertEqual(found, (True, False, "PENDING", True))
        self.assertEqual(said["records"], [{"type": "CNAME", "name": f"t{each}._domainkey.{HOST}",
                                            "value": f"t{each}.dkim.amazonses.com"} for each in (1, 2, 3)])
        self.assertIn("sandbox", said["next"])
        self.assertFalse(self.asked()["made"])
        self.assertEqual(len([call for call in self.aws.calls if call[1] == "create-email-identity"]), 1)
        # Verified, and out of the sandbox: ready to mail from.
        self.aws.identities[HOST].update(VerifiedForSendingStatus=True, DkimAttributes={
            "Status": "SUCCESS", "Tokens": ["t1", "t2", "t3"]})
        self.aws.production = True
        ready = self.asked()
        self.assertEqual((ready["verified"], ready["sandbox"]), (True, False))
        self.assertIn(f"--mail-from login@{HOST}", ready["next"])
        self.assertEqual({call[0] for call in self.aws.calls}, {"sesv2"})


def _function_code(template: str, name: str, canonical: str) -> str:
    """A CloudFront function's code as the template gives it, its ``${Canonical}`` the host given."""
    found = re.search(rf"\n  {name}:\n.*?FunctionCode: !Sub\n        - \|\n(.*?)\n        - Canonical:", template, re.S)
    return textwrap.dedent(found.group(1)).replace("${Canonical}", canonical)


class TemplateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.template = TEMPLATE.read_text(encoding="utf-8")

    def test_the_domain_is_the_distributions_alias_and_certificate_and_the_origins_default(self) -> None:
        self.assertRegex(self.template, r"HasDomain: !And \[!Not \[!Equals \[!Ref Domain, \"\"\]\], "
                                        r"!Not \[!Equals \[!Ref CertificateArn, \"\"\]\]\]")
        distribution = re.search(r"\n  Distribution:.*?\n  (?=\S)", self.template, re.S).group(0)
        self.assertIn("Aliases: !If [HasDomain, [!Ref Domain], !Ref AWS::NoValue]", distribution)
        self.assertIn("{AcmCertificateArn: !Ref CertificateArn, SslSupportMethod: sni-only, "
                      "MinimumProtocolVersion: TLSv1.2_2021}", distribution)
        default = 'ORIGIN: !If [HasOrigin, !Ref Origin, !If [HasDomain, !Sub "https://${Domain}", ""]]'
        self.assertEqual(self.template.count(f"          {default}"), 3)
        self.assertEqual(self.template.count(f"          MCP_{default}"), 3)
        self.assertNotIn("ORIGIN: !Ref Origin", self.template)
        # Both origins of the API carry the secret every request is checked for.
        self.assertEqual(distribution.count("[{HeaderName: x-cad-origin-secret, HeaderValue: !Ref OriginSecret}]"), 2)
        address = re.search(r"\n  Address:\n.*?\n  (?=\S)", self.template + "\n  X", re.S).group(0)
        self.assertIn('!If [HasDomain, !Sub "https://${Domain}", !Sub "https://${Distribution.DomainName}"]', address)

    def test_every_behaviour_holds_its_requests_to_the_one_address(self) -> None:
        distribution = re.search(r"\n  Distribution:.*?\n  (?=\S)", self.template, re.S).group(0)
        behaviours = [each for each in re.split(r"\n          - PathPattern: ", distribution)[1:]]
        default = re.search(r"DefaultCacheBehavior:.*?CacheBehaviors:", distribution, re.S).group(0)
        self.assertEqual(len(behaviours), 15)
        for behaviour in [default, *behaviours]:
            with self.subTest(behaviour=behaviour.split("\n", 1)[0]):
                function = re.search(r"FunctionARN: !GetAtt (\w+)\.FunctionMetadata", behaviour)
                self.assertIsNotNone(function)
                self.assertIn("var elsewhere = canonical(request);",
                              _function_code(self.template, function.group(1), HOST))

    def test_the_deploy_role_may_read_the_certificate_and_nothing_more_of_acm(self) -> None:
        role = DEPLOY_ROLE.read_text(encoding="utf-8")
        self.assertEqual(sorted(set(re.findall(r"\bacm:[A-Z]\w+", role))), ["acm:DescribeCertificate",
                                                                       "acm:ListCertificates"])
        # Nor any mail identity or DNS record: what the role's own policies allow, which the boundary beside them
        # (what a function of the stage may be given, sending its mail among it) is not.
        policies = role.split("\n  Role:\n", 1)[1]
        self.assertIn("iam:CreateRole", policies)
        self.assertNotRegex(policies, r"\b(ses|sesv2|route53):")


@unittest.skipIf(shutil.which("node") is None, "node is not on PATH")
class CanonicalTest(unittest.TestCase):
    """CloudFront's viewer-request functions, run in Node as CloudFront runs them (their code alone)."""

    RUN = """
import { readFileSync } from 'node:fs';
const [code, events] = [readFileSync(process.argv[2], 'utf8'), JSON.parse(readFileSync(process.argv[3], 'utf8'))];
const handler = new Function(code + '\\nreturn handler;')();
console.log(JSON.stringify(events.map((event) => handler(event))));
"""

    def run_function(self, name: str, canonical: str, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        code = _function_code(TEMPLATE.read_text(encoding="utf-8"), name, canonical)
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder, each) for each in ("code.js", "events.json", "run.mjs")]
            for path, text in zip(paths, (code, json.dumps(events), self.RUN)):
                path.write_text(text, encoding="utf-8")
            ran = subprocess.run(["node", str(paths[2]), str(paths[0]), str(paths[1])], capture_output=True, text=True,
                                 check=True)
        return json.loads(ran.stdout)

    @staticmethod
    def event(host: str, method: str = "GET", uri: str = "/p/x", querystring: dict | None = None) -> dict[str, Any]:
        return {"request": {"method": method, "uri": uri, "querystring": querystring or {}, "cookies": {},
                            "headers": {"host": {"value": host}}}, "viewer": {"ip": "203.0.113.7"}}

    def test_with_a_domain_cloudfronts_own_address_sends_a_read_there_and_refuses_the_rest(self) -> None:
        own = "d111.cloudfront.net"
        query = {"a": {"value": "1", "multiValue": [{"value": "1"}, {"value": "2"}]}, "b": {"value": "x%20y"},
                 "c": {"value": ""}}
        for name in ("ForwardedHost", "SiteRequest"):
            with self.subTest(name=name):
                moved, head, posted, there = self.run_function(name, HOST, [
                    self.event(own, querystring=query), self.event(own, "HEAD", "/"), self.event(own, "POST", "/mcp"),
                    self.event(HOST, uri="/assets/x.js")])
                self.assertEqual((moved["statusCode"], moved["headers"]["location"]["value"]),
                                 (308, f"https://{HOST}/p/x?a=1&a=2&b=x%20y&c"))
                self.assertEqual(head["headers"]["location"]["value"], f"https://{HOST}/")
                self.assertEqual((posted["statusCode"], "location" in posted["headers"]), (403, False))
                self.assertNotIn("statusCode", there)  # the domain's own: on its way
                self.assertEqual(there["uri"], "/assets/x.js")
        forwarded, = self.run_function("ForwardedHost", HOST, [self.event(HOST)])
        self.assertEqual((forwarded["headers"]["x-forwarded-host"]["value"],
                          forwarded["headers"]["x-viewer-address"]["value"]), (HOST, "203.0.113.7"))

    def test_without_a_domain_every_host_goes_on_as_before(self) -> None:
        own = "d111.cloudfront.net"
        for name in ("ForwardedHost", "SiteRequest"):
            with self.subTest(name=name):
                for answered in self.run_function(name, "", [self.event(own), self.event(own, "POST", "/mcp")]):
                    self.assertNotIn("statusCode", answered)
        landing, = self.run_function("SiteRequest", "", [self.event(own, uri="/")])
        self.assertEqual(landing["uri"], "/landing.html")


if __name__ == "__main__":
    unittest.main()
