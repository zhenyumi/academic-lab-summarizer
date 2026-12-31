"""Record selected discipline guides and print only the paths the agent needs."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


GUIDES = Path(__file__).resolve().parents[1] / "references" / "disciplines"


def select(data: dict, directory: Path = GUIDES) -> tuple[dict, list[Path]]:
    if not isinstance(data, dict) or not isinstance(data.get("lab_id"), str) or not data["lab_id"].strip():
        raise ValueError("lab_summary_input.json requires a non-empty lab_id")
    fields = data.get("disciplines", [])
    if not isinstance(fields, list) or any(not isinstance(field, str) for field in fields):
        raise ValueError("disciplines must be a list of guide IDs")
    reason = data.get("discipline_reason", "")
    if not isinstance(reason, (str, dict)) or (
        isinstance(reason, dict) and any(not isinstance(v, str) for v in reason.values())
    ):
        raise ValueError("discipline_reason must be a string or an object of string reasons")

    choices = {"general": "Shared evidence and attribution checks"}
    for field in fields:
        key = field.strip().lower()
        why = reason.get(key, "") if isinstance(reason, dict) else reason
        choices.setdefault(key, why.strip() or "Selected in lab_summary_input.json")
    if not fields and data.get("biomedical_relevant") is True:
        choices["biomedical-sciences"] = "biomedical_relevant enabled, no explicit guide list"

    paths = []
    guides = []
    warnings = []
    for key, why in choices.items():
        # Exclude the catalog and anything outside the installed guide directory.
        if key == "index" or not re.fullmatch(r"[a-z][a-z0-9-]*", key):
            warnings.append(f"Invalid discipline ID {key!r}. Using general guidance.")
            continue
        path = directory / f"{key}.md"
        try:
            if path.is_symlink():
                raise ValueError("linked reference")
            heading = path.read_text(encoding="utf-8-sig")
            match = re.search(r"^Version ([0-9]+(?:\.[0-9]+)*)$", heading, re.MULTILINE)
            if not match:
                raise ValueError("missing version")
        except (OSError, ValueError) as exc:
            if key == "general":
                raise ValueError("Restore references/disciplines/general.md and its version") from exc
            warnings.append(f"Unavailable or unversioned guide {key!r}. Using general guidance.")
            continue
        paths.append(path)
        guides.append({"id": key, "version": match.group(1), "reason": why})
    return {"lab_id": data["lab_id"], "guides": guides, "warnings": warnings}, paths


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_dir", type=Path, help="Directory containing lab_summary_input.json")
    directory = parser.parse_args().artifact_dir
    try:
        data = json.loads((directory / "lab_summary_input.json").read_text(encoding="utf-8-sig"))
        context, paths = select(data)
        target = directory / "discipline_context.json"
        contents = json.dumps(context, ensure_ascii=False, indent=2) + "\n"
        if not target.exists() or target.read_bytes() != contents.encode("utf-8"):
            with NamedTemporaryFile("w", dir=directory, encoding="utf-8", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(contents)
            try:
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    for path in paths:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
