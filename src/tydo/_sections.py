"""Manage Word section boundaries, geometry, headers and footers."""

import copy

from docx.enum.section import WD_ORIENT, WD_SECTION_START
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.section import Section
from docx.shared import Mm, Pt

from ._semantic import _make_page_break_paragraph, _node_text, _set_run_font
from ._xml import W, element, field
from ._xml import element as el

_PAGE_SCOPES = ("page", "front-page", "cover-page", "contributions-page")
_FLOW_NODES = {qn("w:p"), qn("w:tbl")}
_SECTION_PATH = "w:pPr/w:sectPr"


def collect_single_sections(body, sections, wide_nodes):
    """Capture single-column section boundaries and mark inner tables/figures wide."""
    starts = {s["start"]: s for s in sections}
    ends = {s["end"]: s for s in sections}
    stack = []
    for child in list(body):
        text = _node_text(child)
        if text in starts:
            rec = starts[text]
            rec["start_node"], rec["members"] = child, []
            rec["children"] = []
            rec["parent_index"] = stack[-1]["index"] if stack else None
            if stack:
                stack[-1]["children"].append(rec)
            stack.append(rec)
        elif text in ends:
            rec = ends[text]
            if not stack or stack[-1] is not rec:
                raise ValueError("Single-column section markers became unbalanced in DOCX.")
            rec["end_node"] = child
            stack.pop()
        elif stack:
            for rec in stack:
                rec["members"].append(child)
            if stack[-1]["role"] != "columns":
                wide_nodes.add(child)
    if any("end_node" not in s for s in sections):
        raise ValueError("Pandoc lost a single-column section marker.")


def section_content_sizes(sections, full_mm, height_mm, issues):
    """Resolve each flow container's usable dimensions before sizing its content."""
    sizes = {}
    region_sizes = {None: (full_mm, height_mm)}
    region_columns = {None: 1}
    to_mm = 25.4 / 72
    for rec in sections:
        width, height = region_sizes[rec["parent_index"]]
        count = rec.get("columns", 1)
        gutter = rec.get("gutter_mm", 0) + width * rec.get("gutter_ratio", 0)
        if setup := rec.get("page_setup"):
            margins = setup["margins"]
            width = (setup["width"] - margins["left"] - margins["right"]) * to_mm
            height = (setup["height"] - margins["top"] - margins["bottom"]) * to_mm
            count, gutter = setup["columns"], setup["gutter"] * to_mm
        if count > 1 and not 0 <= gutter * (count - 1) < width:
            gutter = min(7, width / (2 * (count - 1)))
            issues.append(dict(feature="column-gap", reason="Used a fallback gap in a narrower section."))
        if rec["role"] == "columns":
            rec["gutter_mm"] = gutter
            if region_columns[rec["parent_index"]] > 1:
                issues.append(dict(
                    feature="columns", reason="Word cannot confine a section to one column of its parent."
                ))
        column_width = width if count == 1 else (width - gutter * (count - 1)) / count
        region_sizes[rec["index"]] = (column_width, height)
        region_columns[rec["index"]] = count
        sizes.update((node, (column_width, height, count)) for node in rec["members"])
    return sizes


def _make_section_break(
    marker, template_sec, section_columns, break_type="continuous", gutter_mm=None
):
    for child in list(marker):
        marker.remove(child)
    props = element("w:pPr")
    props.append(element("w:spacing", before="0", after="0", line="20", lineRule="exact"))
    props.append(element("w:keepNext", val="0"))
    section = copy.deepcopy(template_sec)
    cols = section.find(qn("w:cols"))
    if cols is None:
        cols = element("w:cols")
        section.append(cols)
    cols.set(qn("w:num"), str(section_columns))
    if gutter_mm is not None:
        cols.set(qn("w:space"), str(round(gutter_mm * 1440 / 25.4)))
    kind = section.find(qn("w:type"))
    if kind is None:
        kind = element("w:type")
        section.insert(0, kind)
    kind.set(qn("w:val"), break_type)
    props.append(section)
    marker.append(props)
    r = element("w:r")
    rp = element("w:rPr")
    rp.append(element("w:sz", val="2"))
    r.append(rp)
    marker.append(r)
    return section


