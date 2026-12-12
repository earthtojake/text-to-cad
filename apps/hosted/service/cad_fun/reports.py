"""``/report``: the report form, which anyone may use with no account (``GET``), and a report taken (``POST``).

The form is the static site's page ``report`` (``apps/hosted/site/pages/report.ts``), which the function fills in:
the link reported (``?link=``, as a shared document's page's Report link gives it), and, where a report was not
taken, what was given and why it was not (its marks, ``MARKS``). A report is the document's link (any address whose
path is ``/p/<id>``), a reason from the rules' list (``moderation.REASONS``), the reporter's own words (at most
``moderation.WORDS`` characters) and, where they give one, their address; a body of at most ``BODY`` bytes. Every
field is kept as printable text alone (no C0 or C1 control character, no format character), so nothing in it acts on
the operator's mail or terminal. Taken, it is kept (``Moderation.report``) and answered by ``303`` to the page that
thanks the reporter (``/report-sent``). Every report of a well-formed link is answered alike: whether the link names
a document, whether it is shared, and whose it is are never said, and no count of everyone's refuses one (a report is
one small item: a day's total would let whoever is reported silence the form). Too many reports from one address
(``Limits.report``) are answered 429 with ``Retry-After`` and the abuse address to write to.

**The operator's notice** (``notify(subject, text)``: the stack's topic, which mails whoever it names). Told only of a
report whose link names a document that exists and is shared now (a report of nothing anyone can see is kept and
listed, not mailed), of each document once a day (``Limits.noticed``), and within the day's ``limits.NOTICES_A_DAY``
notices, the mailbox's guard, the last of which says so. The notice names the document by the service's own link,
``<origin>/p/<id>``, built from its id: never the address the reporter typed.
"""

from __future__ import annotations

import base64
import hashlib
import re
import sys
import traceback
from collections.abc import Callable
from typing import Any
from urllib.parse import unquote, urlsplit

from cad.hosted import ids

from .auth.accounts import plausible_email
from .auth.basics import escape, form_pairs, origin_of, said_length, send
from .limits import NOTICES_A_DAY, Limits
from .moderation import ADDRESS, LINK, REASONS, WORDS, Moderation

__all__ = ["BODY", "MARKS", "PATH", "Reports", "SENT"]

PATH = "/report"
SENT = "/report-sent"
BODY = 16 * 1024
# What the site's page holds for the function to fill in: the notice, each field's value, each reason's choice.
MARKS = ("{{notice}}", "{{link}}", "{{words}}", "{{address}}", *(f"{{{{reason:{key}}}}}" for key in REASONS))
_PAGE = "report"
_DOCUMENT = re.compile(r"/p/([0-9a-f-]{36})(?:[/?#]|$)")
# A page of the service's own: never framed, never kept, no referrer to another site. Its policy is ``_policy``'s.
_HEADERS = (("x-frame-options", "DENY"), ("referrer-policy", "same-origin"), ("x-content-type-options", "nosniff"),
            ("cache-control", "no-store"))
_STYLE = re.compile(r"<style>(.*?)</style>", re.DOTALL)
# The form where the site's page is not deployed (a test's, or a stage's before its site): its marks and fields alone.
_BARE = ("<!doctype html><title>Report</title>{{notice}}<form method=post action=/report>"
         "<input name=link value=\"{{link}}\">"
         + "".join(f"<input type=radio name=reason value={key} {{{{reason:{key}}}}}>" for key in REASONS)
         + "<textarea name=words>{{words}}</textarea><input name=address value=\"{{address}}\"></form>")


def document_of(link: str) -> str | None:
    """The id of the document a link names (its path ``/p/<id>``), or None."""
    found = _DOCUMENT.search(urlsplit(link.strip()).path if "://" in link else unquote(link.strip()))
    return found.group(1) if found and ids.is_id(found.group(1)) else None


def _policy(page: str) -> str:
    """The form's content security policy: pictures of the service's own, no script, never framed, its form posting
    to the service; and the one stylesheet in the page's head as its only style, by its SHA-256, as the page's own
    policy names it (the site's build's, ``apps/hosted/site.mjs``): no style at all where the page has none."""
    found = _STYLE.search(page)
    style = "'none'" if found is None else (
        "'sha256-" + base64.b64encode(hashlib.sha256(found.group(1).encode("utf-8")).digest()).decode("ascii") + "'")
    return (f"default-src 'none'; style-src {style}; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
            "form-action 'self'")


def _printable(text: str, lines: bool = False) -> str:
    """``text`` with no character that is not printable (C0 and C1 controls, format characters such as the bidi
    overrides, line and paragraph separators), its line breaks kept where ``lines``."""
    return "".join(char for char in text.replace("\r\n", "\n") if (lines and char == "\n") or char.isprintable())


def _one_line(text: str, most: int) -> str:
    return " ".join(_printable(text.replace("\n", " ")).split())[:most]


def _words(text: str) -> str:
    """The reporter's words: their lines kept, any other control character dropped, at most ``WORDS`` characters."""
    return _printable(text, lines=True).strip()[:WORDS]


