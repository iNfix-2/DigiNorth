"""Designed email, kept safe: what Compose may contain, and how it becomes the email people receive.

Everything written in Compose passes through clean() before it is stored, so a draft, a template or a
saved block can never carry scripts, forms, tracking frames or styles that reach outside the message.
"""
import re
from html import escape
from html.parser import HTMLParser

TAGS = {
    "p", "br", "div", "span", "b", "strong", "i", "em", "u", "s", "strike", "del", "sub", "sup", "small", "big",
    "h1", "h2", "h3", "h4", "ul", "ol", "li", "blockquote", "pre", "code", "a", "img", "hr", "font", "center",
    "table", "thead", "tbody", "tfoot", "tr", "td", "th", "caption", "colgroup", "col", "figure", "figcaption",
}
VOID = {"br", "hr", "img", "col"}
# These go with everything inside them.
DROP = {"script", "style", "iframe", "object", "embed", "noscript", "template", "svg", "math", "head", "title", "form",
        "select", "textarea", "button", "input", "video", "audio", "canvas", "link", "meta", "base", "frame", "frameset",
        "applet", "param", "source", "track", "picture", "dialog", "xml", "o:p"}
COMMON = {"style", "align", "title", "dir", "class"}
ATTRIBUTES = {
    "a": {"href", "target"}, "img": {"src", "alt", "width", "height"},
    "td": {"colspan", "rowspan", "width", "valign", "bgcolor", "height"}, "th": {"colspan", "rowspan", "width", "valign", "bgcolor", "scope"},
    "table": {"width", "cellpadding", "cellspacing", "border", "role", "bgcolor"}, "tr": {"valign", "bgcolor"}, "col": {"width", "span"},
    "span": {"data-field", "data-note"}, "div": {"data-pagebreak", "data-block"}, "ol": {"start", "type"}, "ul": {"data-type"},
    "li": {"data-checked"}, "font": {"color", "face", "size"},
}
CLASSES = {"dn-field", "dn-note", "dn-button", "dn-pagebreak", "dn-columns", "dn-callout", "dn-signature", "dn-esign", "dn-banner", "dn-footer", "dn-header"}
PROPERTIES = {
    "color", "background-color", "background", "font-family", "font-size", "font-weight", "font-style", "text-decoration",
    "text-decoration-line", "text-align", "line-height", "letter-spacing", "text-transform", "text-indent", "vertical-align",
    "width", "max-width", "min-width", "height", "max-height", "display", "border-radius", "list-style-type", "white-space",
    "border-collapse", "table-layout", "box-sizing", "word-break", "overflow-wrap",
    *(f"{side}{edge}" for side in ("margin", "padding") for edge in ("", "-top", "-right", "-bottom", "-left")),
    *(f"border{edge}{part}" for edge in ("", "-top", "-right", "-bottom", "-left") for part in ("", "-color", "-style", "-width")),
}
DISPLAYS = {"block", "inline", "inline-block", "table", "table-cell", "table-row", "none", "list-item"}
FORBIDDEN_VALUE = re.compile(r"url\s*\(|expression|javascript|vbscript|@import|behavior|-moz-binding|[<>\\]|/\*", re.I)
TOKEN = re.compile(r"^\{\{\s*[a-z_]{2,40}\s*\}\}$")


def safe_url(value, image=False):
    """Links may open web pages, write an email or call; pictures must come from the web. A {{field}} fills in later."""
    value = (value or "").strip()
    if TOKEN.match(value):
        return value.replace(" ", "")
    lowered = re.sub(r"[\x00-\x20]", "", value).lower()
    if lowered.startswith(("https://", "http://")):
        return value
    if not image and lowered.startswith(("mailto:", "tel:")):
        return value
    if lowered.startswith("/mail/image/"):
        return value
    if not image and lowered.startswith("#"):
        return value
    return ""


def safe_style(value):
    kept = []
    for declaration in (value or "").split(";"):
        name, found, text = declaration.partition(":")
        name, text = name.strip().lower(), text.strip()
        if not found or name not in PROPERTIES or not text or len(text) > 200 or FORBIDDEN_VALUE.search(text):
            continue
        if name == "display" and text.lower() not in DISPLAYS:
            continue
        if name.startswith("position"):
            continue
        kept.append(f"{name}:{text}")
    return ";".join(kept)


