"""Build the Phase deliverables: a full-source Markdown bundle and a PDF report.

Run from the repository root:  python scripts/build_deliverables.py --phase 0
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DELIV = ROOT / "deliverables"

EXCLUDE_DIRS = {
    "target",
    ".venv",
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".hypothesis",
    "deliverables",
    "build",
    "dist",
    "htmlcov",
    ".idea",
    ".vscode",
}
EXCLUDE_SUFFIX = {".pyc", ".pyo", ".so", ".arrow", ".parquet", ".duckdb", ".log"}
TEXT_SUFFIX = {
    ".py",
    ".md",
    ".toml",
    ".yml",
    ".yaml",
    ".json",
    ".mmd",
    ".txt",
    ".cfg",
    ".ini",
    ".cff",
    ".gitignore",
    ".editorconfig",
    ".csv",
    ".typed",
}
LANG = {
    ".py": "python",
    ".md": "markdown",
    ".toml": "toml",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".json": "json",
    ".mmd": "mermaid",
    ".txt": "text",
}


def walk() -> list[Path]:
    files: list[Path] = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        if any(part in EXCLUDE_DIRS for part in path.parts):
            continue
        if path.suffix in EXCLUDE_SUFFIX:
            continue
        if path.suffix not in TEXT_SUFFIX and path.name not in {
            ".gitignore",
            ".editorconfig",
            "Makefile",
        }:
            continue
        files.append(path)
    return files


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree(files: list[Path]) -> str:
    lines: list[str] = ["omnianalyzer/"]
    seen: set[Path] = set()
    for path in files:
        rel = path.relative_to(ROOT)
        parts = rel.parts
        for depth in range(len(parts) - 1):
            directory = Path(*parts[: depth + 1])
            if directory in seen:
                continue
            seen.add(directory)
            lines.append("    " * depth + f"|-- {parts[depth]}/")
        lines.append("    " * (len(parts) - 1) + f"|-- {parts[-1]}")
    return "\n".join(lines)


def inventory(files: list[Path]) -> str:
    rows = ["| الملف | الحجم (بايت) | الأسطر | SHA-256 (أول 16) |", "|---|---|---|---|"]
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        rows.append(
            f"| `{rel}` | {path.stat().st_size} | {text.count(chr(10)) + 1} | `{sha256(path)[:16]}` |"
        )
    return "\n".join(rows)


def build_bundle(files: list[Path], phase: str, out: Path) -> None:
    parts: list[str] = []
    parts.append(f"# OmniAnalyzer — المرحلة {phase}: كل ملفات المشروع (نص كامل)\n")
    parts.append(
        "هذا الملف يحتوي كل ملفات المشروع بمحتواها الكامل، بلا اختصار وبلا `...`.\n"
        "كل ملف مسبوق بمساره وحجمه وهاشه، ويمكن إعادة بناء المشروع منه حرفيًا.\n"
    )
    parts.append(f"- عدد الملفات: **{len(files)}**")
    total = sum(path.stat().st_size for path in files)
    parts.append(f"- الحجم الكلي: **{total} بايت** ({total / 1024:.1f} كيلوبايت)")
    parts.append("- تاريخ البناء: 2026-12-08\n")
    parts.append("## شجرة الملفات\n\n```\n" + tree(files) + "\n```\n")
    parts.append("## المخزون\n\n" + inventory(files) + "\n")
    parts.append("## المحتوى الكامل\n")
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        lang = LANG.get(path.suffix, "text")
        parts.append(f"\n---\n\n### `{rel}`\n")
        parts.append(f"الحجم: {path.stat().st_size} بايت — SHA-256: `{sha256(path)}`\n")
        fence = "````" if "```" in text else "```"
        parts.append(f"{fence}{lang}\n{text}\n{fence}\n")
    body = "\n".join(parts)
    out.write_text(body, encoding="utf-8")
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"bundle: {out} ({out.stat().st_size} bytes, sha256 {digest})")


PAGE_CSS = """
@page { size: A4; margin: 16mm 14mm 16mm 14mm; }
html { -webkit-print-color-adjust: exact; }
body {
  direction: rtl; text-align: right;
  font-family: "Noto Naskh Arabic", "Noto Sans Arabic", "DejaVu Sans", sans-serif;
  font-size: 10.5pt; line-height: 1.75; color: #14181f;
}
h1 { font-size: 22pt; color: #0f2d52; border-bottom: 2px solid #0f2d52; padding-bottom: 6px; margin-top: 0; }
h2 { font-size: 15pt; color: #0f2d52; margin-top: 22px; border-right: 5px solid #2f6fb3; padding-right: 8px; }
h3 { font-size: 12.5pt; color: #23456f; margin-top: 16px; }
h4 { font-size: 11pt; color: #23456f; }
p, li { text-align: justify; }
table { border-collapse: collapse; width: 100%; margin: 10px 0; font-size: 9pt; }
th, td { border: 1px solid #c8d2df; padding: 4px 6px; vertical-align: top; }
th { background: #eaf1f8; color: #0f2d52; }
tr:nth-child(even) td { background: #f7fafd; }
code, pre, kbd { font-family: "DejaVu Sans Mono", monospace; }
code { background: #f1f4f8; padding: 1px 3px; border-radius: 3px; font-size: 8.8pt; }
pre {
  direction: ltr; text-align: left; background: #f7f9fc; border: 1px solid #d6dee8;
  border-right: 4px solid #2f6fb3; padding: 8px 10px; overflow-x: auto;
  font-size: 8.2pt; line-height: 1.45; white-space: pre-wrap; word-break: break-word;
}
blockquote { border-right: 4px solid #b9c8d8; margin: 10px 0; padding: 2px 12px; color: #3b4a5c; background: #f7fafd; }
.mermaid { text-align: center; margin: 14px 0; page-break-inside: avoid; }
.mermaid svg { max-width: 100%; height: auto; }
.pagebreak { page-break-before: always; }
.cover { text-align: center; padding-top: 90px; }
.cover h1 { border: none; font-size: 30pt; }
.cover .sub { font-size: 13pt; color: #45607f; }
.cover .meta { margin-top: 40px; font-size: 10pt; color: #5a6b80; }
"""


def md_to_html(text: str) -> str:
    import markdown

    return markdown.markdown(
        text,
        extensions=["tables", "fenced_code", "sane_lists", "attr_list", "toc", "md_in_html"],
        output_format="html5",
    )


def render_mermaid(source: str, workdir: Path) -> str:
    mmd = workdir / "d.mmd"
    svg = workdir / "d.svg"
    cfg = workdir / "puppeteer.json"
    cfg.write_text(
        json.dumps(
            {
                "executablePath": "/usr/bin/google-chrome",
                "args": ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
            }
        ),
        encoding="utf-8",
    )
    mmd.write_text(source, encoding="utf-8")
    subprocess.run(
        [
            "npx",
            "-y",
            "@mermaid-js/mermaid-cli@11",
            "-i",
            str(mmd),
            "-o",
            str(svg),
            "-p",
            str(cfg),
            "-b",
            "white",
            "-w",
            "1400",
        ],
        check=True,
        capture_output=True,
        cwd=workdir,
        timeout=180,
    )
    return svg.read_text(encoding="utf-8")


MERMAID_RE = re.compile(r"```mermaid\n(.*?)```", re.DOTALL)


def replace_mermaid(text: str, workdir: Path, cache: dict[str, str]) -> str:
    def repl(match: re.Match[str]) -> str:
        source = match.group(1)
        if source not in cache:
            cache[source] = render_mermaid(source, workdir)
        svg = cache[source]
        svg = svg.replace("<svg ", '<svg style="max-width:100%;height:auto" ', 1)
        return f'<div class="mermaid">{svg}</div>'

    return MERMAID_RE.sub(repl, text)


def expand_placeholders(text: str, files: list[Path]) -> str:
    text = text.replace("<!-- INVENTORY -->", inventory(files))
    text = text.replace("<!-- TREE -->", "```\n" + tree(files) + "\n```")
    for match in re.findall(r"<!-- FILE:([^ ]+) -->", text):
        target = ROOT / match
        lang = LANG.get(target.suffix, "text")
        body = target.read_text(encoding="utf-8")
        text = text.replace(f"<!-- FILE:{match} -->", f"```{lang}\n{body}\n```")
    return text


APPENDICES = [
    "docs/architecture.md",
    "docs/storage-model.md",
    "docs/ingest-model.md",
    "docs/extract-model.md",
    "docs/readers-model.md",
    "docs/connectors-model.md",
    "docs/provenance-model.md",
    "docs/rules-engine.md",
    "docs/normalization-model.md",
    "docs/analysis-model.md",
    "docs/audit-model.md",
    "docs/accounting-model.md",
    "docs/engineering-model.md",
    "docs/reporting-model.md",
    "docs/visualization-model.md",
    "docs/chart-spec.md",
    "docs/threading-memory.md",
    "docs/security.md",
    "docs/coding-standards.md",
    "docs/dependencies.md",
    "docs/risk-register.md",
    "docs/adr/0001-python-core-rust-hot-paths.md",
    "docs/adr/0002-arrow-polars-duckdb.md",
    "docs/adr/0003-process-isolation.md",
    "docs/adr/0004-json-schema-contracts.md",
    "docs/adr/0005-decimal-money.md",
]


def build_pdf(files: list[Path], phase: str, out: Path) -> None:
    report = expand_placeholders(
        (ROOT / f"docs/00-phase{phase}-report.md").read_text(encoding="utf-8"), files
    )
    sections = [report]
    sections.append('<div class="pagebreak"></div>\n\n# الملاحق — Appendices\n')
    for rel in APPENDICES:
        path = ROOT / rel
        if not path.exists():
            continue
        sections.append('<div class="pagebreak"></div>\n\n' + path.read_text(encoding="utf-8"))
    combined = "\n\n".join(sections)

    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp)
        with_mermaid = replace_mermaid(combined, workdir, {})
        body = md_to_html(with_mermaid)
        titles = {
            "0": "المعمارية والأدوات",
            "1": "نموذج البيانات الأساسي",
            "2": "التخزين والكتالوج والكاش",
            "3": "استيعاب الجداول",
            "4": "استخراج PDF والصور",
            "5": "الكلمات والبريد والمنظم وقواعد البيانات",
            "6": "التطبيع والتحقق ومحرك القواعد",
            "7": "محرك التحليل الأساسي",
            "8": "حزمة التدقيق",
            "9": "حزم المحاسبة والضرائب",
            "10": "حزم الهندسة والأعمال وعلوم البيانات",
            "11": "التقارير وتصدير الأدلة",
            "12": "التصور ولوحات المتابعة",
        }
        phase_title = titles.get(phase, "تسليم مرحلة")
        cover = f"""
        <div class="cover">
          <h1>OmniAnalyzer</h1>
          <div class="sub">منصة تحليل بيانات صناعية — Windows-first</div>
          <div class="sub" style="margin-top:18px;font-size:16pt;color:#0f2d52">
            المرحلة {phase}: {phase_title}
          </div>
          <div class="meta">
            تسليم مرحلة — 8 ديسمبر 2026<br/>
            {len(files)} ملفًا في المستودع — كل ملفات المشروع بمحتواها الكامل في الملف النصي المرافق
          </div>
        </div>
        <div class="pagebreak"></div>
        """
        document = (
            '<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">'
            f"<title>OmniAnalyzer Phase {phase}</title><style>{PAGE_CSS}</style></head>"
            f"<body>{cover}{body}</body></html>"
        )
        html_path = workdir / "doc.html"
        html_path.write_text(document, encoding="utf-8")
        subprocess.run(
            [
                "google-chrome",
                "--headless",
                "--disable-gpu",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--no-pdf-header-footer",
                f"--print-to-pdf={out}",
                f"file://{html_path}",
            ],
            check=True,
            capture_output=True,
            timeout=240,
        )
        (DELIV / f"phase{phase}-doc.html").write_text(document, encoding="utf-8")
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"pdf: {out} ({out.stat().st_size} bytes, sha256 {digest})")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", default="0")
    parser.add_argument("--skip-pdf", action="store_true")
    args = parser.parse_args()
    DELIV.mkdir(exist_ok=True)
    files = walk()
    build_bundle(files, args.phase, DELIV / f"OmniAnalyzer_Phase{args.phase}_FullSource.md")
    if not args.skip_pdf:
        build_pdf(files, args.phase, DELIV / f"OmniAnalyzer_Phase{args.phase}.pdf")


if __name__ == "__main__":
    main()
