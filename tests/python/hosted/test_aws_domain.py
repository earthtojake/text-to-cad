"""A stage on its own domain (apps/hosted/template.yaml, scripts/deploy/hosted_aws.py): the template's alias and
certificate, the one canonical address CloudFront's functions hold every request to, the hosts the site answered at
before (which are sent on to it, but for the one-line installer), and the deploy script's ``certificate``,
``deploy --domain`` and ``mail`` over a stand-in for the AWS CLI. Nothing here asks AWS."""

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

TEMPLATE = REPO_ROOT / "apps" / "hosted" / "template.yaml"
DEPLOY_ROLE = REPO_ROOT / "apps" / "hosted" / "deploy-role.yaml"
SCRIPT = REPO_ROOT / "scripts" / "deploy" / "hosted_aws.py"
HOST = "cad.example"
FORMER = ("texttocad.example", "www.texttocad.example")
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
                                            "SubjectAlternativeNameSummaries": [each["domain"], *each.get("also", ())],
                                            "Status": each["status"]} for each in self.certificates]}

    def acm_request_certificate(self, options: dict[str, list[str]]) -> dict[str, Any]:
        assert options["region"] == ["us-east-1"] and options["validation-method"] == ["DNS"], options
        arn = ARN if not self.certificates else ARN[:-1] + str(len(self.certificates) + 1)
        self.certificates.append({"arn": arn, "domain": options["domain-name"][0], "status": "PENDING_VALIDATION",
                                  "named": 1, "also": options.get("subject-alternative-names", [])})
        return {"CertificateArn": arn}

    def acm_describe_certificate(self, options: dict[str, list[str]]) -> dict[str, Any]:
        held = self._certificate(options["certificate-arn"][0])
        held["named"] -= 1  # ACM names the record a moment after a request
        options = []
        for name in (held["domain"], *held.get("also", ())):
            option = {"DomainName": name, "ValidationMethod": "DNS"}
            if held["named"] < 0:
                option["ResourceRecord"] = {**RECORD, "Name": RECORD["Name"].replace(HOST, name)}
            options.append(option)
        return {"Certificate": {"CertificateArn": held["arn"], "Status": held["status"],
                                "DomainValidationOptions": options}}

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

    def test_with_the_hosts_before_it_the_certificate_names_each_and_one_that_does_not_is_not_it(self) -> None:
        self.asked("staging", HOST)  # the domain's alone: not the one that names the former hosts
        said = self.asked("staging", HOST, FORMER)
        self.assertEqual((said["requested"], said["former"]), (True, list(FORMER)))
        requested = [call for call in self.aws.calls if call[1] == "request-certificate"]
        self.assertEqual(len(requested), 2)
        at = requested[1].index("--subject-alternative-names")
        self.assertEqual(requested[1][at + 1:at + 3], FORMER)
        self.assertNotEqual(requested[0][requested[0].index("--idempotency-token") + 1],
                            requested[1][requested[1].index("--idempotency-token") + 1])
        # A record for each name, and asked again nothing more is requested.
        self.assertEqual([record["name"] for record in said["records"]],
                         [f"_a1b2c3.{name}" for name in (HOST, *FORMER)])
        self.assertFalse(self.asked("staging", HOST, FORMER)["requested"])
        self.aws.certificates[1]["status"] = "ISSUED"
        self.assertIn(f"deploy --stage staging --domain {HOST} --former {FORMER[0]} --former {FORMER[1]}",
                      self.asked("staging", HOST, FORMER)["next"])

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

    def test_the_hosts_before_it_are_the_stacks_with_a_certificate_that_names_them(self) -> None:
        self.aws.certificates.append({"arn": "arn:alone", "domain": HOST, "status": "ISSUED", "named": 0})
        with self.assertRaisesRegex(SystemExit, f"there is no certificate of {HOST} and {FORMER[0]} and {FORMER[1]} "
                                                f"in us-east-1: .*--domain {HOST} --former {FORMER[0]} --former"):
            self.deploy(domain=HOST, former=FORMER)
        self.aws.certificates.append({"arn": ARN, "domain": HOST, "status": "ISSUED", "named": 0, "also": FORMER})
        given = self.deploy(domain=HOST, former=FORMER)
        self.assertEqual((given["Domain"], given["FormerDomains"], given["CertificateArn"]),
                         (HOST, ",".join(FORMER), ARN))
        # The domain named without them takes them off; not named at all, they are kept; taken back, gone.
        self.assertEqual(self.deploy(domain=HOST)["FormerDomains"], "")
        self.assertIsNone(self.deploy()["FormerDomains"])
        self.assertEqual(self.deploy(no_domain=True)["FormerDomains"], "")
        with self.assertRaisesRegex(SystemExit, "give --domain too"):
            self.deploy(former=FORMER)

    def test_the_api_a_stages_feedback_goes_to_is_the_stacks_and_kept(self) -> None:
        # Named: the stack's ApiUrl, which the function is given (API_URL); not named, kept (CloudFormation's
        # previous value); taken away, none, and the stage offers no feedback.
        self.assertEqual(self.deploy(api="https://api.example/v1")["ApiUrl"], "https://api.example/v1")
        self.assertIsNone(self.deploy()["ApiUrl"])
        self.assertEqual(self.deploy(no_api=True)["ApiUrl"], "")
        template = (Path(__file__).resolve().parents[3] / "apps" / "hosted" / "template.yaml").read_text(encoding="utf-8")
        self.assertRegex(template, r'\n  ApiUrl:\n    Type: String\n    Default: ""\n')
        self.assertIn("          API_URL: !Ref ApiUrl\n", template)
        given = []
        self.script.deploy = lambda *args: given.append(args[-2:])
        self.script.main(["deploy", "--stage", "staging", "--api", "https://api.example/v1/"])
        self.script.main(["deploy", "--stage", "staging", "--no-api"])
        self.assertEqual(given, [("https://api.example/v1", False), (None, True)])
        for wrong in (["--api", "http://api.example/v1"], ["--api", "api.example"],
                      ["--api", "https://api.example/v1", "--no-api"]):
            with self.subTest(wrong=wrong), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.script.main(["deploy", "--stage", "staging", *wrong])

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


