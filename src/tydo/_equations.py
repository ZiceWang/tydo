"""Transfer equation numbering and references around Pandoc's OMML output."""

import copy
import re

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from lxml import html

from ._xml import element as el
from ._xml import field
from ._xml import text_run as run


def prepare_equations(tree, source_equations, warnings):
    # Preserve block-equation anchors; Pandoc's HTML math reader discards math IDs.
    equations = {}
    equation_markers = {}
    equation_parens = {}
    static_equations = {}
    math_nodes = tree.xpath('//math[@display="block"]')
    if len(math_nodes) != len(source_equations):
        raise ValueError("HTML and Typst display-equation counts differ")
    for index, (m, meta) in enumerate(zip(math_nodes, source_equations), 1):
        if not meta["numbered"] and "id" not in m.attrib:
            continue
        ident = m.attrib.pop("id", f"eq_auto_{index}").replace("-", "_")
        wrapper = html.Element("div", id=ident)
        m.addprevious(wrapper)
        wrapper.append(m)
        if not meta["numbered"]:
            continue
        if meta["decimal"]:
            equations[ident] = meta["number"]
            equation_parens[ident] = meta["parens"]
        elif meta["display"] is None:
            warnings.append(
                f"{ident}: equation numbering returned non-text content; number omitted."
            )
            continue
        else:
            static_equations[ident] = meta["display"]
        marker = html.Element("p")
        marker.text = f"TWEQUATION{index:05}"
        wrapper.addprevious(marker)
        equation_markers[marker.text] = ident
    return equations, equation_markers, equation_parens, static_equations


def locate_equations(body, equation_markers):
    mathparas = {}
    for marker in body.xpath(".//w:p"):
        ident = equation_markers.get("".join(marker.xpath(".//w:t/text()")))
        if ident is None:
            continue
        equation = next((s for s in marker.itersiblings() if s.tag == qn("w:p")), None)
        if equation is None or equation.find(".//" + qn("m:oMathPara")) is None:
            raise ValueError(f"{ident}: could not find native Word math after its marker")
        mathparas["_" + ident] = equation
        marker.getparent().remove(marker)
    return mathparas


def restore_equations(
    doc,
    body,
    equations,
    static_equations,
    equation_parens,
    mathparas,
    wide_nodes,
    full_mm,
    column_mm,
    section_sizes,
):
    # Restore each display equation's visible number as a Word SEQ field.
    if mathparas.keys() != equations.keys() | static_equations.keys():
        raise ValueError("One or more numbered display equations were dropped by Pandoc.")
    previous_number = 0
    next_math_bookmark = (
        max([int(b.get(qn("w:id"))) for b in body.xpath(".//w:bookmarkStart")] + [0]) + 1
    )
    equation_tables = set()
    for ident, old in mathparas.items():
        n = equations.get(ident)
        static_label = static_equations.get(ident)
        # Remove Pandoc's empty anchor, then anchor the actual sequence number.
        for start in body.xpath(".//w:bookmarkStart"):
            if start.get(qn("w:name")) == ident:
                bid = start.get(qn("w:id"))
                for end in body.xpath(".//w:bookmarkEnd"):
                    if end.get(qn("w:id")) == bid:
                        end.getparent().remove(end)
                start.getparent().remove(start)

        number_paragraph = el("w:p")
        number_props = el("w:pPr")
        number_props.append(el("w:jc", val="right"))
        number_paragraph.append(number_props)
        bookmark_id = next_math_bookmark
        next_math_bookmark += 1
        if equation_parens.get(ident):
            number_paragraph.append(run("("))
        number_paragraph.append(el("w:bookmarkStart", id=bookmark_id, name=ident))
        if static_label is not None:
            number_paragraph.append(run(static_label))
        else:
            reset = f" \\r {n}" if n != previous_number + 1 else ""
            number_paragraph.append(field(" SEQ Equation \\* ARABIC" + reset + " ", n))
            previous_number = n
        number_paragraph.append(el("w:bookmarkEnd", id=bookmark_id))
        if equation_parens.get(ident):
            number_paragraph.append(run(")"))
        if old.getparent() is not body:
            old.addnext(number_paragraph)
            continue

        tab = doc.add_table(rows=1, cols=2)
        tab.autofit = False
        equation_tables.add(tab._tbl)
        eq_width = full_mm if old in wide_nodes else column_mm
        if old in section_sizes:
            eq_width = section_sizes[old][0]
        label_width = len(static_label) * 2 if static_label is not None else 0
        num_width = min(max(9.5, label_width), eq_width * 0.4)
        tab.columns[0].width = Mm(eq_width - num_width)
        tab.columns[1].width = Mm(num_width)
        tab.cell(0, 0).width = Mm(eq_width - num_width)
        tab.cell(0, 1).width = Mm(num_width)
        pr = tab._tbl.tblPr
        width = pr.find(qn("w:tblW"))
        width.set(qn("w:type"), "dxa")
        width.set(qn("w:w"), str(round(eq_width * 1440 / 25.4)))
        borders = el("w:tblBorders")
        for edge in ["top", "left", "bottom", "right", "insideH", "insideV"]:
            borders.append(el("w:" + edge, val="nil"))
        pr.append(borders)
        cell_margins = el("w:tblCellMar")
        for edge in ["top", "left", "bottom", "right"]:
            cell_margins.append(el("w:" + edge, w="0", type="dxa"))
        pr.append(cell_margins)
        for cell in tab.rows[0].cells:
            p = cell.paragraphs[0]
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(5)
            cell.vertical_alignment = 1
        eqp = tab.cell(0, 0).paragraphs[0]
        eqp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        om = copy.deepcopy(old.find(".//" + qn("m:oMathPara")))
        eqp._p.append(om)
        nump = tab.cell(0, 1).paragraphs[0]
        nump.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        nump._p.extend(list(number_paragraph)[1:])
        tab.rows[0]._tr.get_or_add_trPr().append(el("w:cantSplit"))
        old.addprevious(tab._tbl)
        old.getparent().remove(old)
        if old in wide_nodes:
            wide_nodes.remove(old)
            wide_nodes.add(tab._tbl)

    # Formula references become updateable REF fields; other links remain clickable.
    ref_count = 0
    for link in list(body.xpath(".//w:hyperlink")):
        ident = link.get(qn("w:anchor"))
        if ident not in equations:
            continue
        text = "".join(link.xpath(".//w:t/text()"))
        prefix = re.sub(r"\d+\s*$", "", text)
        if prefix:
            link.addprevious(run(prefix))
        link.addprevious(field(f" REF {ident} \\h ", equations[ident]))
        link.getparent().remove(link)
        ref_count += 1
    return equation_tables, ref_count


def configure_math_font(body):
    # Pin math font size, including inline fractions, to the paper's text size.
    for mr in body.xpath(".//m:r"):
        pr = mr.find(qn("w:rPr"))
        if pr is None:
            pr = el("w:rPr")
            mpr = mr.find(qn("m:rPr"))
            mr.insert(1 if mpr is not None else 0, pr)
        fonts = pr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = el("w:rFonts")
            pr.insert(0, fonts)
        for key in ["ascii", "hAnsi", "eastAsia", "cs"]:
            fonts.set(qn("w:" + key), "Cambria Math")
        size = pr.find(qn("w:sz"))
        if size is None:
            pr.append(el("w:sz", val="20"))
        else:
            size.set(qn("w:val"), "20")
