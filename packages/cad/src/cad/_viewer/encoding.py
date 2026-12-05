"""``decodeURIComponent``, ported byte for byte from JavaScript (``strict_decode_uri_component``).

Python's ``urllib.parse.unquote`` raises for nothing; JavaScript's decoder throws on a malformed
escape, on overlong UTF-8 and on a lone surrogate, and the page's static server depends on the
throw. It is pinned against Node's own decoder by the parity test's fixture
(``golden/golden.json``). Do not "simplify" it without regenerating that fixture and watching it fail.
"""

from __future__ import annotations

import string

__all__ = ["UriError", "strict_decode_uri_component"]


class UriError(ValueError):
    """Raised where JavaScript raises ``URIError``.

    ``decodeURIComponent`` throws on a malformed escape, on overlong UTF-8 and
    on a lone surrogate, and callers depend on that throw: ``_serve_dist`` maps
    it to 400 "Bad request".
    ``urllib.parse.unquote`` raises for none of the three.
    """


# --- strict decodeURIComponent -------------------------------------------

_HEX_DIGITS = frozenset(string.hexdigits)


def strict_decode_uri_component(value: str) -> str:
    """``decodeURIComponent`` including its throws.

    Percent escapes are decoded in RUNS and each run is validated as UTF-8, so
    a malformed escape, an overlong sequence (``%C0%AF``) and a lone surrogate
    (``%ED%A0%80``) all raise, exactly as the JS does. Literal characters pass
    through untouched.
    """
    out: list[str] = []
    index = 0
    length = len(value)
    while index < length:
        if value[index] != "%":
            out.append(value[index])
            index += 1
            continue
        buffer = bytearray()
        while index < length and value[index] == "%":
            pair = value[index + 1 : index + 3]
            if len(pair) != 2 or pair[0] not in _HEX_DIGITS or pair[1] not in _HEX_DIGITS:
                raise UriError("URI malformed")
            buffer.append(int(pair, 16))
            index += 3
        try:
            out.append(buffer.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise UriError("URI malformed") from exc
    return "".join(out)
