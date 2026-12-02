"""Identify supported drawing elements and verify recovered SVG placements."""

import copy

from lxml import html

from ._html import discard_unused_math_styles

PRIMITIVES = ("rect", "square", "circle", "ellipse", "line", "polygon", "curve")
COMPOSITIONS = ("stack", "rotate", "scale", "move", "skew")
CANVAS_TRIGGERS = ("place", "align")
DRAWING_ELEMENTS = (*PRIMITIVES, *COMPOSITIONS, *CANVAS_TRIGGERS)
DRAWING_XPATH = "//*[@data-tw-drawing]"

_PICTURE_RULE = """
#let tw-horizontal-rule(it) = {
  let fields = it.fields()
  let length = fields.at("length", default: 30pt)
  let has-end = fields.at("end", default: none) != none
  let angle = fields.at("angle", default: 0deg)
  not has-end and angle == 0deg and type(length) == relative and length.ratio > 0%
}
#let tw-picture(it) = context if target() == "html" {
  html.elem("span", attrs: ("data-tw-drawing": "1"), html.frame(it))
} else { it }
"""

_COMPOSITION_RULES = """
#let tw-drawing-info(node) = {
  let kind = repr(node.func())
  if node.func() == math.equation {
    let inline-label = node.fields().at("block", default: true) == false and not node.has("label")
    return (valid: inline-label, paints: false, placed: false)
  }
  let primitive = kind in ("rect", "square", "circle", "ellipse", "line", "polygon", "curve")
  let decoration = kind in (
    "stack", "rotate", "scale", "move", "skew", "block", "box", "pad",
    "place", "align", "sequence", "styled", "text", "space", "linebreak", "strong", "emph", "h", "v",
  )
  if not (primitive or decoration) { return (valid: false, paints: false, placed: false) }
  let fields = node.fields()
  let children = fields.at("children", default: ())
  let body = fields.at(if kind == "styled" { "child" } else { "body" }, default: none)
  if type(body) == content { children.push(body) }
  let details = children.filter(it => type(it) == content).map(tw-drawing-info)
  (
    valid: details.all(it => it.valid),
    paints: primitive or details.any(it => it.paints),
    placed: kind == "place" or details.any(it => it.placed),
  )
}
#let tw-composition(it) = {
  let diagram = tw-drawing-info(it)
  if diagram.valid and diagram.paints { tw-picture(it) } else { it }
}
"""

_CANVAS_RULE = """
#let tw-fixed-length(value) = (
  type(value) == length or (type(value) == relative and value.ratio == 0%)
)
#show block: it => context {
  let fields = it.fields()
  let fixed-canvas = (
    tw-fixed-length(fields.at("width", default: auto)) and
    tw-fixed-length(fields.at("height", default: auto))
  )
  if target() == "html" and fixed-canvas {
    let diagram = tw-drawing-info(it)
    if diagram.valid and diagram.paints and diagram.placed {
      // Unhandled placed children leave an empty div in the original HTML.
      html.elem("div", tw-picture(it))
    } else { it }
  } else { it }
}
"""


def drawing_rules(names):
    rules = [_PICTURE_RULE]
    canvas = any(name in CANVAS_TRIGGERS for name in names)
    if canvas or any(name in COMPOSITIONS for name in names):
        rules.append(_COMPOSITION_RULES)
    rules.extend(
        "#show line: it => if tw-horizontal-rule(it) { it } else { tw-picture(it) }"
        if name == "line"
        else f"#show {name}: tw-picture"
        for name in names
        if name in PRIMITIVES
    )
    rules.extend(f"#show {name}: tw-composition" for name in names if name in COMPOSITIONS)
    if canvas:
        rules.append(_CANVAS_RULE)
    return "\n".join(rules) + "\n"


def unwrap_drawing_images(tree):
    """Expose a sole figure image to Pandoc without changing inline prose."""
    for marker in tree.xpath(DRAWING_XPATH):
        if len(marker) != 1 or marker[0].get("data-tw-inline-svg") != "1":
            continue
        image = marker[0]
        wrapper = marker
        while (
            (parent := wrapper.getparent()).tag in ("div", "p")
            and not parent.attrib
            and len(parent) == 1
            and not (parent.text or "").strip()
            and not (wrapper.tail or "").strip()
        ):
            wrapper = parent
        if (
            parent.tag == "figure"
            and not (marker.text or "").strip()
            and not (image.tail or "").strip()
        ):
            image.tail = wrapper.tail
            parent.replace(wrapper, image)
        else:
            marker.drop_tag()


def _trim_paragraphs(tree):
    for paragraph in tree.xpath("//p[not(ancestor::pre)]"):
        if paragraph.text:
            paragraph.text = paragraph.text.lstrip(" \t\r\n") or None
        if not len(paragraph) and paragraph.text:
            paragraph.text = paragraph.text.rstrip(" \t\r\n") or None
        if len(paragraph) and paragraph[-1].tail:
            paragraph[-1].tail = paragraph[-1].tail.rstrip(" \t\r\n") or None


def _comparison_html(tree):
    _trim_paragraphs(tree)
    discard_unused_math_styles(tree)
    return html.tostring(tree)


def _remove_empty_paragraph(paragraph):
    if not paragraph.attrib and not len(paragraph) and not (paragraph.text or "").strip():
        paragraph.drop_tree()


def _unpaint(tree, split_inline):
    for marker in tree.xpath(DRAWING_XPATH):
        paragraph = marker.getparent()
        if (
            split_inline
            and paragraph.tag == "li"
            and paragraph.xpath('parent::ol/parent::section[@role="doc-endnotes"]')
        ):
            # A single-paragraph Typst footnote omits its <p> wrapper in HTML.
            note = paragraph
            paragraph = html.Element("p")
            paragraph.text, note.text = note.text, None
            paragraph.extend(list(note))
            note.append(paragraph)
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
    return _comparison_html(tree)


def drawing_replay_matches(original, replay):
    """Compare layouts after removing artifacts introduced by inserted drawing frames."""
    baseline = _comparison_html(copy.deepcopy(original))
    return any(_unpaint(copy.deepcopy(replay), split) == baseline for split in (False, True))
