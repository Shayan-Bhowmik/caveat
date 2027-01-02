"""Removes secrets from a run before it is saved.

Each secret becomes a label such as [email:3f9a1c2b]. The same secret always gets the same label, so
two different emails stay different. The code is made with a random key that stays on this PC, so
nobody without that key can check a guess against it.
"""

import hashlib
import hmac
import json
import re
import secrets
from collections.abc import Sequence
from pathlib import Path
from typing import Any

LABEL = re.compile(r"\[(?:card|email|key|secret|custom):[0-9a-f]{8}\]")

_NAME = r"(?:api[_-]?key|access[_-]?key|private[_-]?key|secret|passw(?:or)?d|passphrase|token)"
# A value with a name like these is always a secret. "tokens", as in a token count, is not one.
_SECRET_NAME = re.compile(rf"(?i).*{_NAME}|(?:proxy-)?authorization")

_PATTERNS = [
    ("key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"),
    ("key", r"\beyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]*"),  # JSON Web Token
    ("key", r"\b(?:sk|pk|rk)[-_][\w-]{16,}"),  # OpenAI, Anthropic, Stripe
    ("key", r"\b(?:gh[pousr]_|github_pat_|glpat-|xox[a-z]-|hf_|npm_|pypi-|sbp_)[\w-]{10,}"),
    ("key", r"\bcav_[\w-]{20,}"),  # Caveat's own upload tokens
    ("key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),  # Amazon
    ("key", r"\bAIza[\w-]{30,}"),  # Google
    ("key", r"(?i)(?<=\bbearer )[\w.~+/=-]{12,}"),
    ("secret", r"(?<=://)[^\s/:@]*:[^\s/@]+(?=@)"),  # user:password@ in an address
    ("email", r"[\w.+-]+(?:@|%40)[\w-]+(?:\.[\w-]+)+"),
]
_CARD = re.compile(
    r"(?<!\w)(?:\d{13,19}|\d{4}([ -])\d{4}\1\d{4}\1\d{1,7}|\d{4}([ -])\d{6}\2\d{5})(?!\w)"
)
_ASSIGNED = re.compile(  # password = "...", api_key: ..., Authorization: Basic ...
    rf"(?i)((?:{_NAME}\\?[\"']?\s*[:=]\s*|\bauthorization\\?[\"']?\s*[:=]\s*(?:basic |bearer )?))"
    r"(\\?\"[^\"]*\"|'[^']*'|[^\s\"',;&}]+)"
)


def load_key(folder: Path) -> bytes:
    """The random key of this project. Made once, so labels stay the same between recordings."""
    file = folder / ".caveat" / "redact.key"
    file.parent.mkdir(parents=True, exist_ok=True)
    try:
        with file.open("xb") as new:
            new.write(secrets.token_bytes(32))
    except FileExistsError:
        pass
    key = file.read_bytes()
    if len(key) != 32:
        raise OSError(f"{file} is damaged. Delete it, then record again")
    return key


class Redactor:
    def __init__(self, key: bytes, custom: Sequence[str] = ()):
        self._key = key
        self._patterns = [("custom", re.compile(pattern)) for pattern in custom]
        self._patterns += [(kind, re.compile(text, re.DOTALL)) for kind, text in _PATTERNS]

    def clean(self, data: Any) -> Any:
        """A copy of this JSON data without its secrets."""
        found: set[str] = set()
        cleaned = self._walk(data, found)
        # A password found in one place may be repeated in a sentence somewhere else.
        return self._replace(cleaned, sorted(found, key=len, reverse=True)) if found else cleaned

    def _label(self, kind: str, secret: str) -> str:
        if LABEL.fullmatch(secret):
            return secret
        code = hmac.new(self._key, secret.encode("utf-8", "surrogatepass"), hashlib.sha256)
        return f"[{kind}:{code.hexdigest()[:8]}]"

    def _walk(self, value: Any, found: set[str]) -> Any:
        if isinstance(value, dict):
            cleaned = {}
            for name, inner in value.items():
                clean = self._named if _SECRET_NAME.fullmatch(name) else self._walk
                cleaned[self._text(name, found)] = clean(inner, found)
            return cleaned
        if isinstance(value, list):
            return [self._walk(inner, found) for inner in value]
        if isinstance(value, str):
            return self._text(value, found)
        if isinstance(value, int | float) and not isinstance(value, bool):
            if 1e12 <= value < 1e19 and _is_card(str(int(value))):
                return self._label("card", str(int(value)))
        return value

    def _named(self, value: Any, found: set[str]) -> Any:
        """A value whose name says that it is a secret."""
        if isinstance(value, dict):
            return self._walk(value, found)
        if isinstance(value, list):
            return [self._named(inner, found) for inner in value]
        if value is None or isinstance(value, bool) or value == "":
            return value
        secret = str(value)
        if len(secret) >= 6 and not LABEL.fullmatch(secret):
            found.add(secret)
        return self._label("secret", secret)

    def _text(self, text: str, found: set[str]) -> str:
        if text.lstrip()[:1] in ("{", "["):  # JSON inside text, such as a tool's arguments.
            try:
                inner = json.loads(text)
            except (ValueError, RecursionError):
                pass
            else:
                cleaned = self._walk(inner, found)
                if cleaned != inner:
                    return json.dumps(cleaned, ensure_ascii=False)
        for kind, pattern in self._patterns:
            text = pattern.sub(lambda match, kind=kind: self._label(kind, match[0]), text)
        text = _CARD.sub(self._card, text)
        return _ASSIGNED.sub(lambda match: match[1] + self._assigned(match[2], found), text)

    def _card(self, match: re.Match) -> str:
        return self._label("card", _digits(match[0])) if _is_card(match[0]) else match[0]

    def _assigned(self, value: str, found: set[str]) -> str:
        secret = value.strip("\\\"'").rstrip(".")
        if not secret or LABEL.match(secret):
            return value
        # A plain word, as in "token: required", is too common to remove everywhere.
        if len(secret) >= 6 and not (secret.isalpha() and secret.islower()):
            found.add(secret)
        return value.replace(secret, self._label("secret", secret))

    def _replace(self, value: Any, found: list[str]) -> Any:
        if isinstance(value, dict):
            return {self._replace(k, found): self._replace(v, found) for k, v in value.items()}
        if isinstance(value, list):
            return [self._replace(inner, found) for inner in value]
        if isinstance(value, str):
            for secret in found:
                value = value.replace(secret, self._label("secret", secret))
        return value


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _is_card(text: str) -> bool:
    """The right length and a correct check digit, which most order numbers don't have."""
    digits = [int(digit) for digit in _digits(text)]
    if not 13 <= len(digits) <= 19 or not any(digits):
        return False
    doubled = [sum(divmod(2 * digit, 10)) for digit in digits[-2::-2]]
    return (sum(digits[-1::-2]) + sum(doubled)) % 10 == 0
