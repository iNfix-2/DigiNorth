"""Document view: a message laid out on pages, as a PDF to attach or download.

A small PDF writer, so the site needs nothing extra installed. It understands what Compose writes: headings,
paragraphs, lists and checklists, tables and columns, pictures, dividers and page breaks, with a header, a footer
and page numbers. Text uses the built-in Helvetica. When the text has letters Helvetica lacks, such as the hooked
letters of Hausa, the DejaVu Sans font on this server is embedded instead, so every letter prints.
"""
import io
import re
import struct
import unicodedata
import zlib
from html.parser import HTMLParser
from pathlib import Path

from PIL import Image

SIZES = {"A4": (595.28, 841.89), "Letter": (612.0, 792.0)}
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")

# Helvetica and Helvetica-Bold widths for printable ASCII, in thousandths of the font size.
REGULAR = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, *[556] * 10, 278, 278, 584, 584, 584, 556, 1015,
           667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611,
           278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278,
           556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
BOLD = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, *[556] * 10, 333, 333, 584, 584, 584, 611, 975,
        722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611,
        333, 278, 333, 584, 556, 333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333,
        611, 556, 778, 556, 556, 500, 389, 280, 389, 584]
SPECIAL = {"\u2022": 350, "\u2013": 556, "\u2014": 1000, "\u2018": 222, "\u2019": 222, "\u201c": 333, "\u201d": 333, "\u2026": 1000,
           "\u20ac": 556, "\u2122": 1000, "\u00a0": 278, "\u2610": 556, "\u2611": 556}


def standard_width(char, bold):
    code = ord(char)
    if 32 <= code < 127:
        return (BOLD if bold else REGULAR)[code - 32]
    if char in SPECIAL:
        return SPECIAL[char]
    base = unicodedata.normalize("NFD", char)[0]
    if base != char and 32 <= ord(base) < 127:
        return standard_width(base, bold)
    return 556


def winansi(char):
    try:
        char.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