def _scope_geometry(rec, template):
    setup = rec.get("page_setup")
    if not setup:
        return template, 1, None
    props = copy.deepcopy(template)
    section = Section(props, None)
    section.page_width = Pt(setup["width"])
    section.page_height = Pt(setup["height"])
    section.orientation = (
        WD_ORIENT.LANDSCAPE if setup["width"] > setup["height"] else WD_ORIENT.PORTRAIT
    )
    for edge, value in setup["margins"].items():
        setattr(section, edge + "_margin", Pt(value))
    return props, setup["columns"], setup["gutter"] * 25.4 / 72


def _has_flow_between(left, right):
    for node in left.itersiblings():
        if node is right:
            return False
        if node.tag in _FLOW_NODES:
            return True
    return False


def _finish_scope(rec, template, columns, gutter, entry, discard):
    """Emit the scope's segments, including any nested column transitions."""
    previous = rec["start_node"]
    end = rec["end_node"]
    emitted = []
    for child in rec["children"]:
        start = child["start_node"]
        child_entry = "nextPage" if child["mode"] == "page" else "continuous"
        if _has_flow_between(previous, start):
            emitted.append(_make_section_break(start, template, columns, entry, gutter))
        else:
            discard.append(start)
            if entry == "nextPage":
                child_entry = "nextPage"
        if child["role"] in _PAGE_SCOPES:
            child_template, child_cols, child_gutter = _scope_geometry(child, template)
        else:
            child_template = template
            child_cols = child.get("columns", 1)
            child_gutter = child.get("gutter_mm")
        emitted.extend(_finish_scope(child, child_template, child_cols, child_gutter, child_entry, discard))
        previous = child["end_node"]
        entry = "nextPage" if child["mode"] == "page" else "continuous"
    if not emitted or _has_flow_between(previous, end):
        emitted.append(_make_section_break(end, template, columns, entry, gutter))
    else:
        discard.append(end)
    rec["section_properties"] = emitted
    return emitted


def _write_scope(rec, template, columns, gutter, entry, skip_start):
    discard = [rec["start_node"]] if skip_start else []
    _finish_scope(rec, template, columns, gutter, entry, discard)
    for node in discard:
        node.getparent().remove(node)


def apply_assignment_pages(body, sections, journal_section):
    """Close each leading assignment page with its own Word section."""
    assignment = []
    for rec in sections:
        if rec["parent_index"] is not None or rec["role"] not in ("front-page", "cover-page", "contributions-page"):
            continue
        end = rec["end_node"]
        # The template may also supply a page break at the transition.
        next_node = end.getnext()
        if next_node is not None and next_node.find('.//w:br[@w:type="page"]', W) is not None:
            body.remove(next_node)
        template, columns, gutter = _scope_geometry(rec, journal_section)
        _write_scope(rec, template, columns, gutter, "nextPage", skip_start=True)
        assignment.append(rec)
    if assignment:
        kind = journal_section.find(qn("w:type"))
        if kind is None:
            kind = element("w:type")
            journal_section.insert_element_before(kind, "w:pgSz", "w:pgMar", "w:cols")
        kind.set(qn("w:val"), "nextPage")
    return assignment


def _following_section(node, final_sec):
    for sibling in node.itersiblings():
        if (props := sibling.find(_SECTION_PATH, W)) is not None:
            return props
    return final_sec


def _use_as_final(body, final_sec, scoped_sec):
    marker = scoped_sec.getparent().getparent()
    for prop in list(final_sec):
        final_sec.remove(prop)
    final_sec.attrib.clear()
    final_sec.attrib.update(scoped_sec.attrib)
    final_sec.extend(scoped_sec)
    body.remove(marker)


