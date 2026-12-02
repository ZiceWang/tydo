"""Restore explicit semantic blocks in the Word document."""

from docx.oxml.ns import qn
from docx.shared import Pt
from docx.text.paragraph import Paragraph

from ._fonts import set_font_families
from ._xml import element


def _node_text(node):
    return "".join(t.text or "" for t in node.iter(qn("w:t")))


def _make_page_break_paragraph(marker, kind="page"):
    for child in list(marker):
        marker.remove(child)
    props = element("w:pPr")
    props.append(element("w:spacing", before="0", after="0", line="20", lineRule="exact"))
    marker.append(props)
    r = element("w:r")
    r.append(element("w:br", type=kind))
    marker.append(r)


def _make_rule_paragraph(marker, spec):
    points, color = spec if isinstance(spec, list) and len(spec) == 2 else (0.5, "000000")
    for child in list(marker):
        marker.remove(child)
    props = element("w:pPr")
    borders = element("w:pBdr")
    borders.append(
        element(
            "w:bottom",
            val="single",
            sz=str(max(2, min(96, round(points * 8)))),
            space="1",
            color=str(color).upper(),
        )
    )
    props.append(borders)
    props.append(element("w:spacing", before="0", after="60", line="40", lineRule="exact"))
    props.append(element("w:ind", firstLine="0"))
    marker.append(props)


def _set_run_font(run_el, east_asia=None, size_pt=None, bold=None, italic=None):
    rpr = run_el.find(qn("w:rPr"))
    if rpr is None:
        rpr = element("w:rPr")
        run_el.insert(0, rpr)
    if east_asia:
        fonts = rpr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = element("w:rFonts")
            rpr.insert(0, fonts)
        fonts.set(qn("w:eastAsia"), east_asia)
    if size_pt is not None:
        val = str(round(size_pt * 2))
        for tag in ("w:sz", "w:szCs"):
            el_sz = rpr.find(qn(tag))
            if el_sz is None:
                rpr.append(element(tag, val=val))
            else:
                el_sz.set(qn("w:val"), val)
    if bold is not None:
        for tag in ("w:b", "w:bCs"):
            el_b = rpr.find(qn(tag))
            if el_b is None:
                rpr.append(element(tag, val="1" if bold else "0"))
            else:
                el_b.set(qn("w:val"), "1" if bold else "0")
    if italic is not None:
        for tag in ("w:i", "w:iCs"):
            el_i = rpr.find(qn(tag))
            if el_i is None:
                rpr.append(element(tag, val="1" if italic else "0"))
            else:
                el_i.set(qn("w:val"), "1" if italic else "0")


def _set_para_props(
    p_el,
    align=None,
    first_indent_pt=None,
    left_indent_pt=None,
    space_before_pt=None,
    space_after_pt=None,
    keep_next=None,
):
    ppr = p_el.find(qn("w:pPr"))
    if ppr is None:
        ppr = element("w:pPr")
        p_el.insert(0, ppr)
    if align is not None:
        jc = ppr.find(qn("w:jc"))
        if jc is None:
            ppr.append(element("w:jc", val=align))
        else:
            jc.set(qn("w:val"), align)
    if first_indent_pt is not None or left_indent_pt is not None:
        ind = ppr.find(qn("w:ind"))
        if ind is None:
            ind = element("w:ind")
            ppr.append(ind)
        if left_indent_pt is not None:
            ind.set(qn("w:left"), str(round(left_indent_pt * 20)))
        if first_indent_pt is not None:
            if first_indent_pt < 0:
                ind.attrib.pop(qn("w:firstLine"), None)
                ind.set(qn("w:hanging"), str(round(-first_indent_pt * 20)))
            else:
                ind.attrib.pop(qn("w:hanging"), None)
                ind.set(qn("w:firstLine"), str(round(first_indent_pt * 20)))
    if space_before_pt is not None or space_after_pt is not None:
        sp = ppr.find(qn("w:spacing"))
        if sp is None:
            sp = element("w:spacing")
            ppr.append(sp)
        if space_before_pt is not None:
            sp.set(qn("w:before"), str(round(space_before_pt * 20)))
        if space_after_pt is not None:
            sp.set(qn("w:after"), str(round(space_after_pt * 20)))
    if keep_next is not None:
        kn = ppr.find(qn("w:keepNext"))
        if kn is None:
            ppr.append(element("w:keepNext", val="1" if keep_next else "0"))
        else:
            kn.set(qn("w:val"), "1" if keep_next else "0")


