"""Convert docs/USER_GUIDE.md to USER_GUIDE.pdf using markdown + xhtml2pdf."""

import sys
from pathlib import Path

import markdown
from xhtml2pdf import pisa

HERE = Path(__file__).parent
SRC = HERE / "docs" / "USER_GUIDE.md"
DST = HERE / "USER_GUIDE.pdf"

CSS = """
@page { margin: 2cm; }
body { font-family: Helvetica, Arial, sans-serif; font-size: 11pt; line-height: 1.5; }
h1 { font-size: 20pt; border-bottom: 2px solid #333; padding-bottom: 4pt; }
h2 { font-size: 15pt; border-bottom: 1px solid #aaa; padding-bottom: 2pt; margin-top: 18pt; }
h3 { font-size: 12pt; margin-top: 14pt; }
code, pre { font-family: Courier New, monospace; background: #f4f4f4; }
pre { padding: 8pt; border-left: 3px solid #ccc; font-size: 9pt; }
code { font-size: 9.5pt; padding: 1pt 3pt; }
blockquote { border-left: 3px solid #aaa; margin-left: 0; padding-left: 12pt; color: #555; }
hr { border: none; border-top: 1px solid #ccc; }
"""


def convert(src: Path = SRC, dst: Path = DST) -> None:
    md_text = src.read_text(encoding="utf-8")
    html_body = markdown.markdown(md_text, extensions=["fenced_code", "tables"])
    html = f"<html><head><style>{CSS}</style></head><body>{html_body}</body></html>"
    with dst.open("wb") as f:
        result = pisa.CreatePDF(html, dest=f)
    if result.err:
        print(f"PDF errors: {result.err}", file=sys.stderr)
        sys.exit(1)
    print(f"Written: {dst}")


if __name__ == "__main__":
    convert()
