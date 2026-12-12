"""Select reviewed reading copies only while their source and output match."""
from hashlib import sha256
from pathlib import Path

from .paths import PROJECT, read_json

READING_ROOT = PROJECT / "runtime/reports/swine_editorial_20261031"
LEGACY_READING_ROOT = PROJECT / "runtime/editorial_20261031"
SWINE_REPORTS = (
    PROJECT / "runtime/research/swine_deep_20261025/report/research.md",
    PROJECT / "runtime/research/swine_v1_20261025/results/research_report.md",
)


def reading_root(source):
    if source in SWINE_REPORTS and not (READING_ROOT / "manifest.json").exists():
        return LEGACY_READING_ROOT
    return READING_ROOT


def reading_path(source):
    source = Path(source).resolve()
    root = reading_root(source)
    manifest = read_json(root / "manifest.json", {})
    for row in manifest.get("documents", []):
        original = (PROJECT / row["source"]).resolve()
        if original != source:
            continue
        target = (root / row["reading"]).resolve()
        if not target.is_relative_to(root.resolve()):
            return source
        if source.is_file() and target.is_file():
            if (sha256(source.read_bytes()).hexdigest() == row["source_sha256"]
                    and sha256(target.read_bytes()).hexdigest() == row["reading_sha256"]):
                return target
        return source
    return source


def read_report(source):
    path = reading_path(source)
    return path.read_text(encoding="utf-8") if path.exists() else "资料尚未生成。"


def report_html(source):
    source = Path(source).resolve()
    selected = reading_path(source)
    if selected != source:
        root = reading_root(source)
        for row in read_json(root / "manifest.json", {}).get("documents", []):
            if (root / row["reading"]).resolve() == selected:
                path = (root / row["html"]).resolve()
                if (path.is_relative_to(root.resolve()) and path.is_file()
                        and sha256(path.read_bytes()).hexdigest() == row["html_sha256"]):
                    return path
    original_html = source.with_suffix(".html")
    return original_html if original_html.is_file() else source
