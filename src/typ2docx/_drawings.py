"""Identify supported drawing elements and verify recovered SVG placements."""

import copy

from lxml import html

PRIMITIVES = ("rect", "square", "circle", "ellipse", "line", "polygon", "curve")
DRAWING_XPATH = "//*[@data-tw-drawing]"


def drawing_rules(names):
    return (
        '#let tw-picture(it) = html.elem("span", attrs: ("data-tw-drawing": "1"), html.frame(it))\n'
        + "\n".join(f"#show {name}: tw-picture" for name in names)
        + "\n"
    )


def _trim_paragraphs(tree):
    for paragraph in tree.xpath("//p[not(ancestor::pre)]"):
        if paragraph.text:
            paragraph.text = paragraph.text.lstrip(" \t\r\n") or None
        if not len(paragraph) and paragraph.text:
            paragraph.text = paragraph.text.rstrip(" \t\r\n") or None
        if len(paragraph) and paragraph[-1].tail:
            paragraph[-1].tail = paragraph[-1].tail.rstrip(" \t\r\n") or None


def _remove_empty_paragraph(paragraph):
    if not paragraph.attrib and not len(paragraph) and not (paragraph.text or "").strip():
        paragraph.drop_tree()


def _unpaint(tree, split_inline):
    for marker in tree.xpath(DRAWING_XPATH):
        paragraph = marker.getparent()
        if paragraph.tag != "p":
            marker.drop_tree()
            continue
        if not split_inline:
            marker.drop_tree()
        else:
            after = html.Element("p")
            after.text = marker.tail
            for node in list(marker.itersiblings()):
                after.append(node)
            marker.getparent().remove(marker)
            paragraph.addnext(after)
            _remove_empty_paragraph(after)
        _remove_empty_paragraph(paragraph)
    _trim_paragraphs(tree)
    return html.tostring(tree)


def drawing_replay_matches(original, replay):
    """Ignore only drawing markers and paragraph breaks caused by omitted inline shapes."""
    expected = copy.deepcopy(original)
    _trim_paragraphs(expected)
    baseline = html.tostring(expected)
    return any(_unpaint(copy.deepcopy(replay), split) == baseline for split in (False, True))
