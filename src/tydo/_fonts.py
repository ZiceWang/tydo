"""Carry evaluated Typst text properties into editable Word runs."""

import json
import re
from collections import Counter

from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from ._media import picture_stories
from ._xml import preserve_field_format

FONT_MARKERS = "//span[@data-tw-fonts]"
FONT_STYLE_PREFIX = "Typst Font "
DEFAULT_FAMILY = "Libertinus Serif"
DEFAULT_SIZE = 11

FONT_RULE = """
#show text: it => context if target() == "html" {
  let fonts = text.font
  let size = text.size.to-absolute().pt()
  let fill = if type(text.fill) == color { text.fill.to-hex() } else { repr(type(text.fill)) }
  let weight = text.weight
  let bold = weight in ("semibold", "bold", "extrabold", "black") or (type(weight) == int and weight >= 600)
  let italic = text.style in ("italic", "oblique")
  let default-font = fonts in ("libertinus serif", ("libertinus serif",))
  if fonts == "new computer modern math" or (default-font and size == 11 and fill == "#000000" and not bold and not italic) { it }
  else {
    let specs = if type(fonts) == array { fonts } else { (fonts,) }
    let families = specs.map(spec => if type(spec) == str { spec } else {
      let covers = spec.at("covers", default: none)
      (name: spec.name, covers: if type(covers) == str { covers } else { "custom" })
    })
    html.elem("span", attrs: ("data-tw-fonts": json.encode((families: families, size: size, fill: fill, bold: bold, italic: italic))), it)
  }
} else { it }
"""


def normalize_font_probe_math(tree):
    """Ignore grouping rows and operator markup that Typst shifts during the text probe."""
    for row in reversed(tree.xpath("//math//mrow[not(@*)][count(*)=1]")):
        if not (row.text or "").strip() and not (row[0].tail or "").strip():
            row.drop_tag()
    # Under `#show text: context ...`, Typst serializes named alphabetic operators
    # like `lim`/`max`/`sin` as `<mtext>op</mtext><mspace width="0.16666666666666666em"/>`
    # instead of `<mo lspace="0em" rspace="0.16666666666666666em">op</mo>`.
    for op in tree.xpath("//math//mo"):
        text = (op.text or "").strip()
        if text and all(ch.isalpha() for ch in text):
            op.tag = "mtext"
            op.attrib.clear()
    for space in list(tree.xpath('//math//mspace[@width="0.16666666666666666em"]')):
        if not (space.text or "").strip() and not (space.tail or "").strip():
            space.drop_tree()


_CJK_FONT_RE = re.compile(
    r"[\u4e00-\u9fff]|"
    r"\b(?:simsun|nsimsun|simhei|kaiti|fangsong|yahei|songti|heiti|pingfang|"
    r"stsong|stheiti|stkaiti|stfangsong|fandol\w*|dengxian|youyuan|lishu|"
    r"meiryo|malgun|gothic|mincho|batang|gulim)\b|"
    r"\b(?:noto|source\s+han)\s+(?:serif|sans)\s+(?:sc|tc|hk|jp|kr|cjk)\b",
    re.IGNORECASE,
)


def _is_cjk_family(name):
    return isinstance(name, str) and bool(_CJK_FONT_RE.search(name))


def _families(specs):
    if not specs:
        return None, False
    first = specs[0]
    if isinstance(first, str):
        if (
            len(specs) >= 2
            and isinstance(specs[1], str)
            and not _is_cjk_family(first)
            and _is_cjk_family(specs[1])
        ):
            return (first, specs[1]), len(specs) > 2
        return (first, first), len(specs) > 1
    if first["covers"] == "latin-in-cjk" and len(specs) >= 2 and isinstance(specs[1], str):
        return (first["name"], specs[1]), len(specs) > 2
    return None, True