def _function_code(template: str, name: str, canonical: str, former: tuple[str, ...] = ()) -> str:
    """A CloudFront function's code as the template gives it, its ``${Canonical}`` the host given and its
    ``${Former}`` the hosts before it."""
    found = re.search(rf"\n  {name}:\n.*?FunctionCode: !Sub\n        - \|\n(.*?)\n        - Canonical:", template, re.S)
    return textwrap.dedent(found.group(1)).replace("${Canonical}", canonical).replace("${Former}", ",".join(former))


class TemplateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.template = TEMPLATE.read_text(encoding="utf-8")

    def test_the_domain_is_the_distributions_alias_and_certificate_and_the_origins_default(self) -> None:
        self.assertRegex(self.template, r"HasDomain: !And \[!Not \[!Equals \[!Ref Domain, \"\"\]\], "
                                        r"!Not \[!Equals \[!Ref CertificateArn, \"\"\]\]\]")
        distribution = re.search(r"\n  Distribution:.*?\n  (?=\S)", self.template, re.S).group(0)
        self.assertIn('- !If [HasFormerDomains, !Split [",", !Sub "${Domain},${FormerDomains}"], [!Ref Domain]]',
                      distribution)
        self.assertIn("HasFormerDomains: !And [!Condition HasDomain, !Not [!Equals [!Ref FormerDomains, \"\"]]]",
                      self.template)
        self.assertIn("{AcmCertificateArn: !Ref CertificateArn, SslSupportMethod: sni-only, "
                      "MinimumProtocolVersion: TLSv1.2_2021}", distribution)
        default = 'ORIGIN: !If [HasOrigin, !Ref Origin, !If [HasDomain, !Sub "https://${Domain}", ""]]'
        self.assertEqual(self.template.count(f"          {default}"), 3)
        self.assertEqual(self.template.count(f"          MCP_{default}"), 3)
        self.assertNotIn("ORIGIN: !Ref Origin", self.template)
        # Each origin of the API (the function's, the function's for what the site has no file for, and the event
        # socket's) carries the secret every request is checked for.
        self.assertEqual(distribution.count("[{HeaderName: x-cad-origin-secret, HeaderValue: !Ref OriginSecret}]"), 3)
        address = re.search(r"\n  Address:\n.*?\n  (?=\S)", self.template + "\n  X", re.S).group(0)
        self.assertIn('!If [HasDomain, !Sub "https://${Domain}", !Sub "https://${Distribution.DomainName}"]', address)

    def test_every_behaviour_holds_its_requests_to_the_one_address(self) -> None:
        distribution = re.search(r"\n  Distribution:.*?\n  (?=\S)", self.template, re.S).group(0)
        behaviours = [each for each in re.split(r"\n          - PathPattern: ", distribution)[1:]]
        default = re.search(r"DefaultCacheBehavior:.*?CacheBehaviors:", distribution, re.S).group(0)
        self.assertEqual(len(behaviours), 14)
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

    def run_function(self, name: str, canonical: str, events: list[dict[str, Any]],
                     former: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        code = _function_code(TEMPLATE.read_text(encoding="utf-8"), name, canonical, former)
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder, each) for each in ("code.js", "events.json", "run.mjs")]
            for path, text in zip(paths, (code, json.dumps(events), self.RUN)):
                path.write_text(text, encoding="utf-8")
            ran = subprocess.run(["node", str(paths[2]), str(paths[0]), str(paths[1])], capture_output=True, text=True,
                                 check=True)
        return json.loads(ran.stdout)

    @staticmethod
    def event(host: str, method: str = "GET", uri: str = "/p/x", querystring: dict | None = None,
              cookies: dict | None = None) -> dict[str, Any]:
        return {"request": {"method": method, "uri": uri, "querystring": querystring or {}, "cookies": cookies or {},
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

    def test_the_front_page_is_the_landing_page_or_the_home_for_a_browser_that_carries_a_session(self) -> None:
        signed = {"cad_session": {"value": "anything"}}
        landing, home, index, page, asset = self.run_function("SiteRequest", HOST, [
            self.event(HOST, uri="/"), self.event(HOST, uri="/", cookies=signed),
            self.event(HOST, uri="/index.html", cookies=signed), self.event(HOST, uri="/docs", cookies=signed),
            self.event(HOST, uri="/landing.html", cookies=signed)])
        self.assertEqual(landing["uri"], "/landing.html")
        for answered in (home, index):
            self.assertEqual((answered["statusCode"], answered["headers"]["location"]["value"],
                              answered["headers"]["cache-control"]["value"]), (302, "/home", "no-store"))
        # Only the front page is decided by the cookie: every other path of the site is the site's for everyone, the
        # landing page by its own name among them, which a browser sent back from the home is never sent from again.
        self.assertEqual((page["uri"], asset["uri"]), ("/docs", "/landing.html"))

    def test_the_hosts_before_it_send_a_read_to_the_domain_and_answer_the_installer_themselves(self) -> None:
        events = [self.event(host, uri=uri) for host in FORMER for uri in ("/install.sh", "/install.ps1", "/install.py")]
        for answered, event in zip(self.run_function("SiteRequest", HOST, events, FORMER), events, strict=True):
            self.assertEqual(answered["uri"], event["request"]["uri"])  # in place: no redirect
            self.assertNotIn("statusCode", answered)
        root, page, markdown, queried, posted = self.run_function("SiteRequest", HOST, [
            self.event(FORMER[0], uri="/"), self.event(FORMER[1], uri="/docs/install"),
            self.event(FORMER[1], uri="/docs/install.md"),
            self.event(FORMER[0], uri="/privacy-policy", querystring={"a": {"value": "1"}}),
            self.event(FORMER[0], "POST", "/install.sh.x")], FORMER)
        self.assertEqual([each["headers"]["location"]["value"] for each in (root, page, markdown, queried)],
                         [f"https://{HOST}/", f"https://{HOST}/docs/install", f"https://{HOST}/docs/install.md",
                          f"https://{HOST}/privacy-policy?a=1"])
        self.assertEqual({each["statusCode"] for each in (root, page, markdown, queried)}, {308})
        self.assertEqual(posted["statusCode"], 403)
        # The installer is theirs alone: CloudFront's own address, and a host that is none of the stage's, are sent on
        # as any path is; and with no former host named none is one, whatever the request says.
        other, unknown = self.run_function("SiteRequest", HOST, [
            self.event("d111.cloudfront.net", uri="/install.sh"), self.event("", uri="/install.sh")], FORMER)
        self.assertEqual((other["statusCode"], unknown["statusCode"]), (308, 308))
        none, = self.run_function("SiteRequest", HOST, [self.event(FORMER[0], uri="/install.sh")])
        self.assertEqual(none["headers"]["location"]["value"], f"https://{HOST}/install.sh")
        # The domain's own installer is the domain's, as before; the API's paths at a former host are sent on too.
        own, = self.run_function("SiteRequest", HOST, [self.event(HOST, uri="/install.sh")], FORMER)
        self.assertEqual(own["uri"], "/install.sh")
        api, = self.run_function("ForwardedHost", HOST, [self.event(FORMER[0], uri="/api/server")])
        self.assertEqual(api["headers"]["location"]["value"], f"https://{HOST}/api/server")


if __name__ == "__main__":
    unittest.main()