def apply_semantic_blocks(body, semantic, style="ieee"):
    """Apply block-level formatting hints and convert page-break markers."""
    starts = {b["start"]: b for b in semantic["blocks"]}
    ends = {b["end"]: b for b in semantic["blocks"]}
    breaks = semantic["flow_breaks"]
    rules = semantic.get("rules", {})
    stack = []
    has_explicit_front = any(s["role"] == "front-page" for s in semantic["sections"])

    if rules:
        for para in list(body.xpath(".//w:p")):
            text = _node_text(para).strip()
            if text in rules:
                _make_rule_paragraph(para, rules[text])

    for child in list(body):
        text = _node_text(child)
        if text in breaks:
            _make_page_break_paragraph(child, breaks[text])
            continue
        if text in starts:
            rec = starts[text]
            rec["start_node"], rec["members"] = child, []
            stack.append(rec)
            continue
        if text in ends:
            rec = ends[text]
            if not stack or stack[-1] is not rec:
                raise ValueError("Semantic block markers became unbalanced in DOCX.")
            rec["end_node"] = child
            stack.pop()
            continue
        if stack:
            for rec in stack:
                rec["members"].append(child)

    if any("end_node" not in b for b in semantic["blocks"]):
        raise ValueError("Pandoc lost a semantic block marker.")

    xlxb = style == "xlxb"
    for rec in semantic["blocks"]:
        role = rec["role"]
        if role in ("front-title", "cover-title"):
            has_explicit_front = True
        for node in rec["members"]:
            if role == "keep-table" and node.tag == qn("w:tbl"):
                # Chain rows of an explicitly unbreakable table, including multi-paragraph cells.
                for row in node.findall(qn("w:tr"))[:-1]:
                    for para in row.iter(qn("w:p")):
                        _set_para_props(para, keep_next=True)
            if node.tag != qn("w:p"):
                continue
            runs = node.findall(".//" + qn("w:r"))
            if role == "paragraph":
                spec = rec["paragraph_style"]
                _set_para_props(
                    node,
                    align=spec.get("align"),
                    first_indent_pt=spec.get("first_indent_pt"),
                    space_before_pt=spec.get("space_before_pt"),
                    space_after_pt=spec.get("space_after_pt"),
                )
                formatting = Paragraph(node, None).paragraph_format
                if "line_spacing" in spec:
                    formatting.line_spacing = spec["line_spacing"]
                if "keep_together" in spec:
                    formatting.keep_together = spec["keep_together"]
                for run in runs:
                    if "font" in spec:
                        set_font_families(run.get_or_add_rPr(), *spec["font"])
                    if "size_pt" in spec:
                        _set_run_font(run, size_pt=spec["size_pt"])
            elif role in ("center", "cover-date"):
                _set_para_props(node, align="center", first_indent_pt=0)
            elif role in ("left", "right"):
                _set_para_props(node, align=role, first_indent_pt=0)
            elif role == "noindent":
                _set_para_props(node, first_indent_pt=0)
            elif role == "abstract-line":
                _set_para_props(
                    node, align="left", first_indent_pt=0, left_indent_pt=20, space_after_pt=2
                )
                paragraph = Paragraph(node, None)
                paragraph.paragraph_format.right_indent = Pt(20)
                paragraph.paragraph_format.line_spacing = 1.12
                for r in runs:
                    _set_run_font(r, size_pt=9)
            elif role == "abstract-en":
                paragraph = Paragraph(node, None)
                paragraph.paragraph_format.line_spacing = 1.15
                paragraph.paragraph_format.space_after = Pt(0)
            elif role in ("cover-detail", "cover-members"):
                _set_para_props(
                    node,
                    align="left",
                    first_indent_pt=0,
                    left_indent_pt=41,
                    space_before_pt=10 if role == "cover-members" else 0,
                    space_after_pt=4,
                    keep_next=True,
                )
                for r in runs:
                    _set_run_font(r, size_pt=12)
            elif role == "cover-title":
                _set_para_props(
                    node,
                    align="center",
                    first_indent_pt=0,
                    space_before_pt=24,
                    space_after_pt=48,
                    keep_next=True,
                )
                for r in runs:
                    _set_run_font(r, east_asia="SimHei", size_pt=22, bold=False)
            elif role == "cover-subtitle":
                _set_para_props(
                    node,
                    align="center",
                    first_indent_pt=0,
                    space_before_pt=6,
                    space_after_pt=18,
                    keep_next=True,
                )
                for r in runs:
                    _set_run_font(r, east_asia="SimHei", size_pt=16, bold=False)
            elif role == "contributions-title":
                _set_para_props(
                    node,
                    align="center",
                    first_indent_pt=0,
                    space_before_pt=0,
                    space_after_pt=18,
                    keep_next=True,
                )
                for r in runs:
                    _set_run_font(r, east_asia="SimHei", size_pt=16, bold=False)
            elif role == "front-title":
                _set_para_props(
                    node,
                    align="center",
                    first_indent_pt=0,
                    space_before_pt=30 if xlxb else 6,
                    space_after_pt=14 if xlxb else 10,
                    keep_next=True,
                )
                for r in runs:
                    _set_run_font(r, east_asia="SimHei", size_pt=22 if xlxb else 17, bold=not xlxb)
            elif role == "front-authors":
                _set_para_props(
                    node,
                    align="center",
                    first_indent_pt=0,
                    space_before_pt=4,
                    space_after_pt=4,
                    keep_next=True,
                )
                for r in runs:
                    _set_run_font(
                        r, east_asia="FangSong" if xlxb else "SimSun", size_pt=13 if xlxb else 10.5
                    )
            elif role == "front-affil":
                _set_para_props(
                    node, align="center", first_indent_pt=0, space_before_pt=0, space_after_pt=10
                )
                for r in runs:
                    _set_run_font(r, east_asia="SimSun", size_pt=8.5 if xlxb else 9)
            elif role == "en-title":
                _set_para_props(
                    node,
                    align="center",
                    first_indent_pt=0,
                    space_before_pt=24 if xlxb else 12,
                    space_after_pt=8,
                    keep_next=True,
                )
                for r in runs:
                    _set_run_font(r, size_pt=12, bold=True)
            elif role == "en-authors":
                _set_para_props(
                    node,
                    align="center",
                    first_indent_pt=0,
                    space_before_pt=4,
                    space_after_pt=4,
                    keep_next=True,
                )
                for r in runs:
                    _set_run_font(r, size_pt=10.5)
            elif role == "en-affil":
                _set_para_props(
                    node, align="center", first_indent_pt=0, space_before_pt=0, space_after_pt=10
                )
                for r in runs:
                    _set_run_font(r, size_pt=8.5, italic=True)
            elif role == "en-heading":
                _set_para_props(
                    node,
                    align="center",
                    first_indent_pt=0,
                    space_before_pt=10,
                    space_after_pt=4,
                    keep_next=True,
                )
                for r in runs:
                    _set_run_font(r, size_pt=10.5, bold=True)
            elif role in ("bib-entry", "bib-zh"):
                indent = 18 if xlxb else 12
                _set_para_props(
                    node,
                    align="left",
                    left_indent_pt=indent,
                    first_indent_pt=-indent,
                    space_before_pt=0,
                    space_after_pt=3 if role == "bib-zh" else 2.5,
                )
                for r in runs:
                    _set_run_font(r, east_asia="SimSun", size_pt=9 if xlxb else 8.5)
        rec["start_node"].getparent().remove(rec["start_node"])
        rec["end_node"].getparent().remove(rec["end_node"])

    return has_explicit_front
