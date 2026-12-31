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
from urllib.parse import unquote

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
    "refreshtoken", "token", "password", "clientsecret", "credentials",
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
    # Also check escaped query parameters and nested redirect URLs.
    for _ in range(2):
        if "%" not in text:
            break
        text = unquote(text)
    return normalize("NFKC", text)


def _check_record(text: str, filename: str, location: str) -> None:
    def stop():
        raise ValueError(f"Privacy check: {location}. Remove private fields, contact parameters or "
                         "credentials from the working copy. See references/input.md.")

    def inspect(value, query=False):
        if isinstance(value, dict):
            for key, item in value.items():
                field = re.sub(r"[\W_]", "", _decode(key).casefold())
                if (field in _PRIVATE_FIELDS or field.startswith(_PRIVATE_PREFIXES)
                        or field.endswith("apikey")):
                    stop()
                inspect(key, query)
                inspect(item, query or field.endswith(("url", "urls", "query", "queries", "headers")))
        elif isinstance(value, list):
            for item in value:
                inspect(item, query)
        elif isinstance(value, str):
            decoded = _decode(value)
            if _SENSITIVE_REQUEST.search(decoded) or (query and "@" in decoded and _EMAIL.search(decoded)):
                stop()

    if filename.endswith(".md"):
        inspect(text)
        return

    def unique(rows):
        obj = dict(rows)
        if len(obj) != len(rows):
            raise ValueError(f"{location}: duplicate JSON key. Check both values before continuing.")
        return obj

    try:
        obj = json.loads(text, object_pairs_hook=unique)
        inspect(obj, filename in {"lab_summary_input.json", "publication_search_log.jsonl"})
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
