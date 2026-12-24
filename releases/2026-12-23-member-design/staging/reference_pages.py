"""Write the approved reference screens as standalone pages, exactly as Design_Reference.html frames them (demo controls off).

    python -I staging/reference_pages.py
Output: review/checkpoint-a/reference/<screen>-<width>.html, next to the kit's assets/ folder.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "review" / "checkpoint-a" / "reference"
data = json.loads((HERE / "reference.json").read_text(encoding="utf-8"))
EXTRA = (" .sheetCover{position:fixed;inset:0;z-index:30;background:#0a173966;display:flex;align-items:center;justify-content:center}"
         ".sheetCover dialog[open]{position:relative;inset:auto;overflow:auto;max-height:92vh}.sheetCover dialog .dhead{top:0}"
         "body:has(.sheetCover){overflow:hidden}button,input,textarea,select,a{pointer-events:none}#device{overflow-x:clip}"
         ".sheetCover,.sheetCover dialog{pointer-events:auto}*{scrollbar-width:thin}"
         '.modes,.sidefoot,[data-a="guide"],[data-a="sample"],[data-a="introExample"],[data-a^="lead:"],.preview-note{display:none!important}')
SCREENS = {1: "returning", 2: "first", 3: "changes", 4: "used", 6: "more"}
for number, slug in SCREENS.items():
    row = data["rows"][number - 1]
    for width in (1440, 1280, 390, 360):
        cls = ("compact " if width <= 960 else "") + ("intro-screen" if row["auth"] else "")
        page = (f'<!doctype html><html lang="en"><meta charset="utf-8"><style>{data["css"]}{EXTRA}</style>'
                f'<body class="{cls}"><div id="device"><div id="app">{row["content"]}</div></div></body></html>')
        (HERE / f"{number:02}-{slug}-{width}.html").write_text(page, encoding="utf-8")
print("written:", len(list(HERE.glob("*.html"))))