def apply_scoped_pages(body, sections, final_sec):
    """Write standalone page scopes in document order and resume the outer flow."""
    pages = [rec for rec in sections if rec["role"] == "page" and rec["parent_index"] is None]
    for rec in pages:
        start, end = rec["start_node"], rec["end_node"]
        template = _following_section(end, final_sec)
        before = False
        for node in start.itersiblings(preceding=True):
            if node.find(_SECTION_PATH, W) is not None:
                break
            if node.tag in _FLOW_NODES:
                before = True
                break
        if before:
            cols = template.find(qn("w:cols"))
            count = int(cols.get(qn("w:num"), "1")) if cols is not None else 1
            entry = Section(template, None).start_type
            break_type = "continuous" if entry == WD_SECTION_START.CONTINUOUS else "nextPage"
            _make_section_break(start, template, count, break_type)
        scoped_template, columns, gutter = _scope_geometry(rec, template)
        _write_scope(rec, scoped_template, columns, gutter, "nextPage", skip_start=not before)
        last = rec["section_properties"][-1]
        marker = last.getparent().getparent()
        if any(node.tag in _FLOW_NODES for node in marker.itersiblings()):
            Section(_following_section(marker, final_sec), None).start_type = WD_SECTION_START.NEW_PAGE
        else:
            _use_as_final(body, final_sec, last)
            rec["section_properties"][-1] = final_sec


def apply_journal_pages(doc, assignment, semantic, journal_section, width_mm):
    """Apply the export template's page furniture to native Word sections."""
    for rec in assignment:
        section = Section(rec["section_properties"][0], doc.part)
        if rec["role"] == "front-page":
            continue
        section.left_margin = section.right_margin = Mm(25)
        section.top_margin = Mm(49 if rec["role"] == "cover-page" else 37)
        section.bottom_margin = Mm(25)
        if rec["role"] != "cover-page":
            continue
        for block in semantic["blocks"]:
            if block["role"] != "cover-date":
                continue
            date = next((p for p in block["members"] if p in rec["members"]), None)
            if date is None:
                continue
            section.bottom_margin = Mm(48)
            section.footer_distance = Mm(39)
            footer = section.footer
            footer.is_linked_to_previous = False
            placeholder = footer.paragraphs[0]._p
            placeholder.addnext(date)
            footer._element.remove(placeholder)
            for run in date.iter(qn("w:r")):
                _set_run_font(run, size_pt=12)
    if len(assignment) > 1 and any(rec["role"] != "front-page" for rec in assignment):
        Section(assignment[-1]["section_properties"][-1], doc.part).footer.is_linked_to_previous = False

    metadata = semantic["journal"]
    section = next(s for s in doc.sections if s._sectPr is journal_section)
    if metadata is None:
        start = next((rec["page_start"] for rec in reversed(assignment) if "page_start" in rec), None)
        if start is not None:
            numbering = journal_section.find(qn("w:pgNumType"))
            if numbering is None:
                numbering = element("w:pgNumType")
                journal_section.insert_element_before(numbering, "w:cols", "w:titlePg")
            numbering.set(qn("w:start"), str(start))
        footer = section.footer
        footer.is_linked_to_previous = False
        paragraph = footer.paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.first_line_indent = Pt(0)
        paragraph._p.append(field(" PAGE ", 1 if start is None else start))
        return

    first = metadata["first_page"]
    journal_section.insert_element_before(
        element("w:pgNumType", start=first), "w:cols", "w:titlePg"
    )
    section.different_first_page_header_footer = True
    doc.settings.odd_and_even_pages_header_footer = True

    def header_paragraph(header, first_line=True, border=None):
        paragraph = header.paragraphs[0] if first_line else header.add_paragraph()
        fmt = paragraph.paragraph_format
        fmt.alignment = WD_ALIGN_PARAGRAPH.LEFT
        fmt.first_line_indent = fmt.left_indent = fmt.right_indent = Pt(0)
        fmt.space_before = fmt.space_after = Pt(0)
        fmt.line_spacing = 1.0
        fmt.tab_stops.clear_all()
        fmt.tab_stops.add_tab_stop(Mm(width_mm / 2), WD_TAB_ALIGNMENT.CENTER)
        fmt.tab_stops.add_tab_stop(Mm(width_mm), WD_TAB_ALIGNMENT.RIGHT)
        if border:
            rule = element("w:pBdr")
            rule.append(element("w:bottom", val=border, sz=4, space=3, color="000000"))
            paragraph._p.get_or_add_pPr().append(rule)
        return paragraph

    def label(paragraph, value, italic=False):
        run = paragraph.add_run(value)
        run.font.name = "Times New Roman"
        _set_run_font(run._r, east_asia="SimSun", size_pt=9, bold=italic, italic=italic)

    def page_field(paragraph, code, cached):
        fld = field(code, cached)
        if code.lstrip().startswith("PAGEREF "):
            fld.set(qn("w:dirty"), "true")
        _set_run_font(fld[0], east_asia="SimSun", size_pt=9)
        paragraph._p.append(fld)

    last = next(p for p in reversed(doc.paragraphs) if p.text.strip())
    bookmark = "tw_journal_end"
    bookmark_id = (
        max(
            (int(x.get(qn("w:id"))) for x in doc.element.body.xpath(".//w:bookmarkStart")),
            default=0,
        )
        + 1
    )
    last._p.append(element("w:bookmarkStart", id=bookmark_id, name=bookmark))
    last._p.append(element("w:bookmarkEnd", id=bookmark_id))
    for header in (section.first_page_header, section.header, section.even_page_header):
        header.is_linked_to_previous = False
    masthead = header_paragraph(section.first_page_header)
    label(
        masthead,
        f"{metadata['name']}  {metadata['year']}, Vol. {metadata['volume']}, No. {metadata['issue']}, {first}–",
    )
    page_field(masthead, f" PAGEREF {bookmark} ", first)
    label(masthead, "\t\t" + metadata["doi"])
    line = header_paragraph(section.first_page_header, first_line=False, border="double")
    label(line, metadata["english"], italic=True)
    label(line, "\t\t" + metadata["cstr"])
    even = header_paragraph(section.even_page_header, border="single")
    page_field(even, " PAGE ", first)
    label(even, f"\t{metadata['name']}\t第 {metadata['volume']} 卷")
    odd = header_paragraph(section.header, border="single")
    label(odd, f"第 {metadata['issue']} 期\t{metadata['running']}\t")
    page_field(odd, " PAGE ", first)

    for footer in (section.footer, section.even_page_footer, section.first_page_footer):
        footer.is_linked_to_previous = False
    page_number = section.first_page_footer.paragraphs[0]
    page_number.alignment = WD_ALIGN_PARAGRAPH.CENTER
    page_number.paragraph_format.first_line_indent = Pt(0)
    page_field(page_number, " PAGE ", first)