class Reports:
    """The form and its reports (the module), over the store's static site (``site_file``), the moderation table,
    the limits and the operator's notice."""

    def __init__(self, moderation: Moderation, site_file: Callable[[str], bytes | None], limits: Limits,
                 notify: Callable[[str, str], None] | None = None, stage: str = "", origin: str = "") -> None:
        self.moderation, self.site_file, self.limits, self.notify, self.stage = (
            moderation, site_file, limits, notify, stage)
        self.origin = origin.rstrip("/")  # the service's own (``ORIGIN``); empty, the request's

    def answers(self, request: Any, response: Any) -> bool:
        """Answer ``/report``; False for any other path."""
        if request.path != PATH:
            return False
        if request.method in ("GET", "HEAD"):
            link = request.query.get("link") or ""
            self._form(response, 200, link=link[:LINK] if document_of(link) else "")
        elif request.method == "POST":
            self._take(request, response)
        else:
            send(response, 405, b"", "", [("allow", "GET, HEAD, POST")])
        return True

    def _form(self, response: Any, status: int, *, notice: str = "", link: str = "", reason: str = "",
              words: str = "", address: str = "", headers: tuple[tuple[str, str], ...] = ()) -> None:
        page = (self.site_file(_PAGE) or _BARE.encode()).decode("utf-8")
        filled = {"{{notice}}": f'<p class="refusal" role="alert">{escape(notice)}</p>' if notice else "",
                  "{{link}}": escape(link), "{{words}}": escape(words), "{{address}}": escape(address)}
        filled.update({f"{{{{reason:{key}}}}}": "checked" if key == reason else "" for key in REASONS})
        for mark, value in filled.items():
            page = page.replace(mark, value)
        send(response, status, page.encode("utf-8"), "text/html; charset=utf-8",
             [("content-security-policy", _policy(page)), *_HEADERS, *headers])

    def _take(self, request: Any, response: Any) -> None:
        said = said_length(request)
        if said is None:  # a length that is not a number: no form sends it
            return self._form(response, 400, notice="That report could not be read: send it again from this form.")
        if said > BODY:
            return self._form(response, 413, notice="That report is too long: say it in fewer words.")
        body = request.body()
        if len(body) > BODY:
            return self._form(response, 413, notice="That report is too long: say it in fewer words.")
        given = dict(form_pairs(body))
        link = _one_line(given.get("link", ""), LINK)
        reason = given.get("reason", "")
        words = _words(given.get("words", ""))
        address = _one_line(given.get("address", ""), ADDRESS)
        kept = {"link": link, "reason": reason if reason in REASONS else "", "words": words, "address": address}
        document = document_of(link)
        if document is None:
            return self._form(response, 400, notice="Give the document's link: the address of its page, which ends "
                                                    "in /p/ and its id.", **kept)
        if reason not in REASONS:
            return self._form(response, 400, notice="Choose why you are reporting it.", **kept)
        if address and not plausible_email(address):
            return self._form(response, 400, notice="That is no email address: give yours, or leave it empty.", **kept)
        wait = self.limits.report(request)
        if wait is not None:
            return self._form(response, 429, notice="Too many reports from here for now: try again later, or write "
                                                    "to contact@cad.fun.", headers=(("retry-after", str(wait)),),
                              **kept)
        ident = self.moderation.report(link=link, document=document, reason=reason, words=words,
                                       address=address or None)
        self._tell(ident, f"{self.origin or origin_of(request)}/p/{document}", document, reason, words, address)
        send(response, 303, b"", "", [("location", SENT), ("cache-control", "no-store")])

    def _tell(self, ident: str, link: str, document: str, reason: str, words: str, address: str) -> None:
        """Tell the operator of a report (the module's **notice**): of a document shared now, once a day each, while
        the day's notices are within their limit; a notice that fails is logged, and the report is kept either
        way. ``link`` is the service's own, built from the document's id."""
        if self.notify is None:
            return
        try:
            record = self.moderation.store.document(document) if self.moderation.store is not None else None
            if record is None or not record.get("shared") or record.get("taken_down"):
                return
            if not self.limits.noticed(document):
                return
            told = self.limits.notice()
            if told > NOTICES_A_DAY:
                return
            last = ("\n\nThis is the day's last notice: the day's other reports are kept, and listed by the command "
                    "above.") if told == NOTICES_A_DAY else ""
            stage = f" ({self.stage})" if self.stage else ""
            self.notify(f"cad.fun{stage}: a report ({reason})"[:100],
                        f"A report on cad.fun{stage}: {ident}\n\nLink: {link}\nDocument: {document}\nReason: {reason} "
                        f"({REASONS[reason]})\nFrom: {address or '(no address given)'}\n\n{words or '(no words)'}\n\n"
                        f"See it, and act on it: scripts/deploy/hosted_aws.py reports --stage "
                        f"{self.stage or '<stage>'} --show {ident}{last}\n")
        except Exception:  # noqa: BLE001 -- logged whole; the report is kept
            traceback.print_exc(file=sys.stderr)