class Cleaner(HTMLParser):
    def __init__(self, labels):
        super().__init__(convert_charrefs=True)
        self.labels = labels
        self.out = []
        self.open = []  # tags written, to close what the author left open
        self.dropping = 0
        self.dropped = None
        self.field = 0  # inside a smart field: its words come from its label, not from what was typed

    def handle_starttag(self, tag, attrs):
        self.start(tag, attrs, closed=False)

    def handle_startendtag(self, tag, attrs):
        self.start(tag, attrs, closed=True)

    def start(self, tag, attrs, closed):
        tag = tag.lower()
        if self.dropping:
            if tag == self.dropped and not closed:
                self.dropping += 1
            return
        if tag in DROP:
            if not closed and tag not in VOID:
                self.dropping, self.dropped = 1, tag
            return
        if self.field:
            if tag == "span" and not closed:
                self.field += 1
            return
        if tag not in TAGS:
            return
        values = dict((name.lower(), value or "") for name, value in attrs)
        if tag == "span" and values.get("data-field"):
            name = values["data-field"].strip().lower()
            if name in self.labels:
                self.out.append(f'<span class="dn-field" data-field="{name}">{escape(self.labels[name])}</span>')
                if not closed:
                    self.field = 1
                return
        allowed = COMMON | ATTRIBUTES.get(tag, set())
        written = []
        for name, value in values.items():
            if name not in allowed or name.startswith("on"):
                continue
            if name == "style":
                value = safe_style(value)
            elif name == "href":
                value = safe_url(value)
            elif name == "src":
                value = safe_url(value, image=True)
            elif name == "class":
                value = " ".join(word for word in value.split() if word in CLASSES)
            elif name == "target":
                value = "_blank" if value else ""
            elif name in ("width", "height", "colspan", "rowspan", "cellpadding", "cellspacing", "border", "start", "span", "size"):
                value = value if re.fullmatch(r"\d{1,4}%?", value.strip()) else ""
            elif name in ("bgcolor", "color"):
                value = value if re.fullmatch(r"#?[0-9a-zA-Z]{1,20}", value.strip()) else ""
            elif name == "data-field":
                continue
            else:
                value = value[:500]
            if value or name == "alt":
                written.append(f' {name}="{escape(value, quote=True)}"')
        if tag == "a" and any(part.startswith(" target=") for part in written):
            written.append(' rel="noopener"')
        if tag == "img" and not any(part.startswith(" src=") for part in written):
            return
        self.out.append(f"<{tag}{''.join(written)}>")
        if tag not in VOID and not closed:
            self.open.append(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self.dropping:
            if tag == self.dropped:
                self.dropping -= 1
            return
        if self.field:
            if tag == "span":
                self.field -= 1
            return
        if tag in VOID or tag not in self.open:
            return
        while self.open:
            last = self.open.pop()
            self.out.append(f"</{last}>")
            if last == tag:
                break

    def handle_data(self, data):
        if not self.dropping and not self.field:
            self.out.append(escape(data, quote=False))

    def result(self):
        self.close()
        while self.open:
            self.out.append(f"</{self.open.pop()}>")
        return "".join(self.out)


def clean(html, limit=400_000):
    """Safe HTML for Compose. Anything unknown is dropped, never escaped into view."""
    from .mail_fields import LABELS
    cleaner = Cleaner(LABELS)
    cleaner.feed((html or "")[:limit])
    return cleaner.result()


NOTE = re.compile(r'<span class="dn-note"[^>]*>.*?</span>', re.S)
PAGEBREAK = re.compile(r'<div[^>]*data-pagebreak[^>]*>\s*</div>', re.S)
CHECKLIST = re.compile(r'<ul([^>]*) data-type="checklist"([^>]*)>(.*?)</ul>', re.S)
CHECKED = re.compile(r' data-checked="([^"]*)"')


def outgoing(html):
    """What leaves DigiNorth: internal notes and page breaks removed, checklists drawn with ticks that every mail app shows."""
    html = NOTE.sub("", html or "")
    html = PAGEBREAK.sub("", html)
    # Compose keeps zero-width spaces beside chips and pictures so the cursor has somewhere to go. Emails do not need them.
    html = html.replace("\u200b", "")

    def item(match):
        attributes = match.group(1)
        mark = "&#9745;" if 'data-checked="true"' in attributes else "&#9744;"
        return f"<li{CHECKED.sub('', attributes)}>{mark}&nbsp;"

    def ticks(match):
        rest = re.sub(r' style="[^"]*"', "", match.group(1) + match.group(2))
        return f'<ul style="list-style:none;padding-left:0"{rest}>{re.sub(r"<li([^>]*)>", item, match.group(3))}</ul>'
    return CHECKLIST.sub(ticks, html)


FONTS = {
    "Arial": "Arial,Helvetica,sans-serif", "Helvetica": "Helvetica,Arial,sans-serif", "Georgia": "Georgia,'Times New Roman',serif",
    "Times New Roman": "'Times New Roman',Times,serif", "Verdana": "Verdana,Geneva,sans-serif", "Trebuchet MS": "'Trebuchet MS',Arial,sans-serif",
    "Tahoma": "Tahoma,Verdana,sans-serif", "Courier New": "'Courier New',Courier,monospace", "Onest": "Onest,Arial,sans-serif",
}
DESIGN = {"background": "#f3f6fb", "paper": "#ffffff", "width": 640, "font": "Arial", "size": 15, "accent": "#0059dd", "text": "#0b1e3c", "preheader": ""}
COLOUR = re.compile(r"^#[0-9a-fA-F]{3,8}$")


def design_of(value):
    """The design settings of a message, with every value checked."""
    value = value if isinstance(value, dict) else {}
    design = dict(DESIGN)
    for key in ("background", "paper", "accent", "text"):
        if COLOUR.match(str(value.get(key, ""))):
            design[key] = value[key]
    if value.get("font") in FONTS:
        design["font"] = value["font"]
    for key, low, high in (("width", 480, 800), ("size", 12, 20)):
        try:
            design[key] = min(high, max(low, int(value.get(key, design[key]))))
        except (TypeError, ValueError):
            pass
    design["preheader"] = str(value.get("preheader", ""))[:200]
    return design


def wrap(body, design=None, title=""):
    """The whole email around the message: centred, a readable width, and styles most mail apps understand."""
    d = design_of(design)
    font = FONTS[d["font"]]
    preheader = (f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent">{escape(d["preheader"])}</div>'
                 if d["preheader"] else "")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="x-apple-disable-message-reformatting"><title>{escape(title)}</title>
<style>
body{{margin:0;padding:0;background:{d['background']};}}
.dn-body{{font-family:{font};font-size:{d['size']}px;line-height:1.55;color:{d['text']};}}
.dn-body p{{margin:0 0 12px}} .dn-body h1{{font-size:26px;line-height:1.25;margin:0 0 14px}} .dn-body h2{{font-size:21px;line-height:1.3;margin:0 0 12px}}
.dn-body h3{{font-size:17px;margin:0 0 10px}} .dn-body a{{color:{d['accent']}}} .dn-body img{{max-width:100%;height:auto;border:0}}
.dn-body blockquote{{margin:0 0 12px;padding:4px 0 4px 14px;border-left:3px solid #d8e1ed;color:#475873}}
.dn-body table{{border-collapse:collapse}} .dn-body hr{{border:0;border-top:1px solid #d8e1ed;margin:18px 0}}
.dn-body .dn-field{{background:none;padding:0}}
@media (max-width:620px){{.dn-paper{{padding:20px 18px!important}} .dn-columns td{{display:block!important;width:100%!important}}}}
</style></head>
<body>{preheader}<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{d['background']}"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" class="dn-body" width="{d['width']}" cellpadding="0" cellspacing="0" style="width:100%;max-width:{d['width']}px;background:{d['paper']};border-radius:10px;font-family:{font};font-size:{d['size']}px;line-height:1.55;color:{d['text']}">
<tr><td class="dn-paper" style="padding:32px 36px">{body}</td></tr></table>
</td></tr></table></body></html>"""


def absolute(html, origin):
    """Pictures uploaded in Compose are linked from DigiNorth, which mail apps can only reach with the full address."""
    return re.sub(r'(src|href)="/mail/image/', rf'\1="{origin}/mail/image/', html)
