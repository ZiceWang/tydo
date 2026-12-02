"""Native Word tables and column sizing."""

from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from docx.table import _Cell

from ._table_styles import style_cell, style_table
from ._xml import W as NS
from ._xml import element as el


def collect_table_options(blocks):
    """Associate evaluated table options with their native Word table."""
    tables = {}
    for block in blocks:
        if (
            "grid_tracks" not in block
            and "table_properties" not in block
            and "cell_alignments" not in block
        ):
            continue
        [table] = [node for node in block["members"] if node.tag == qn("w:tbl")]
        tables[table] = block
    return tables


def _resolve_grid_tracks(tracks, available_mm, warnings):
    points_per_mm = 72 / 25.4
    available = available_mm * points_per_mm
    widths = [
        ratio * available + points if kind == "relative" else points
        for kind, ratio, points in tracks
    ]
    fractions = [ratio if kind == "fraction" else 0 for kind, ratio, _ in tracks]
    total_fraction = sum(fractions)
    remaining = available - sum(widths)
    if remaining < -0.025 or (
        total_fraction and remaining < 0.05 * sum(bool(x) for x in fractions)
    ):
        fixed = all(kind == "relative" and ratio == 0 for kind, ratio, _ in tracks)
        warnings.append(
            "A fixed-width table was scaled to fit the available text width."
            if fixed
            else "A mixed-width grid was scaled to fit the available text width."
        )
        widths = [width if not fraction else 0.05 for width, fraction in zip(widths, fractions)]
        widths = [available * width / sum(widths) for width in widths]
    elif total_fraction:
        widths = [
            width + remaining * fraction / total_fraction
            for width, fraction in zip(widths, fractions)
        ]
    return [width / points_per_mm for width in widths]


def format_tables(
    doc,
    equation_tables,
    wide_nodes,
    assignment_roles,
    full_mm,
    column_mm,
    general,
    xlxb,
    warnings,
    table_options,
    section_sizes,
):
    # Native data tables, figure sizes and caption grouping.
    data_tables = 0
    for table in doc.tables:
        if table._tbl in equation_tables:
            continue
        data_tables += 1
        table.autofit = False
        table_width = full_mm if table._tbl in wide_nodes else column_mm
        if table._tbl in section_sizes:
            table_width = section_sizes[table._tbl][0]
        count = len(table.columns)
        if not count:
            continue
        rows = []
        for row in table.rows:
            column = row.grid_cols_before
            cells = []
            for tc in row._tr.tc_lst:
                cells.append((column, tc.grid_span, _Cell(tc, table)))
                column += tc.grid_span
            rows.append((row, cells))
        assignment_role = assignment_roles.get(table._tbl)
        pr = table._tbl.tblPr
        tw = pr.find(qn("w:tblW"))
        width_unit = tw.get(qn("w:type"))
        grid_widths = [col.width or 0 for col in table.columns]
        options = table_options.get(table._tbl, {})
        if assignment_role == "cover-page" and count == 2:
            table_width = 160 * 0.82
            widths = [table_width * ratio for ratio in (0.4, 0.6)]
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
        elif assignment_role == "contributions-page" and count == 3:
            table_width = 160
            widths = [table_width * w / 5.4 for w in (0.9, 1.3, 3.2)]
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
        elif tracks := options.get("grid_tracks"):
            if len(tracks) != count:
                raise ValueError("Word grid column count differs from the evaluated Typst tracks.")
            widths = _resolve_grid_tracks(tracks, table_width, warnings)
            table_width = sum(widths)
        elif not general and count in (2, 3) and table._tbl not in wide_nodes:
            base = [31, 27, 25.5] if count == 3 else [48, 35.5]
            widths = [w * table_width / 83.5 for w in base]
        elif general and width_unit == "pct" and all(grid_widths):
            preferred = int(tw.get(qn("w:w")))
            if 0 < preferred < 5000:
                table_width *= preferred / 5000
            total = sum(grid_widths)
            widths = [table_width * width / total for width in grid_widths]
        else:
            weights = [4] * count
            for _, cells in rows:
                for column, span, cell in cells:
                    if span == 1:
                        weights[column] = max(weights[column], min(18, len(cell.text)))
            widths = [table_width * w / sum(weights) for w in weights]
        for col, w in zip(table.columns, widths):
            col.width = Mm(w)
        tw.set(qn("w:w"), str(round(table_width * 1440 / 25.4)))
        tw.set(qn("w:type"), "dxa")
        properties = options.get("table_properties") if general else None
        if properties:
            style_table(table, properties, row_count=len(rows))
        if not general:
            for old_borders in list(pr.findall(qn("w:tblBorders"))):
                pr.remove(old_borders)
            borders = el("w:tblBorders")
            for edge in ["top", "left", "bottom", "right", "insideH", "insideV"]:
                borders.append(
                    el(
                        "w:" + edge,
                        val="single" if edge in ("top", "bottom") else "nil",
                        sz="6" if xlxb else "8",
                        color="000000",
                    )
                )
            pr.append(borders)
        header_indices = [
            i
            for i, (row, _) in enumerate(rows)
            if row._tr.find("w:trPr/w:tblHeader", NS) is not None
        ]
        if not header_indices and not general and rows:
            rows[0][0]._tr.get_or_add_trPr().append(el("w:tblHeader"))
            header_indices = [0]
        for i, (row, cells) in enumerate(rows):
            row_props = row._tr.get_or_add_trPr()
            if row_props.find(qn("w:cantSplit")) is None:
                row_props.append(el("w:cantSplit"))
            for j, span, cell in cells:
                cell.width = Mm(sum(widths[j : j + span]))
                if general:
                    if properties:
                        cell_align = options.get("cell_alignments", {}).get((i, j))
                        style_cell(
                            cell,
                            j,
                            properties,
                            header=i in header_indices,
                            cell_alignment=cell_align,
                            span=span,
                            row_index=i,
                            row_count=len(rows),
                            is_last_header=bool(header_indices) and i == header_indices[-1],
                        )
                    continue
                cell.vertical_alignment = 1
                cell_pr = cell._tc.get_or_add_tcPr()
                for old in list(cell_pr):
                    if old.tag in (qn("w:tcBorders"), qn("w:shd")):
                        cell_pr.remove(old)
                cell_pr.append(el("w:shd", val="clear", fill="FFFFFF"))
                if header_indices and i == header_indices[-1]:
                    header_borders = el("w:tcBorders")
                    header_borders.append(el("w:bottom", val="single", sz="4", color="000000"))
                    cell_pr.append(header_borders)
                for p in cell.paragraphs:
                    p.paragraph_format.first_line_indent = Pt(0)
                    p.paragraph_format.space_before = Pt(3)
                    p.paragraph_format.space_after = Pt(3)
                    p.paragraph_format.line_spacing = 1.0
                    # Keep each row intact, but allow long tables to continue on the next page.
                    if p.paragraph_format.keep_with_next is None:
                        p.paragraph_format.keep_with_next = False
                    align_left = (
                        j == 2
                        if assignment_role == "contributions-page"
                        else j == 0 and assignment_role is None
                    )
                    p.alignment = (
                        WD_ALIGN_PARAGRAPH.LEFT if align_left else WD_ALIGN_PARAGRAPH.CENTER
                    )
                    for r in p.runs:
                        r.font.size = Pt(9)
                        if i in header_indices and not xlxb and r.bold is None:
                            r.bold = True
    return data_tables
