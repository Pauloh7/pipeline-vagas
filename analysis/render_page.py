"""Embeds data/analysis/match.json in analysis/page.html.

Usage: python -m analysis.render_page data/analysis/match.json data/analysis/job_radar.html

The generated page contains the profile (resume skills) and stays in data/,
outside git. No cost: it calls no API.
"""
import json
import sys
from pathlib import Path

TEMPLATE = Path(__file__).with_name("page.html")


def render(origin: str, target: str) -> Path:
    data = json.loads(Path(origin).read_text(encoding="utf-8"))
    focused = Path(origin).with_name("focused_himalayas.json")  # analysis.focused_search, if present
    if focused.exists():
        data["focused"] = json.loads(focused.read_text(encoding="utf-8"))
    broad = Path(origin).with_name("broad_search.json")  # analysis.broad_search, if present
    if broad.exists():
        data["broad"] = json.loads(broad.read_text(encoding="utf-8"))
    # "</" inside <script> would close the tag; escaping it keeps the JSON the same when read
    raw = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", raw)
    out = Path(target)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    p = render(sys.argv[1], sys.argv[2])
    print(p, p.stat().st_size // 1024, "KB")
