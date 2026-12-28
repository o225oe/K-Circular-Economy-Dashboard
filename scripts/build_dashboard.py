"""Build the dashboard and replay review edits confirmed on GitHub."""

from argparse import ArgumentParser
import json
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "index.html"
CMS_REVIEWS = ROOT / "_cms_reviews"
EDITS = "_dashboard_edits"
SHARED_MARKER = "const shared="
FIELD_LENGTHS = {"status": 30, "priority": 30, "owner": 80, "memo": 30000}
STATUS = {"", "검토 전", "보완 필요", "자료 대기", "진행 중", "완료"}
PRIORITY = {"", "긴급", "중요", "일반"}
EDIT_FILE = re.compile(rf"{EDITS}/([0-9a-f-]{{36}})\.json")


def valid_field(name, value, entry):
    if name == "checks":
        return (
            isinstance(value, list)
            and len(value) == len(entry["checks"])
            and all(type(check) is bool for check in value)
        )
    if name not in FIELD_LENGTHS or not isinstance(value, str):
        return False
    if len(value) > FIELD_LENGTHS[name]:
        return False
    if name == "status":
        return value in STATUS
    if name == "priority":
        return value in PRIORITY
    return True


def load_review(path, entries):
    review = json.loads(path.read_text(encoding="utf-8-sig"))
    section_id = review["id"]
    entry = entries.get(str(section_id))
    if type(section_id) is not int or path.stem != f"{section_id:02d}" or entry is None:
        raise ValueError(f"{path.name}: 등록된 대시보드 항목 번호를 입력해 주세요.")

    fields = {}
    for name in FIELD_LENGTHS:
        value = review.get(name)
        value = "" if value is None else value
        if not valid_field(name, value, entry):
            raise ValueError(f"{path.name}: {name} 값을 확인해 주세요.")
        fields[name] = value
    entry.update(fields)


def edit_history():
    """Use the order of commits on the published branch."""
    if not (ROOT / EDITS).is_dir():
        return
    result = subprocess.run(
        [
            "git", "log", "--first-parent", "--reverse", "--diff-merges=first-parent",
            "--diff-filter=A", "--format=%cI", "--name-only", "HEAD", "--", EDITS,
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    timestamp = ""
    for line in result.stdout.splitlines():
        if re.match(r"\d{4}-\d{2}-\d{2}T", line):
            timestamp = line
        match = EDIT_FILE.fullmatch(line)
        if match:
            yield match[1], ROOT / line, timestamp


def apply_edit(edit, entries, timestamp):
    if not isinstance(edit, dict) or type(edit.get("id")) is not int:
        return {"state": "invalid"}
    entry = entries.get(str(edit["id"]))
    base, patch = edit.get("base"), edit.get("patch")
    if entry is None or not isinstance(base, dict) or not isinstance(patch, dict):
        return {"state": "invalid"}
    if not patch or base.keys() != patch.keys():
        return {"state": "invalid"}
    if not all(valid_field(name, value, entry) for fields in (base, patch) for name, value in fields.items()):
        return {"state": "invalid"}

    conflicts = [name for name in patch if entry[name] not in (base[name], patch[name])]
    if conflicts:
        return {"state": "conflict", "fields": conflicts}
    if any(entry[name] != value for name, value in patch.items()):
        entry.update(patch)
        entry["updated"] = timestamp[:19]
    return {"state": "saved"}


def apply_edits(entries):
    results = {}
    for edit_id, path, timestamp in edit_history():
        if not path.is_file() or edit_id in results:
            continue
        try:
            entry = json.loads(path.read_text(encoding="utf-8-sig"))
            results[edit_id] = apply_edit(entry, entries, timestamp)
        except (OSError, ValueError):
            results[edit_id] = {"state": "invalid"}
    return results


def build(output, revision):
    html = SOURCE.read_bytes().decode("utf-8")
    start = html.index(SHARED_MARKER) + len(SHARED_MARKER)
    shared, length = json.JSONDecoder().raw_decode(html[start:])
    entries = shared["entries"]

    for path in sorted(CMS_REVIEWS.glob("*.json")):
        load_review(path, entries)
    results = apply_edits(entries)

    data = json.dumps(shared, ensure_ascii=False, indent=2).replace("<", r"\u003c")
    viewer = html[:start] + data + html[start + length:]
    viewer = viewer.replace('<html lang="ko">', '<html lang="ko" data-dashboard-editor="github">', 1)
    if revision:
        viewer += f"\n<!-- Source commit: {revision} -->\n"
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_bytes(viewer.encode("utf-8"))
    (output / "dashboard-state.json").write_text(
        json.dumps({"entries": entries, "results": results, "revision": revision}, ensure_ascii=False),
        encoding="utf-8",
    )
    (output / ".nojekyll").write_bytes(b"")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--revision", default="")
    args = parser.parse_args()
    if args.revision and not re.fullmatch(r"[0-9a-f]{40}", args.revision):
        parser.error("A Git commit hash is required for --revision.")
    build(args.output, args.revision)


if __name__ == "__main__":
    main()