def apply_single_sections(body, sections, final_sec, columns, initial_break_node=None):
    """Turn single-page/single-section markers into native Word 1-column sections."""
    if not sections:
        return
    body_children = list(body)
    init_idx = (
        body_children.index(initial_break_node)
        if initial_break_node is not None and initial_break_node in body_children
        else -1
    )

    for rec in sections:
        start = rec["start_node"]
        end = rec["end_node"]
        mode = rec["mode"]
        break_type = "nextPage" if mode == "page" else "continuous"
        children = list(body)
        s_idx = children.index(start)
        e_idx = children.index(end)

        if rec["role"] == "columns":
            sec_cols = rec.get("columns", 2)
            sec_gutter = rec.get("gutter_mm", 7.0)
            has_before = any(c.tag in (qn("w:p"), qn("w:tbl")) for c in children[:s_idx])
            tail = [c for c in children[e_idx + 1 :] if c.tag in (qn("w:p"), qn("w:tbl"))]
            if has_before:
                _make_section_break(start, final_sec, columns, "continuous")
            if rec["children"]:
                _write_scope(rec, final_sec, sec_cols, sec_gutter, "continuous", skip_start=not has_before)
                if not tail:
                    _use_as_final(body, final_sec, rec["section_properties"][-1])
                    rec["section_properties"][-1] = final_sec
                continue
            if not has_before:
                start.getparent().remove(start)
            if not tail:
                end.getparent().remove(end)
                cols = final_sec.find(qn("w:cols"))
                if cols is None:
                    cols = element("w:cols")
                    final_sec.append(cols)
                cols.set(qn("w:num"), str(sec_cols))
                cols.set(qn("w:space"), str(round(sec_gutter * 1440 / 25.4)))
                kind = final_sec.find(qn("w:type"))
                if kind is None:
                    kind = element("w:type")
                    final_sec.insert(0, kind)
                kind.set(qn("w:val"), "continuous")
            else:
                _make_section_break(end, final_sec, sec_cols, "continuous", gutter_mm=sec_gutter)
            continue

        if rec["children"]:
            has_before = any(c.tag in _FLOW_NODES for c in children[:s_idx])
            if has_before:
                _make_section_break(start, final_sec, columns, "continuous")
            _write_scope(rec, final_sec, 1, None, break_type, skip_start=not has_before)
            continue

        # Already inside the leading 1-column front section, or single-column document.
        if columns == 1 or (init_idx != -1 and e_idx < children.index(initial_break_node)):
            has_before = any(c.tag in (qn("w:p"), qn("w:tbl")) for c in children[:s_idx])
            if mode == "page" and has_before:
                _make_page_break_paragraph(start)
            else:
                start.getparent().remove(start)
            end.getparent().remove(end)
            continue

        # Check whether this single-column section is at the very end of the document.
        tail = [c for c in children[e_idx + 1 :] if c.tag in (qn("w:p"), qn("w:tbl"))]
        if not tail:
            # Close the preceding multi-column section right before this block.
            _make_section_break(start, final_sec, columns, "continuous")
            end.getparent().remove(end)
            cols = final_sec.find(qn("w:cols"))
            if cols is None:
                cols = element("w:cols")
                final_sec.append(cols)
            cols.set(qn("w:num"), "1")
            kind = final_sec.find(qn("w:type"))
            if kind is None:
                kind = element("w:type")
                final_sec.insert(0, kind)
            kind.set(qn("w:val"), break_type)
        else:
            # Middle single-column section: close preceding multi-column, then close 1-col.
            _make_section_break(start, final_sec, columns, "continuous")
            _make_section_break(end, final_sec, 1, break_type)


