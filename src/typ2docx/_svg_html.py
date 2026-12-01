"""Preserve case-sensitive inline SVG while normalizing Typst HTML."""

from base64 import b64encode
from html import escape
from html.parser import HTMLParser

from lxml import html


class _SvgSpans(HTMLParser):
    def __init__(self, content: str):
        super().__init__(convert_charrefs=False)
        self.content = content
        self.line_starts = [0, *(index + 1 for index, char in enumerate(content) if char == "\n")]
        self.depth = 0
        self.start = 0
        self.attributes = {}
        self.spans = []

    def _offset(self):
        line, column = self.getpos()
        return self.line_starts[line - 1] + column

    def handle_starttag(self, tag, attrs):
        if tag != "svg":
            return
        if not self.depth:
            self.start, self.attributes = self._offset(), dict(attrs)
        self.depth += 1

    def handle_endtag(self, tag):
        if tag != "svg" or not self.depth:
            return
        self.depth -= 1
        if not self.depth:
            end = self.content.index(">", self._offset()) + 1
            self.spans.append((self.start, end, self.attributes))

    def handle_startendtag(self, tag, attrs):
        if tag == "svg" and not self.depth:
            start = self._offset()
            self.spans.append((start, start + len(self.get_starttag_text()), dict(attrs)))


def parse_typst_html(data: bytes):
    """Turn top-level SVG frames into data-URI images before HTML lowercases names."""
    if b"<svg" not in data.lower():
        return html.fromstring(data)
    content = data.decode("utf-8")
    scanner = _SvgSpans(content)
    scanner.feed(content)
    scanner.close()
    pieces = []
    cursor = 0
    for start, end, attributes in scanner.spans:
        pieces.append(content[cursor:start])
        markup = content[start:end]
        if "xmlns" not in attributes:
            markup = '<svg xmlns="http://www.w3.org/2000/svg"' + markup[4:]
        encoded = b64encode(markup.encode("utf-8")).decode("ascii")
        image = [f'<img data-tw-inline-svg="1" src="data:image/svg+xml;base64,{encoded}"']
        for key in ("width", "height"):
            if attributes.get(key):
                image.append(f' {key}="{escape(attributes[key], quote=True)}"')
        if attributes.get("aria-label"):
            image.append(f' alt="{escape(attributes["aria-label"], quote=True)}"')
        pieces.append("".join(image) + ">")
        cursor = end
    pieces.append(content[cursor:])
    return html.fromstring("".join(pieces).encode("utf-8"))


def include_svg_widths(tree, typst_widths):
    """Insert intrinsic-width entries for frames that Typst did not count as images."""
    images = tree.xpath("//body//img")
    if not any("data-tw-inline-svg" in image.attrib for image in images):
        return typst_widths
    if sum("data-tw-inline-svg" not in image.attrib for image in images) != len(typst_widths):
        return typst_widths
    widths = iter(typst_widths)
    return [None if "data-tw-inline-svg" in image.attrib else next(widths) for image in images]
