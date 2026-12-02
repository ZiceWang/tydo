"""Bridge common evaluated Typst cell styles to Word tables."""

from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt

from ._xml import element as el

TABLE_MARKERS = "//div[@data-tw-table-probe]"
TABLE_PROBE = """
#let tw-sides = ("top", "bottom", "left", "right")
#let tw-sides-of(value) = if type(value) == dictionary {
  tw-sides.map(side => value.at(side, default: none))
} else { (value,) * 4 }
#let tw-inset-pt(value) = {
  if value == none or value == auto { 0 }
  else if type(value) == relative and value.ratio == 0% { value.length.to-absolute().pt() }
}
#let tw-border(value) = {
  if value == none or value == auto { return none }
  if type(value) != stroke { return "unsupported" }
  let paint = if value.paint == auto { black } else { value.paint }
  let width = if value.thickness == auto { 1 } else { value.thickness.to-absolute().pt() }
  if type(paint) != color or value.dash not in (auto, none) { return "unsupported" }
  let hex = paint.to-hex()
  if hex.len() == 7 { (width, hex.slice(1)) } else { "unsupported" }
}
#let tw-table-properties(it) = {
  let align = it.align
  let alignments = if type(align) == array { align } else { (align,) }
  (
    inset: tw-sides-of(it.inset).map(tw-inset-pt),
    borders: tw-sides-of(it.stroke).map(tw-border),
    alignment: alignments.map(value => if type(value) == alignment or value == auto { repr(value) } else { none }),
  )
}
#let tw-native-tracks(columns) = {
  if columns.len() == 0 or not columns.all(track => {
    if type(track) == fraction { track / 1fr > 0 }
    else if type(track) == relative {
      let points = track.length.to-absolute().pt()
      track.ratio >= 0% and points >= 0 and (track.ratio > 0% or points >= 0.05)
    } else { false }
  }) { return none }
  columns.map(track => if type(track) == fraction {
    ("fraction", track / 1fr, 0)
  } else { ("relative", track.ratio / 100%, track.length.to-absolute().pt()) })
}
#show table: it => context if target() == "html" {
  let attrs = ("data-tw-table-probe": json.encode(tw-table-properties(it)))
  let tracks = tw-native-tracks(it.columns)
  if tracks != none { attrs.insert("data-tw-grid-tracks", json.encode(tracks)) }
  html.elem("div", attrs: attrs, it)
} else { it }
"""

_SIDES = ("top", "bottom", "left", "right")
_HORIZONTAL = {
    "start": WD_ALIGN_PARAGRAPH.LEFT,
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "end": WD_ALIGN_PARAGRAPH.RIGHT,
}
_VERTICAL = {
    "top": WD_ALIGN_VERTICAL.TOP,
    "horizon": WD_ALIGN_VERTICAL.CENTER,
    "bottom": WD_ALIGN_VERTICAL.BOTTOM,
}


def _word_border(side, stroke):
    if not isinstance(stroke, list) or stroke[0] <= 0:
        return el(f"w:{side}", val="nil")
    points, color = stroke
    return el(f"w:{side}", val="single", sz=max(2, min(96, round(points * 8))), color=color.upper())


def style_table(table, properties):
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    pr = table._tbl.tblPr
    for tag in ("w:tblBorders", "w:tblCellMar", "w:tblInd", "w:tblLook"):
        for old in pr.findall(qn(tag)):
            pr.remove(old)
    # Disable Pandoc's conditional header decoration; the source supplies the borders.
    pr.append(
        el(
            "w:tblLook",
            firstRow="0",
            lastRow="0",
            firstColumn="0",
            lastColumn="0",
            noHBand="1",
            noVBand="1",
            val="0600",
        )
    )
    left_inset = properties["inset"][2]
    if left_inset:
        # The base Word table anchors cell text; offset it so the leading border starts at the margin.
        pr.insert_element_before(
            el("w:tblInd", w=round(max(0, left_inset) * 20), type="dxa"), "w:tblLook"
        )
    margins = el("w:tblCellMar")
    for side, value in zip(_SIDES, properties["inset"], strict=True):
        if value is not None:
            margins.append(el(f"w:{side}", w=round(max(0, value) * 20), type="dxa"))
    pr.insert_element_before(margins, "w:tblLook")

    top, bottom, left, right = properties["borders"]
    borders = el("w:tblBorders")
    for side, stroke in zip(
        ("top", "left", "bottom", "right", "insideH", "insideV"),
        (top, left, bottom, right, bottom or top, right or left),
        strict=True,
    ):
        borders.append(_word_border(side, stroke))
    pr.insert_element_before(borders, "w:tblLayout", "w:tblCellMar", "w:tblLook")


def style_cell(cell, column, properties, *, header=False, cell_alignment=None):
    alignments = properties["alignment"]
    alignment = (
        cell_alignment
        or (alignments[column % len(alignments)] if alignments else None)
        or "auto"
    )
    axes = alignment.split(" + ")
    horizontal = next((_HORIZONTAL[axis] for axis in axes if axis in _HORIZONTAL), None)
    vertical = next((_VERTICAL[axis] for axis in axes if axis in _VERTICAL), WD_ALIGN_VERTICAL.TOP)
    cell.vertical_alignment = vertical
    if header:
        # Some renderers apply the reference document's header rule even with tblLook disabled.
        cell_pr = cell._tc.get_or_add_tcPr()
        borders = cell_pr.find(qn("w:tcBorders"))
        if borders is None:
            borders = el("w:tcBorders")
            cell_pr.insert_element_before(borders, "w:shd", "w:tcMar", "w:vAlign")
        if (old := borders.find(qn("w:bottom"))) is not None:
            borders.remove(old)
        top, bottom, _, _ = properties["borders"]
        borders.append(_word_border("bottom", bottom or top))
    for paragraph in cell.paragraphs:
        if horizontal is not None or paragraph.alignment is None:
            paragraph.alignment = horizontal if horizontal is not None else WD_ALIGN_PARAGRAPH.LEFT
        paragraph.paragraph_format.first_line_indent = Pt(0)
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