def insert_full_width_sections(records, final_section, columns, placement, section_sizes, issues):
    for record in records:
        local = section_sizes.get(record["start_node"])
        span = record["wide"] and columns > 1 and local is None
        if record["wide"] and local and local[2] > 1:
            issues.append(dict(
                feature="figure-span", reason="A parent-width figure was fitted to its scoped column."
            ))
        for key, section_columns in [("start_node", columns), ("end_node", 1)]:
            marker = record[key]
            if not span:
                marker.getparent().remove(marker)
                continue
            break_type = "nextPage" if key == "end_node" and placement == "page" else "continuous"
            _make_section_break(marker, final_section, section_columns, break_type)


def configure_sections(
    doc,
    body,
    width_mm,
    height_mm,
    margins,
    column_count,
    gutter_mm,
    xlxb,
    custom_margin,
    general,
    has_explicit_front,
    single_sec_nodes,
    wide_nodes,
    has_body_columns=False,
):
    # A continuous section makes only the title and abstract span the whole page.
    sect = doc.sections[0]
    sect.page_width = Mm(width_mm)
    sect.page_height = Mm(height_mm)
    sect.orientation = WD_ORIENT.LANDSCAPE if width_mm > height_mm else WD_ORIENT.PORTRAIT
    for edge, value in margins.items():
        setattr(sect, edge + "_margin", Mm(value))
    sect.header_distance = Mm(7)
    sect.footer_distance = Mm(8)
    if xlxb and not custom_margin:
        sect.top_margin = Mm(29)
        sect.bottom_margin = Mm(25)
        sect.header_distance = Mm(20)
        sect.footer_distance = Mm(20)
    final_sec = body.find(qn("w:sectPr"))
    first_sec = copy.deepcopy(final_sec)
    cols = first_sec.find(qn("w:cols"))
    if cols is None:
        cols = el("w:cols")
        first_sec.append(cols)
    cols.set(qn("w:num"), "1")
    first_heading = next(
        (p for p in doc.paragraphs if p.style.name == "Heading 1" and p._p not in single_sec_nodes),
        None,
    )
    initial_break_node = None
    if (
        column_count > 1
        and first_heading is not None
        and (not general or has_explicit_front or has_body_columns)
    ):
        breakp = el("w:p")
        breakpr = el("w:pPr")
        if xlxb:
            breakpr.append(el("w:spacing", before=0, after=0, line=20, lineRule="exact"))
        breakpr.append(first_sec)
        breakp.append(breakpr)
        first_heading._p.addprevious(breakp)
        initial_break_node = breakp
        # Tables inside the leading 1-column front section should span full page width.
        body_list = list(body)
        init_pos = body_list.index(initial_break_node)
        for node in body_list[:init_pos]:
            if node.tag == qn("w:tbl"):
                wide_nodes.add(node)
    cols = final_sec.find(qn("w:cols"))
    if cols is None:
        cols = el("w:cols")
        final_sec.append(cols)
    cols.set(qn("w:num"), str(column_count))
    cols.set(qn("w:space"), str(round(gutter_mm * 1440 / 25.4)))
    typ = final_sec.find(qn("w:type"))
    if typ is None:
        typ = el("w:type", val="continuous")
        final_sec.insert(0, typ)
    else:
        typ.set(qn("w:val"), "continuous")
    return first_sec, final_sec, initial_break_node


