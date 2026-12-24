"""Extract source blocks and render them in their original order."""

from html import escape
from html.parser import HTMLParser


class AwardText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.finished = False
        self.blocks = []
        self.parts = []
        self.source_line = 1
        self.table = 0
        self.cells = None
        self.skip = None
        self.style = ""

    def text(self):
        result = " ".join("".join(self.parts).split())
        self.parts.clear()
        return result

    def emit(self, **fields):
        self.blocks.append({"id": f"P{len(self.blocks) + 1:06d}", "line": self.source_line, **fields})

    def flush(self):
        if self.cells is not None:
            self.parts.append(" ")
            return
        text = self.text()
        if text:
            self.emit(text=text, style=self.style)

    def handle_starttag(self, tag, attrs):
        metadata = dict(attrs)
        if not self.depth:
            if tag == "div" and metadata.get("id") == "mainContent":
                if self.finished:
                    raise ValueError("Duplicate document boundary")
                self.depth = 1
            return
        if self.skip:
            return
        if tag in ("script", "style", "noscript"):
            self.skip = tag
        elif tag == "div":
            self.flush()
            self.depth += 1
        elif tag == "table":
            if self.cells is not None:
                raise ValueError("Nested table needs review")
            self.flush()
            self.table += 1
        elif tag == "tr":
            self.flush()
            self.cells = []
            self.source_line = self.getpos()[0]
        elif tag in ("td", "th") and self.cells is not None:
            self.cell = {"tag": tag}
            for key in ("colspan", "rowspan"):
                if key in metadata:
                    self.cell[key] = int(metadata[key])
        elif tag in ("p", "li", "h1", "h2", "h3", "h4", "h5", "h6"):
            self.flush()
            if self.cells is None:
                self.source_line = self.getpos()[0]
            self.style = tag if tag.startswith("h") else metadata.get("class") or tag
        elif tag == "br":
            self.parts.append(" ")
        elif tag == "img":
            self.parts.append(" [Image: " + (metadata.get("alt") or "see source") + "] ")

    def handle_data(self, data):
        if self.depth and not self.skip:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if self.skip:
            if tag == self.skip:
                self.skip = None
            return
        if tag in ("td", "th") and self.cells is not None:
            self.cells.append({**self.cell, "text": self.text()})
        elif tag == "tr" and self.cells is not None:
            if self.cells:
                self.emit(table=self.table, cells=self.cells)
            self.cells = None
        elif tag in ("div", "p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table"):
            self.flush()
            self.style = ""
            if tag == "div":
                self.depth -= 1
                self.finished = self.depth == 0


def extract(raw, code):
    parser = AwardText()
    parser.feed(raw.decode("utf-8-sig"))
    parser.close()
    if not parser.finished or parser.cells is not None:
        raise ValueError(f"{code}: incomplete mainContent")
    if not any(code in block.get("text", "") for block in parser.blocks[:5]):
        raise ValueError(f"{code}: award number missing from document header")
    if not any(block.get("style") == "h1" for block in parser.blocks):
        raise ValueError(f"{code}: award title missing")
    return parser.blocks


def rulebook(document):
    code = document["award"]
    lines = [f"# {code} · {escape(document['title'])}", "",
             f"[Source snapshot](../../awards/{code}.html) · [Classifications](ruleset.json)", ""]
    current = None
    for block in document["blocks"]:
        table = block.get("table")
        if table != current:
            if current is not None:
                lines.extend(["</table>", ""])
            if table is not None:
                lines.append("<table>")
            current = table
        anchor = block["id"]
        if table is not None:
            cells = []
            for cell in block["cells"]:
                tag = cell["tag"]
                spans = "".join(f' {key}="{cell[key]}"' for key in ("colspan", "rowspan") if key in cell)
                cells.append(f"<{tag}{spans}>{escape(cell['text'])}</{tag}>")
            lines.append(f'<tr id="{anchor}">' + "".join(cells) + "</tr>")
        else:
            tag = "h3" if block["kind"] == "heading" else "p"
            lines.extend([f'<{tag} id="{anchor}">{escape(block["text"])}</{tag}>', ""])
    if current is not None:
        lines.extend(["</table>", ""])
    return "\n".join(lines)
