"""Write every reference screen as a standalone page (demo controls off), for Checkpoint B comparisons.
    python -I staging/reference_all.py
Output: review/checkpoint-b/reference/NN-<width>.html
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "review" / "checkpoint-b" / "reference"
data = json.loads((HERE / "reference.json").read_text(encoding="utf-8"))
EXTRA = (" .sheetCover{position:fixed;inset:0;z-index:30;background:#0a173966;display:flex;align-items:center;justify-content:center}"
         ".sheetCover dialog[open]{position:relative;inset:auto;overflow:auto;max-height:92vh}.sheetCover dialog .dhead{top:0}"
         "body:has(.sheetCover){overflow:hidden}button,input,textarea,select,a{pointer-events:none}#device{overflow-x:clip}"
         ".sheetCover,.sheetCover dialog{pointer-events:auto}*{scrollbar-width:thin}"
         '.modes,.sidefoot,[data-a="guide"],[data-a="sample"],[data-a="introExample"],[data-a^="lead:"],.preview-note{display:none!important}')
for number, row in enumerate(data["rows"], 1):
    for width in (1440, 390):
        cls = ("compact " if width <= 960 else "") + ("intro-screen" if row["auth"] else "")
        page = (f'<!doctype html><html lang="en"><meta charset="utf-8"><style>{data["css"]}{EXTRA}</style>'
                f'<body class="{cls}"><div id="device"><div id="app">{row["content"]}</div></div></body></html>')
        (HERE / f"{number:02}-{width}.html").write_text(page, encoding="utf-8")
print("written", len(data["rows"]) * 2)
