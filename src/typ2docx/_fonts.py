"""Carry evaluated Typst text families into editable Word character styles."""

import json

from docx.enum.style import WD_STYLE_TYPE
from docx.oxml.ns import qn

FONT_MARKERS = "//span[@data-tw-fonts]"

FONT_RULE = """
#show text: it => context if target() == "html" {
  let fonts = text.font
  if fonts in ("libertinus serif", ("libertinus serif",), "new computer modern math") { it }
  else {
    let specs = if type(fonts) == array { fonts } else { (fonts,) }
    let families = specs.map(spec => if type(spec) == str { spec } else {
      let covers = spec.at("covers", default: none)
      (name: spec.name, covers: if type(covers) == str { covers } else { "custom" })
    })
    html.elem("span", attrs: ("data-tw-fonts": json.encode(families)), it)
  }
} else { it }
"""


def normalize_font_probe_math(tree):
    """Ignore grouping rows that Typst adds around one script during the text probe."""
    for row in reversed(tree.xpath("//math//mrow[not(@*)][count(*)=1]")):
        if not (row.text or "").strip() and not (row[0].tail or "").strip():
            row.drop_tag()


def _families(specs):
    if not specs:
        return None, False
    first = specs[0]
    if isinstance(first, str):
        return (first, first), len(specs) > 1
    if first["covers"] == "latin-in-cjk" and len(specs) >= 2 and isinstance(specs[1], str):
        return (first["name"], specs[1]), len(specs) > 2
    return None, True


def prepare_font_styles(tree):
    styles = {}
    audit = {"character_styles": [], "fallback_lists": 0, "unsupported_runs": 0}
    for span in tree.xpath(FONT_MARKERS):
        specs = json.loads(span.attrib.pop("data-tw-fonts"))
        if span.xpath("ancestor::math"):
            span.drop_tag()
            continue
        families, fallback = _families(specs)
        if families is None or span.xpath("ancestor::figcaption | ancestor::a"):
            audit["unsupported_runs"] += 1
            span.drop_tag()
            continue
        audit["fallback_lists"] += int(fallback)
        name = styles.setdefault(families, f"Typst Font {len(styles) + 1}")
        span.set("custom-style", name)
    audit["character_styles"] = [
        {"style": name, "latin": latin, "east_asia": east_asia}
        for (latin, east_asia), name in styles.items()
    ]
    return audit


def apply_font_styles(doc, audit):
    for record in audit["character_styles"]:
        name = record["style"]
        style = (
            doc.styles[name]
            if name in doc.styles
            else doc.styles.add_style(name, WD_STYLE_TYPE.CHARACTER)
        )
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for key in ("ascii", "hAnsi", "cs"):
            fonts.set(qn(f"w:{key}"), record["latin"])
        fonts.set(qn("w:eastAsia"), record["east_asia"])