class TrueType:
    """Just enough of a TrueType file to measure and embed it."""

    def __init__(self, path):
        self.data = Path(path).read_bytes()
        count = struct.unpack(">H", self.data[4:6])[0]
        self.tables = {}
        for i in range(count):
            tag, _, offset, length = struct.unpack(">4sIII", self.data[12 + 16 * i:28 + 16 * i])
            self.tables[tag.decode("latin-1")] = (offset, length)
        head = self.table("head")
        self.units = struct.unpack(">H", head[18:20])[0]
        self.bbox = [v * 1000 // self.units for v in struct.unpack(">hhhh", head[36:44])]
        hhea = self.table("hhea")
        self.ascent, self.descent = (v * 1000 // self.units for v in struct.unpack(">hh", hhea[4:8]))
        metrics = struct.unpack(">H", hhea[34:36])[0]
        hmtx = self.table("hmtx")
        self.advances = [struct.unpack(">H", hmtx[4 * i:4 * i + 2])[0] for i in range(metrics)]
        self.cmap = self.read_cmap()

    def table(self, tag):
        offset, length = self.tables[tag]
        return self.data[offset:offset + length]

    def read_cmap(self):
        data = self.table("cmap")
        mapping = {}
        count = struct.unpack(">H", data[2:4])[0]
        for i in range(count):
            platform, encoding, offset = struct.unpack(">HHI", data[4 + 8 * i:12 + 8 * i])
            if (platform, encoding) not in ((3, 1), (3, 10), (0, 3), (0, 4)):
                continue
            fmt = struct.unpack(">H", data[offset:offset + 2])[0]
            if fmt == 4:
                segments = struct.unpack(">H", data[offset + 6:offset + 8])[0] // 2
                base = offset + 14
                ends = struct.unpack(f">{segments}H", data[base:base + 2 * segments])
                starts = struct.unpack(f">{segments}H", data[base + 2 * segments + 2:base + 4 * segments + 2])
                deltas = struct.unpack(f">{segments}h", data[base + 4 * segments + 2:base + 6 * segments + 2])
                ranges_at = base + 6 * segments + 2
                ranges = struct.unpack(f">{segments}H", data[ranges_at:ranges_at + 2 * segments])
                for s in range(segments):
                    for code in range(starts[s], ends[s] + 1):
                        if code == 0xFFFF:
                            continue
                        if ranges[s] == 0:
                            glyph = (code + deltas[s]) & 0xFFFF
                        else:
                            at = ranges_at + 2 * s + ranges[s] + 2 * (code - starts[s])
                            glyph = struct.unpack(">H", data[at:at + 2])[0]
                            glyph = (glyph + deltas[s]) & 0xFFFF if glyph else 0
                        if glyph:
                            mapping.setdefault(code, glyph)
            elif fmt == 12:
                groups = struct.unpack(">I", data[offset + 12:offset + 16])[0]
                for g in range(groups):
                    start, end, glyph = struct.unpack(">III", data[offset + 16 + 12 * g:offset + 28 + 12 * g])
                    for code in range(start, end + 1):
                        mapping.setdefault(code, glyph + code - start)
        return mapping

    def glyph(self, char):
        return self.cmap.get(ord(char), self.cmap.get(ord("?"), 0))

    def width(self, char):
        glyph = self.glyph(char)
        advance = self.advances[min(glyph, len(self.advances) - 1)]
        return advance * 1000 / self.units


class Blocks(HTMLParser):
    """Compose's HTML as a list of things to place on a page."""
    SIZES = {"h1": 20, "h2": 16, "h3": 13, "h4": 12}

    def __init__(self, images):
        super().__init__(convert_charrefs=True)
        self.images = images
        self.blocks = []
        self.runs = []
        self.bold = self.italic = 0
        self.lists = []
        self.style = {}
        self.table = None
        self.row = None
        self.cell = None
        self.skip = 0
        self.field = False
        self.quote = 0

    def flush(self):
        text = "".join(t for t, *_ in self.runs).strip()
        if self.cell is not None:
            if self.runs:
                self.cell.extend(self.runs + [("\n", False, False)])
        elif text:
            self.blocks.append(("text", self.runs, dict(self.style)))
        self.runs = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.skip:
            if tag == "span":
                self.skip += 1
            return
        if tag == "span" and "dn-note" in (a.get("class") or ""):
            self.skip = 1
            return
        if tag == "span" and a.get("data-field"):
            self.field = True
        style = a.get("style") or ""
        if tag in ("b", "strong") or re.search(r"font-weight:\s*(bold|[6-9]00)", style):
            self.bold += 1
        if tag in ("i", "em") or "font-style:italic" in style.replace(" ", ""):
            self.italic += 1
        if tag in ("p", "div", "h1", "h2", "h3", "h4", "blockquote", "li", "pre"):
            self.flush()
            size = self.SIZES.get(tag, 11)
            align = re.search(r"text-align:\s*(left|right|center|justify)", style)
            self.style = {"size": size, "bold": tag in self.SIZES, "align": (align.group(1) if align else a.get("align", "left")),
                          "indent": 18 * len(self.lists) + 18 * self.quote, "space": 8 if tag in self.SIZES else 5}
            if tag == "blockquote":
                self.quote += 1
                self.style["indent"] += 18
            if tag == "li" and self.lists:
                kind = self.lists[-1]
                kind[1] += 1
                mark = ("\u2611 " if a.get("data-checked") == "true" else "\u2610 ") if kind[0] == "check" else f"{kind[1]}. " if kind[0] == "ol" else "\u2022 "
                self.runs.append((mark, False, False))
        if tag == "div" and a.get("data-pagebreak") is not None:
            self.blocks.append(("break",))
        if tag in ("ul", "ol"):
            self.flush()
            self.lists.append(["check" if a.get("data-type") == "checklist" else tag, 0])
        if tag == "br":
            self.runs.append(("\n", False, False))
        if tag == "hr":
            self.flush()
            self.blocks.append(("rule",))
        if tag == "img":
            self.flush()
            image = self.images(a.get("src", ""))
            width = re.search(r"width:\s*(\d+)px", style)
            if image:
                self.blocks.append(("image", image, int(width.group(1)) if width else int(a.get("width") or 0)))
            elif a.get("alt"):
                self.blocks.append(("text", [(f"[Picture: {a['alt']}]", False, True)], {"size": 10, "align": "left", "indent": 0, "space": 5}))
        if tag == "table" and self.table is None:
            self.flush()
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []
            if tag == "th":
                self.bold += 1

    def handle_endtag(self, tag):
        if self.skip:
            if tag == "span":
                self.skip -= 1
            return
        if tag == "span" and self.field:
            self.field = False
        if tag in ("b", "strong") and self.bold:
            self.bold -= 1
        if tag in ("i", "em") and self.italic:
            self.italic -= 1
        if tag in ("p", "div", "h1", "h2", "h3", "h4", "li", "pre"):
            self.flush()
        if tag == "blockquote":
            self.flush()
            self.quote = max(0, self.quote - 1)
        if tag in ("ul", "ol") and self.lists:
            self.flush()
            self.lists.pop()
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.flush()
            self.row.append(self.cell)
            self.cell = None
            if tag == "th" and self.bold:
                self.bold -= 1
        elif tag == "tr" and self.row is not None and self.table is not None:
            if any("".join(t for t, *_ in c).strip() for c in self.row):
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            if self.table:
                self.blocks.append(("table", self.table))
            self.table = None

    def handle_data(self, data):
        if self.skip:
            return
        text = re.sub(r"\s+", " ", data)
        if self.field:
            text = f"[{text.strip()}]"
        if text:
            self.runs.append((text, bool(self.bold), bool(self.italic)))

    def result(self):
        self.close()
        self.flush()
        return self.blocks


class Writer:
    def __init__(self, unicode_font):
        self.objects = []
        self.fonts = {}
        self.unicode = unicode_font

    def add(self, data):
        self.objects.append(data)
        return len(self.objects)

    def stream(self, data, extra=""):
        packed = zlib.compress(data)
        return self.add(b"<< /Length %d /Filter /FlateDecode %s >>\nstream\n" % (len(packed), extra.encode()) + packed + b"\nendstream")


class Document:
    def __init__(self, options, images):
        size = SIZES.get(options.get("size"), SIZES["A4"])
        self.width, self.height = (size[1], size[0]) if options.get("orientation") == "landscape" else size
        try:
            margin = float(options.get("margin", 20))
        except (TypeError, ValueError):
            margin = 20
        self.margin = max(10, min(40, margin)) * 72 / 25.4
        self.header = str(options.get("header") or "")[:200]
        self.footer = str(options.get("footer") or "")[:200]
        self.numbers = bool(options.get("numbers", True))
        self.title = str(options.get("title") or "")[:200]
        self.images = images
        self.pages = []
        self.page = None
        self.y = 0
        self.unicode = None
        self.used = set()

    # Fonts
    def setup(self, blocks):
        text = "".join(run[0] for block in blocks if block[0] == "text" for run in block[1])
        text += "".join(run[0] for block in blocks if block[0] == "table" for row in block[1] for cell in row for run in cell)
        text += self.header + self.footer + self.title
        if any(not winansi(c) for c in text if c not in "\u2610\u2611\u2022") and (FONT_DIR / "DejaVuSans.ttf").exists():
            self.unicode = {False: TrueType(FONT_DIR / "DejaVuSans.ttf"), True: TrueType(FONT_DIR / "DejaVuSans-Bold.ttf")}

    def plain(self, text):
        return text if self.unicode else text.replace("\u2610", "[ ]").replace("\u2611", "[x]")

    def measure(self, text, bold, size):
        if self.unicode:
            font = self.unicode[bold]
            return sum(font.width(c) for c in text) * size / 1000
        return sum(standard_width(c, bold) for c in self.plain(text)) * size / 1000

    def encode(self, text, bold):
        if self.unicode:
            font = self.unicode[bold]
            glyphs = [font.glyph(c) for c in text]
            self.used.update((bold, g, c) for g, c in zip(glyphs, text))
            return "<" + "".join(f"{g:04X}" for g in glyphs) + ">"
        raw = self.plain(text).encode("cp1252", "replace")
        return "(" + raw.decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"

    # Pages
    def new_page(self):
        self.page = {"ops": [], "images": []}
        self.pages.append(self.page)
        self.y = self.height - self.margin - (14 if self.header else 0)

    def ensure(self, height):
        if self.page is None or self.y - height < self.margin + (14 if self.footer or self.numbers else 0):
            self.new_page()

    def text_at(self, x, y, text, bold=False, italic=False, size=11, grey=False):
        font = "/F2" if bold else "/F1"
        skew = " 1 0 0.21 1 %.2f %.2f Tm" % (x, y) if italic else " 1 0 0 1 %.2f %.2f Tm" % (x, y)
        colour = "0.37 0.44 0.54 rg " if grey else "0.04 0.12 0.24 rg "
        self.page["ops"].append(f"BT {colour}{font} {size} Tf{skew} {self.encode(text, bold)} Tj ET")

    def lines(self, runs, size, width, bold_all=False):
        """Break runs into lines that fit the width."""
        words = []
        for text, bold, italic in runs:
            bold = bold or bold_all
            for part in re.split(r"(\n| )", text):
                if part:
                    words.append((part, bold, italic))
        lines, line, used = [], [], 0.0
        for word, bold, italic in words:
            if word == "\n":
                lines.append(line)
                line, used = [], 0.0
                continue
            w = self.measure(word, bold, size)
            if word != " " and used + w > width and line:
                while line and line[-1][0] == " ":
                    used -= line.pop()[3]
                lines.append(line)
                line, used = [], 0.0
            if word == " " and not line:
                continue
            line.append((word, bold, italic, w))
            used += w
        if line:
            lines.append(line)
        return [l for l in lines if l] or []

    def place_text(self, runs, style):
        size = style.get("size", 11)
        indent = style.get("indent", 0)
        width = self.width - 2 * self.margin - indent
        lines = self.lines(runs, size, width, style.get("bold"))
        height = size * 1.4
        for line in lines:
            self.ensure(height)
            used = sum(part[3] for part in line)
            x = self.margin + indent
            if style.get("align") == "center":
                x += (width - used) / 2
            elif style.get("align") == "right":
                x += width - used
            self.y -= size * 1.15
            for word, bold, italic, w in line:
                if word.strip():
                    self.text_at(x, self.y, word, bold, italic, size)
                x += w
            self.y -= size * 0.25
        self.y -= style.get("space", 5)

    def place_rule(self):
        self.ensure(16)
        self.y -= 8
        self.page["ops"].append(f"0.85 0.88 0.93 RG 0.8 w {self.margin:.2f} {self.y:.2f} m {self.width - self.margin:.2f} {self.y:.2f} l S")
        self.y -= 8

    def place_image(self, image, wanted):
        data, w, h = image
        most = self.width - 2 * self.margin
        width = min(most, wanted * 0.75 if wanted else w * 0.75, most)
        height = width * h / w
        room = self.height - 2 * self.margin - 30
        if height > room:
            height, width = room, room * w / h
        self.ensure(height + 8)
        self.y -= height
        name = f"/Im{len(self.page['images']) + 1}"
        self.page["images"].append((name, data, w, h))
        self.page["ops"].append(f"q {width:.2f} 0 0 {height:.2f} {self.margin:.2f} {self.y:.2f} cm {name} Do Q")
        self.y -= 10

    def place_table(self, rows):
        columns = max(len(r) for r in rows)
        width = (self.width - 2 * self.margin) / columns
        size = 10
        for row in rows:
            cells = [self.lines(cell, size, width - 10) for cell in row] + [[]] * (columns - len(row))
            height = max(len(c) for c in cells) * size * 1.4 + 10
            self.ensure(height)
            top = self.y
            for index, cell in enumerate(cells):
                x = self.margin + index * width
                y = top - 5
                for line in cell:
                    y -= size * 1.2
                    left = x + 5
                    for word, bold, italic, w in line:
                        if word.strip():
                            self.text_at(left, y, word, bold, italic, size)
                        left += w
                    y -= size * 0.2
                self.page["ops"].append(f"0.85 0.88 0.93 RG 0.6 w {x:.2f} {top - height:.2f} {width:.2f} {height:.2f} re S")
            self.y = top - height
        self.y -= 10

    def build(self, blocks):
        self.setup(blocks)
        self.new_page()
        if self.title:
            self.place_text([(self.title, True, False)], {"size": 18, "bold": True, "space": 12})
        for block in blocks:
            if block[0] == "text":
                self.place_text(block[1], block[2])
            elif block[0] == "rule":
                self.place_rule()
            elif block[0] == "break":
                self.new_page()
            elif block[0] == "image":
                self.place_image(block[1], block[2])
            elif block[0] == "table":
                self.place_table(block[1])
        total = len(self.pages)
        for number, page in enumerate(self.pages, 1):
            self.page = page
            if self.header:
                self.text_at(self.margin, self.height - self.margin + 4, self.header, size=9, grey=True)
            if self.footer:
                self.text_at(self.margin, self.margin - 18, self.footer, size=9, grey=True)
            if self.numbers:
                label = f"Page {number} of {total}"
                self.text_at(self.width - self.margin - self.measure(label, False, 9), self.margin - 18, label, size=9, grey=True)
        return self.write()

    def font_objects(self, writer):
        if not self.unicode:
            return {key: writer.add(b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % name)
                    for key, name in (("F1", b"Helvetica"), ("F2", b"Helvetica-Bold"))}
        result = {}
        for key, bold in (("F1", False), ("F2", True)):
            font = self.unicode[bold]
            name = b"DejaVuSans-Bold" if bold else b"DejaVuSans"
            file_id = writer.stream(font.data, f"/Length1 {len(font.data)}")
            descriptor = writer.add(b"<< /Type /FontDescriptor /FontName /%s /Flags 32 /FontBBox [%d %d %d %d] /ItalicAngle 0 /Ascent %d /Descent %d "
                                    b"/CapHeight %d /StemV 80 /FontFile2 %d 0 R >>" % (name, *font.bbox, font.ascent, font.descent, font.ascent, file_id))
            used = sorted({(g, c) for b, g, c in self.used if b == bold})
            widths = " ".join(f"{g} [{font.width(c):.0f}]" for g, c in used)
            cid = writer.add(b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /%s /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
                             b"/FontDescriptor %d 0 R /DW 600 /W [%s] /CIDToGIDMap /Identity >>" % (name, descriptor, widths.encode()))
            pairs = "\n".join(f"<{g:04X}> <{ord(c):04X}>" for g, c in used if ord(c) < 0x10000)
            cmap = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def "
                    "/CMapName /Adobe-Identity-UCS def /CMapType 2 def 1 begincodespacerange <0000> <FFFF> endcodespacerange "
                    f"{len(used)} beginbfchar\n{pairs}\nendbfchar endcmap CMapName currentdict /CMap defineresource pop end end")
            unicode_map = writer.stream(cmap.encode())
            result[key] = writer.add(b"<< /Type /Font /Subtype /Type0 /BaseFont /%s /Encoding /Identity-H /DescendantFonts [%d 0 R] /ToUnicode %d 0 R >>"
                                     % (name, cid, unicode_map))
        return result

    def write(self):
        writer = Writer(self.unicode)
        writer.add(b"")  # 1: catalog, filled in at the end
        writer.add(b"")  # 2: page tree
        fonts = self.font_objects(writer)
        kids = []
        for page in self.pages:
            xobjects = []
            for name, data, w, h in page["images"]:
                image = writer.add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB /BitsPerComponent 8 "
                                   b"/Filter /DCTDecode /Length %d >>\nstream\n" % (w, h, len(data)) + data + b"\nendstream")
                xobjects.append(f"{name} {image} 0 R")
            content = writer.stream("\n".join(page["ops"]).encode("latin-1"))
            resources = f"<< /Font << /F1 {fonts['F1']} 0 R /F2 {fonts['F2']} 0 R >> /XObject << {' '.join(xobjects)} >> >>"
            kids.append(writer.add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.width:.2f} {self.height:.2f}] /Resources {resources} "
                                   f"/Contents {content} 0 R >>".encode()))
        writer.objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        writer.objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
        out = io.BytesIO()
        out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for number, data in enumerate(writer.objects, 1):
            offsets.append(out.tell())
            out.write(b"%d 0 obj\n" % number + data + b"\nendobj\n")
        start = out.tell()
        out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(offsets) + 1))
        for offset in offsets:
            out.write(b"%010d 00000 n \n" % offset)
        info = ""
        out.write(f"trailer\n<< /Size {len(offsets) + 1} /Root 1 0 R{info} >>\nstartxref\n{start}\n%%EOF\n".encode())
        return out.getvalue()


def jpeg(raw):
    """A picture as JPEG for the PDF, on white where it was transparent, at most 1600 pixels wide."""
    try:
        with Image.open(io.BytesIO(raw)) as picture:
            picture.load()
            if picture.width * picture.height > 30_000_000:
                return None
            if picture.mode in ("RGBA", "LA", "P"):
                picture = picture.convert("RGBA")
                ground = Image.new("RGB", picture.size, "white")
                ground.paste(picture, mask=picture.split()[-1])
                picture = ground
            picture = picture.convert("RGB")
            if picture.width > 1600:
                picture = picture.resize((1600, round(picture.height * 1600 / picture.width)))
            out = io.BytesIO()
            picture.save(out, "JPEG", quality=85)
            return out.getvalue(), picture.width, picture.height
    except Exception:
        return None


def render(html, options, load_image):
    """A PDF of this HTML. load_image turns a picture's address into its bytes, or None for pictures from elsewhere."""
    def images(src):
        raw = load_image(src)
        return jpeg(raw) if raw else None
    blocks = Blocks(images)
    blocks.feed(html or "")
    return Document(options or {}, images).build(blocks.result())
