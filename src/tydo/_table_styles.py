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
#let tw-hline-stroke(fields) = {
  let s = fields.at("stroke", default: auto)
  if s == auto { (1, "000000") } else { tw-border(s) }
}
#let tw-table-hlines(it) = {
  let items = it.children
  let n = items.len()
  let seen-content = false
  let out = ()
  for (idx, child) in items.enumerate() {
    let fn = child.func()
    if fn == table.hline or fn == grid.hline {
      let fields = child.fields()
      let y = fields.at("y", default: auto)
      let pos = fields.at("position", default: top)
      let start = fields.at("start", default: 0)
      let end = fields.at("end", default: none)
      let stroke = tw-hline-stroke(fields)
      let loc = if type(y) == int {
        if pos == bottom { y + 1 } else { y }
      } else if not seen-content {
        "top"
      } else if idx == n - 1 or items.slice(idx + 1).all(c => c.func() in (table.hline, table.vline, grid.hline, grid.vline)) {
        "bottom"
      } else if idx > 0 and items.at(idx - 1).func() in (table.header, grid.header) {
        "after-header"
      } else {
        none
      }
      if loc != none and stroke != "unsupported" {
        out.push((loc, stroke, start, end))
      }
    } else if fn == table.header or fn == grid.header {
      seen-content = true
      let hchildren = child.children
      for (hidx, hchild) in hchildren.enumerate() {
        if hchild.func() in (table.hline, grid.hline) {
          let fields = hchild.fields()
          let y = fields.at("y", default: auto)
          let pos = fields.at("position", default: top)
          let start = fields.at("start", default: 0)
          let end = fields.at("end", default: none)
          let stroke = tw-hline-stroke(fields)
          let loc = if type(y) == int {
            if pos == bottom { y + 1 } else { y }
          } else if hidx == 0 {
            "top"
          } else if hidx == hchildren.len() - 1 {
            "after-header"
          } else {
            none
          }
          if loc != none and stroke != "unsupported" {
            out.push((loc, stroke, start, end))
          }
        }
      }
    } else if fn != table.vline and fn != grid.vline {
      seen-content = true
    }
  }
  out
}
#let tw-table-properties(it) = {
  let align = it.align
  let alignments = if type(align) == array { align } else { (align,) }
  (
    inset: tw-sides-of(it.inset).map(tw-inset-pt),
    borders: tw-sides-of(it.stroke).map(tw-border),
    alignment: alignments.map(value => if type(value) == alignment or value == auto { repr(value) } else { none }),
    hlines: tw-table-hlines(it),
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


def _set_cell_border(cell, side, stroke):
    cell_pr = cell._tc.get_or_add_tcPr()
    borders = cell_pr.find(qn("w:tcBorders"))
    if borders is None:
        borders = el("w:tcBorders")
        cell_pr.insert_element_before(borders, "w:shd", "w:tcMar", "w:vAlign")
    if (old := borders.find(qn(f"w:{side}"))) is not None:
        borders.remove(old)
    borders.append(_word_border(side, stroke))


def style_table(table, properties, *, row_count=0):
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
    inside_h = bottom or top
    inside_v = right or left
    for loc, stroke, start, end in properties.get("hlines") or ():
        if start == 0 and end is None:
            if loc in ("top", 0):
                top = stroke
            elif loc == "bottom" or (isinstance(loc, int) and row_count and loc == row_count):
                bottom = stroke
    borders = el("w:tblBorders")
    for side, stroke in zip(
        ("top", "left", "bottom", "right", "insideH", "insideV"),
        (top, left, bottom, right, inside_h, inside_v),
        strict=True,
    ):
        borders.append(_word_border(side, stroke))
    pr.insert_element_before(borders, "w:tblLayout", "w:tblCellMar", "w:tblLook")


def style_cell(
    cell,
    column,
    properties,
    *,
    header=False,
    cell_alignment=None,
    span=1,
    row_index=None,
    row_count=0,
    is_last_header=False,
):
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
        top, bottom, _, _ = properties["borders"]
        _set_cell_border(cell, "bottom", bottom or top)
    for loc, stroke, start, end in properties.get("hlines") or ():
        if column + span <= start or (end is not None and column >= end):
            continue
        partial = start > 0 or end is not None
        if partial and row_index == 0 and loc in ("top", 0):
            _set_cell_border(cell, "top", stroke)
        elif partial and row_count and row_index == row_count - 1 and (
            loc == "bottom" or loc == row_count
        ):
            _set_cell_border(cell, "bottom", stroke)
        elif loc == "after-header" and is_last_header:
            _set_cell_border(cell, "bottom", stroke)
        elif isinstance(loc, int) and 0 < loc < row_count and row_index == loc - 1:
            _set_cell_border(cell, "bottom", stroke)
    for paragraph in cell.paragraphs:
        if horizontal is not None or paragraph.alignment is None:
            paragraph.alignment = horizontal if horizontal is not None else WD_ALIGN_PARAGRAPH.LEFT
        paragraph.paragraph_format.first_line_indent = Pt(0)
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
