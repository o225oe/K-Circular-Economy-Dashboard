"""Build the published dashboard with the values saved in Pages CMS."""

from argparse import ArgumentParser
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "index.html"
CMS_REVIEWS = ROOT / "_cms_reviews"
SHARED_MARKER = "const shared="
FIELD_LENGTHS = {"status": 30, "priority": 30, "owner": 80, "memo": 30000}
STATUS = {"", "검토 전", "보완 필요", "자료 대기", "진행 중", "완료"}
PRIORITY = {"", "긴급", "중요", "일반"}


def review_fields(path, entries):
    review = json.loads(path.read_text(encoding="utf-8-sig"))
    section_id = review["id"]
    if type(section_id) is not int or path.stem != f"{section_id:02d}" or str(section_id) not in entries:
        raise ValueError(f"{path.name}: 등록된 목차의 항목 번호가 필요합니다.")

    fields = {}
    for name, max_length in FIELD_LENGTHS.items():
        value = review.get(name)
        if value is None:
            value = ""
        if not isinstance(value, str) or len(value) > max_length:
            raise ValueError(f"{path.name}: {name} 값을 확인해 주세요.")
        fields[name] = value
    if fields["status"] not in STATUS or fields["priority"] not in PRIORITY:
        raise ValueError(f"{path.name}: 진행 상태와 우선순위를 확인해 주세요.")
    return str(section_id), fields


def build(output, revision):
    html = SOURCE.read_bytes().decode("utf-8")
    start = html.index(SHARED_MARKER) + len(SHARED_MARKER)
    shared, length = json.JSONDecoder().raw_decode(html[start:])
    for path in sorted(CMS_REVIEWS.glob("*.json")):
        entry_id, fields = review_fields(path, shared["entries"])
        shared["entries"][entry_id].update(fields)

    data = json.dumps(shared, ensure_ascii=False, indent=2).replace("<", "\\u003c")
    viewer = html[:start] + data + html[start + length:]
    if revision:
        viewer += f"\n<!-- Source commit: {revision} -->\n"
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_bytes(viewer.encode("utf-8"))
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