def _fill_running_pages(section, running_text, page_number, restart=None):
    for slot, text in running_text.items():
        paragraph = getattr(section, slot).paragraphs[0]
        paragraph.paragraph_format.first_line_indent = Pt(0)
        paragraph.add_run(text)
    if restart is not None:
        section._sectPr.insert_element_before(el("w:pgNumType", start=restart), "w:cols")
    if page_number:
        target = section.header if page_number["side"] == "top" else section.footer
        paragraph = target.paragraphs[0]
        paragraph.alignment = {
            "left": WD_ALIGN_PARAGRAPH.LEFT,
            "center": WD_ALIGN_PARAGRAPH.CENTER,
            "right": WD_ALIGN_PARAGRAPH.RIGHT,
        }[page_number["align"]]
        paragraph.paragraph_format.first_line_indent = Pt(0)
        paragraph._p.append(field(" PAGE ", restart or page_number["start"]))


def _scope_running_pages(doc, owners, layout):
    previous = object()
    source_page = 1
    number_offset = 0
    for section in doc.sections:
        ident = owners.get(section._sectPr)
        if ident == previous:
            continue
        scope = layout["page_scopes"].get(ident, layout)
        running_text = scope["running_text"]
        number = scope["page_number"]
        restart = None
        if ident is not None:
            source_page = scope["source_pages"][0]
        logical_start = scope.get("page_counter_start", number["start"] if number else None)
        if logical_start is not None:
            offset = logical_start - (source_page if ident is not None else 1)
            if offset != number_offset:
                restart = source_page + offset
                number_offset = offset
        # A new page scope owns both slots. A blank slot also severs inheritance.
        section.header.is_linked_to_previous = section.footer.is_linked_to_previous = False
        _fill_running_pages(section, running_text, number, restart)
        if ident is not None:
            source_page = scope["source_pages"][-1] + 1
        previous = ident


def apply_page_furniture(doc, assignment, semantic, journal_section, full_mm, layout, general):
    scopes = layout["page_scopes"]
    if assignment or semantic["journal"] or not general:
        for ident, scope in scopes.items():
            if scope["running_text"] or scope["page_number"]:
                layout["issues"].append(dict(
                    feature="page-furniture", page=ident,
                    reason="Section-specific running text and page numbering were not transferred under this template.",
                ))
    if assignment or semantic["journal"]:
        apply_journal_pages(doc, assignment, semantic, journal_section, full_mm)
        return
    number, text = layout["page_number"], layout.get("running_text", {})
    if scopes and general:
        if number or text or any(
            s["running_text"] or s["page_number"]
            or s.get("page_counter_start", s["source_pages"][0]) != s["source_pages"][0]
            for s in scopes.values()
        ):
            owners = {
                props: rec["page_id"]
                for rec in semantic["sections"]
                if rec.get("page_id") in scopes
                for props in rec["section_properties"]
            }
            _scope_running_pages(doc, owners, layout)
    elif number or text:
        first = doc.sections[0]
        if number and number["start"] != 1:
            # A continuous first section does not restart page numbers in Writer.
            first.start_type = WD_SECTION_START.NEW_PAGE
        _fill_running_pages(first, text, number, number["start"] if number else None)
    elif not general:
        footer = doc.sections[-1].footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        footer.paragraph_format.first_line_indent = Pt(0)
        footer._p.append(field(" PAGE ", "1"))
