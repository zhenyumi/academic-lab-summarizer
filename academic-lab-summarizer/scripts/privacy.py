"""Limit local dossier files and catch common privacy mistakes without echoing values.

The agent must check outgoing queries before making them. Offline checks cannot
identify the owner of a name in arbitrary prose or undo an external request.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from unicodedata import normalize
from html import unescape
from ipaddress import ip_address
from urllib.parse import unquote, urlsplit

from inputs import OBSERVATIONS
from validate_lab_summary_manifest import EXPECTED_ARTIFACTS

MANIFEST = "lab_summary_manifest.json"
ARTIFACTS = OBSERVATIONS.union(*EXPECTED_ARTIFACTS.values(), {MANIFEST, "discipline_context.json"})
_PRIVATE_FIELDS = {
    "user", "applicant", "requester", "myname", "myemail", "mycv", "myprofile",
    "cv", "resume", "coverletter", "preferences", "privatecontext", "privatenotes",
    "myphone", "myaffiliation", "mypreferences", "myresume", "myaddress", "phone",
    "chathistory", "email", "mailto", "contactemail", "phonenumber", "homeaddress",
    "apikey", "xapikey", "authorization", "cookie", "setcookie", "accesstoken",
    "refreshtoken", "token", "password", "clientsecret", "credentials", "sender", "identitycontext", "sessionid", "prompt", "rawrequest",
    "personaldata", "requestheaders", "chatcontext", "privatekey", "accountid", "contactaddress",
    "用户", "申请人", "个人信息", "偏好", "邮箱", "密码", "密钥",
}
_PRIVATE_PREFIXES = ("user", "applicant", "requester", "personal", "申请人", "用户", "个人")
_EMAIL = re.compile(r"[\w.+-]{1,128}@[\w.-]{1,255}\.[\w-]+")
_SENSITIVE_REQUEST = re.compile(
    r"https?://[^/?#\s]*@|mailto:|\bbearer\s+[a-z0-9._~-]+"
    r"|(?:^|[?&#;\s])(?:e-?mail|mailto|(?:x[-_])?api[-_]?key|(?:access[-_]?|refresh[-_]?)?token|"
    r"(?:user|applicant)[_-]?(?:name|id|email|phone)|session(?:_?id)?|"
    r"signature|x-amz-(?:signature|credential)|password|client_secret|authorization|cookie)\s*="
    r"|(?:^|[\s])(?:authorization|x-api-key|cookie|set-cookie)\s*:\s*\S",
    re.I,
)


def _decode(text: str) -> str:
    text = unescape(text)
    for _ in range(5):
        if "%" not in text:
            break
        text = unquote(text)
    return normalize("NFKC", text)


def _check_record(text: str, filename: str, location: str) -> None:
    def stop():
        raise ValueError(f"Privacy check: {location}. Remove private fields, contact parameters or "
                         "credentials from the working copy. See references/input.md.")

    def inspect(value, legacy_contact=False, root=False):
        if isinstance(value, dict):
            for key, item in value.items():
                field = re.sub(r"[\W_]", "", _decode(key).casefold())
                if (field in _PRIVATE_FIELDS or field.startswith(_PRIVATE_PREFIXES)
                        or field.endswith("apikey")):
                    stop()
                inspect(key)
                # Only the historical top-level public PI field can contain an address.
                # It is never accepted in new evidence, notes, queries or reader files.
                legacy = root and filename == "lab_profile.json" and key == "pi_email"
                inspect(item, legacy_contact=legacy)
        elif isinstance(value, list):
            for item in value:
                inspect(item)
        elif isinstance(value, str):
            decoded = _decode(value)
            if _unsafe(decoded) or (not legacy_contact and _EMAIL.search(decoded)):
                stop()

    if filename.endswith(".md"):
        check_text(text, location)
        inspect(text)
        return

    def unique(rows):
        obj = dict(rows)
        if len(obj) != len(rows):
            raise ValueError(f"{location}: duplicate JSON key. Check both values before continuing.")
        return obj

    try:
        obj = json.loads(text, object_pairs_hook=unique)
        inspect(obj, root=True)
    except json.JSONDecodeError as exc:
        where = location if filename.endswith(".jsonl") else f"{filename} line {exc.lineno}"
        raise ValueError(f"{where}, column {exc.colno}: {exc.msg}") from None


def check_workspace(directory: Path) -> dict[str, str]:
    """Inspect the same bytes that will be used for change detection."""
    return snapshot(directory, inspect_contents=True)


def snapshot(directory: Path, *, inspect_contents: bool = False) -> dict[str, str]:
    """Fingerprint known files. Never read unrelated notes or linked files."""
    result = {}
    for name in sorted(ARTIFACTS):
        path = directory / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Expected a regular artifact file at {name}")
        if not path.is_file():
            continue
        raw = path.read_bytes()
        if inspect_contents:
            text = raw.decode("utf-8-sig")
            if name.endswith(".jsonl"):
                for n, line in enumerate(text.splitlines(), 1):
                    if line.strip():
                        _check_record(line, name, f"{name} line {n}")
            else:
                _check_record(text, name, name)
        result[name] = hashlib.sha256(raw).hexdigest()
    return result


_TRACKING = re.compile(
    r"(?:[?&#;]|\s)(?:utm_\w+|fbclid|gclid|session|auth|jwt|credential|e-?mail|user|"
    r"contact|account|access[-_]key|invite|key|sig|passwd|session[-_]token)\s*="
    r"|(?:file://|(?:^|[\s(])(?:[a-z]:[\\/]+users[\\/]|/(?:home|users|root)/))"
    r"|(?:^|\s)(?:my[_-]?(?:email|name|affiliation)|applicant[_-]?(?:name|id))\s*[:=]",
    re.I,
)


def _unsafe(text: str) -> bool:
    return bool(_SENSITIVE_REQUEST.search(text) or _TRACKING.search(text))


def check_text(text: str, location: str) -> None:
    """Reject unsafe free-text patterns without including the matching value."""
    decoded = _decode(text)
    if _unsafe(decoded) or _EMAIL.search(decoded):
        raise ValueError(f"Privacy check: {location}. Remove contacts, private paths and request data.")


def safe_public_url(url: str) -> bool:
    """Syntactic filter only. The agent must also verify the target and isolation."""
    try:
        if not isinstance(url, str) or any(ch.isspace() or ch in '<>"\\' for ch in url):
            return False
        check_text(url, "public URL")
        decoded = _decode(url)
        if any(ord(c) < 32 or c == '\\' for c in decoded):
            return False
        for raw in (url, decoded):
            parts = urlsplit(raw)
            host = (parts.hostname or "").rstrip(".").lower()
            if (parts.scheme not in {"http", "https"} or parts.username is not None
                    or "." not in host or host.endswith((".local", ".internal", ".localhost"))
                    or parts.port not in (None, 80, 443)):
                return False
            try:
                if not ip_address(host).is_global:
                    return False
            except ValueError:
                if re.fullmatch(r"[\d.]+", host):
                    return False
        return True
    except (ValueError, TypeError):
        return False


def lookup_access(operation, *, available=False, isolated=False, public_only=False,
                  read_only=False, signed_out=None, authorized=()) -> str | None:
    """Classify one host tool operation from independently verified facts.

    Only the host can enforce isolation and manage credentials. No probing,
    stored grants or implicit login. See references/access.md for the checks.
    """
    if not isinstance(operation, str) or not operation.strip():
        return None
    if any(flag is not True for flag in (available, isolated, public_only, read_only)):
        return None
    if signed_out is True:
        return "anonymous"
    if (signed_out is False and isinstance(authorized, (tuple, list, set, frozenset))
            and operation in authorized):
        return "authorized"
    return None


def check_access_fields(row, label):
    """Keep optional lookup provenance paired, including on imported rows."""
    if "channel" not in row and "access_mode" not in row:
        return
    channel = row.get("channel")
    if (not isinstance(channel, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", channel)
            or row.get("access_mode") not in ("anonymous", "authorized")):
        raise ValueError(f"{label} requires a short channel slug and access_mode anonymous or authorized")


def public_request(url, approved_urls, *, isolated=False, signed_out=False):
    """Build an exact, anonymous, read-only request plan. No I/O or credential lookup.

    Caller supplies independently checked public destinations for this step.
    Do not follow a redirect without another scope and privacy check.
    """
    if (isolated is not True or signed_out is not True or not safe_public_url(url)
            or not isinstance(approved_urls, (list, tuple, set)) or url not in approved_urls):
        raise ValueError("Privacy check: skip this route. Use safe public evidence only.")
    return {"method": "GET", "url": url, "headers": {}, "allow_redirects": False}