def prepare_font_styles(tree):
    styles = {}
    unsupported_fills = Counter()
    audit = {"character_styles": [], "fallback_lists": 0, "unsupported_runs": 0}
    for span in tree.xpath(FONT_MARKERS):
        properties = json.loads(span.attrib.pop("data-tw-fonts"))
        if span.xpath("ancestor::math"):
            span.drop_tag()
            continue
        families, fallback = _families(properties["families"])
        if families is None:
            audit["unsupported_runs"] += 1
        else:
            audit["fallback_lists"] += int(fallback)
        size = None if span.xpath("ancestor::sup | ancestor::sub") else properties["size"]
        fill = properties["fill"]
        color = None
        if re.fullmatch(r"#[0-9a-fA-F]{6}", fill):
            color = fill[1:].upper()
        else:
            unsupported_fills["transparent color" if fill.startswith("#") else fill] += 1
        # Keep the existing caption and link typography while passing through
        # the foreground color and explicit weight/style independently of font family support.
        bold = bool(properties.get("bold")) and not bool(
            span.xpath(
                "ancestor::h1 | ancestor::h2 | ancestor::h3 | ancestor::h4"
                " | ancestor::h5 | ancestor::h6 | ancestor::strong | ancestor::b"
            )
        )
        italic = bool(properties.get("italic")) and not bool(
            span.xpath("ancestor::em | ancestor::i")
        )
        if span.xpath("ancestor::figcaption | ancestor::a"):
            audit["unsupported_runs"] += int(families is not None)
            families, size = None, None
            if color == "000000":
                color = None
        if families is None and size is None and color is None and not bold and not italic:
            span.drop_tag()
            continue
        highlighted = bool(span.xpath("ancestor::mark"))
        name = styles.setdefault(
            (families or (None, None), size, color, highlighted, bold, italic),
            f"{FONT_STYLE_PREFIX}{len(styles) + 1}",
        )
        span.set("custom-style", name)
    audit["character_styles"] = [
        {
            "style": name,
            "latin": latin,
            "east_asia": east_asia,
            "size_pt": size,
            "color": color,
            "highlighted": highlighted,
            "bold": bold,
            "italic": italic,
        }
        for ((latin, east_asia), size, color, highlighted, bold, italic), name in styles.items()
    ]
    audit["unsupported_fills"] = dict(unsupported_fills)
    return audit


def apply_font_styles(doc, audit):
    run_styles = {}
    for record in audit["character_styles"]:
        name = record["style"]
        style = (
            doc.styles[name]
            if name in doc.styles
            else doc.styles.add_style(name, WD_STYLE_TYPE.CHARACTER)
        )
        if record["latin"] is not None:
            set_font_families(style.element.get_or_add_rPr(), record["latin"], record["east_asia"])
        if record["size_pt"] is not None:
            style.font.size = Pt(round(record["size_pt"] * 2) / 2)
        if record["color"] is not None:
            style.font.color.rgb = RGBColor.from_string(record["color"])
        if record["highlighted"]:
            style.font.highlight_color = WD_COLOR_INDEX.YELLOW
        if record.get("bold"):
            style.font.bold = True
        if record.get("italic"):
            style.font.italic = True
        if record["color"] is not None or record["highlighted"]:
            run_styles[style.style_id] = record
    if not run_styles:
        return
    for story in picture_stories(doc):
        changed = False
        colored_fields = []
        for properties in story.root.iter(qn("w:rPr")):
            style = properties.find(qn("w:rStyle"))
            if style is None or (record := run_styles.get(style.get(qn("w:val")))) is None:
                continue
            if record["color"] is not None:
                color = properties.get_or_add_color()
                color.attrib.clear()
                color.set(qn("w:val"), record["color"])
                parent = properties.getparent().getparent()
                if parent is not None and parent.tag == qn("w:fldSimple") and len(parent) == 1:
                    colored_fields.append(parent)
            if record["highlighted"]:
                properties.get_or_add_highlight().val = WD_COLOR_INDEX.YELLOW
            changed = True
        for field in colored_fields:
            preserve_field_format(field)
        if changed:
            story.save()


def set_font_families(properties, latin, east_asia):
    fonts = properties.get_or_add_rFonts()
    for attribute in list(fonts.attrib):
        if attribute.lower().endswith("theme"):
            del fonts.attrib[attribute]
    for key, family in (("ascii", latin), ("hAnsi", latin), ("cs", latin), ("eastAsia", east_asia)):
        fonts.set(qn(f"w:{key}"), family)
