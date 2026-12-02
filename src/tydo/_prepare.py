"""Resolve the Word profile and build the HTML bridge."""

from ._drawings import DRAWING_ELEMENTS
from ._html import insert_page_range_edges
from ._layout import (
    describe_page_layout,
    describe_page_scopes,
    describe_set_page_ranges,
    paged_style_runs,
    recover_paged_breaks,
)
from ._source import has_native_pages, inspect_paged_layout, recover_html_layout
from .model import ConfigurationError


def resolve_layout(source, cfg, source_info, tree, typst_diagnostics, temporary):
    requested_style = cfg.style
    custom_margin = cfg.margin_mm is not None
    if cfg.style == "auto":
        declared = source_info["profiles"]
        if any(s not in ("general", "ieee", "xlxb") for s in declared) or len(set(declared)) > 1:
            raise ConfigurationError("Invalid or conflicting <tw-docx-profile> metadata")
        cfg.style = (
            declared[0]
            if declared
            else ("xlxb" if tree.xpath("//*[@data-tw-journal]") else "general")
        )
    xlxb = cfg.style == "xlxb"
    general = cfg.style == "general"
    automatic_page_ranges = False
    if general:
        native_pages = has_native_pages(typst_diagnostics)
        samples, error = inspect_paged_layout(
            source, cfg.root, cfg.typst_input, typst=cfg.typst, native_pages=native_pages
        )
        explicit_sections = tree.xpath('//*[@data-tw="page" or @data-tw="front-page" or '
                                       '@data-tw="cover-page" or @data-tw="contributions-page" or '
                                       '@data-tw="single-page" or @data-tw="single-section"]')
        runs = paged_style_runs(samples) if not (native_pages or explicit_sections) else []
        has_page_rules = any(
            d["message"] == "page set rule was ignored during HTML export" for d in typst_diagnostics
        )
        use_page_states = len(runs) > 1 and has_page_rules
        breaks = []
        break_issue = None
        if runs and any(sample.get("physical", 0) > 1 for _, group in runs for sample in group):
            traced, trace_error = inspect_paged_layout(
                source, cfg.root, cfg.typst_input, typst=cfg.typst, trace_breaks=True
            )
            if [item for item in traced if item.get("kind") != "break"] == samples:
                breaks = traced
            elif has_page_rules:
                reason = trace_error or "Tracing page breaks changed Typst's sampled pagination."
                break_issue = dict(feature="page-break-boundary", reason=reason)
        tree, recovered, replay_issue = recover_html_layout(
            tree,
            typst_diagnostics,
            source,
            cfg.root,
            cfg.typst_input,
            temporary / "layout.html",
            typst=cfg.typst,
            include_fonts=True,
            native_pages=native_pages,
            page_states=use_page_states,
        )
        layout, page_scopes, page_issues = describe_page_scopes(tree, samples, error)
        if break_issue:
            page_issues.append(break_issue)
        if breaks:
            count, issues = recover_paged_breaks(
                tree, breaks, has_page_rules=has_page_rules, exported_breaks=recovered["page"]
            )
            recovered["page"] += count
            page_issues.extend(issues)
        if use_page_states:
            scopes, bounds, problem = describe_set_page_ranges(tree, runs)
            if problem:
                page_issues.append(dict(feature="set-page-boundary", reason=problem))
            else:
                layout = describe_page_layout(runs[0][1], None)
                layout.update(page_number=None, running_text={})
                page_scopes = scopes
                insert_page_range_edges(tree, bounds)
                automatic_page_ranges = True
        if replay_issue:
            layout["issues"].append(dict(feature="html-layout", reason=replay_issue))
        if automatic_page_ranges or (
            layout["source"] == "typst-paged" and not layout["issues"] and not page_issues
            and all(not scope["issues"] for scope in page_scopes.values())
        ):
            for diagnostic in typst_diagnostics:
                if diagnostic["message"] == "page set rule was ignored during HTML export":
                    diagnostic["status"] = "mapped"
    else:
        layout = dict(
            source="declared-template" if requested_style == "auto" else "style-override",
            page_setup={},
            page_number=None,
            issues=[],
        )
        recovered = dict(page=0, column=0, grid=0, alignment=0, drawing=0)
        page_scopes, page_issues = {}, []
        if tree.xpath('//*[@data-tw-page-id]'):
            samples, error = inspect_paged_layout(source, cfg.root, cfg.typst_input, typst=cfg.typst)
            _, page_scopes, page_issues = describe_page_scopes(tree, samples, error)
        if any(item["message"].split(" ", 1)[0] in DRAWING_ELEMENTS for item in typst_diagnostics):
            tree, recovered, replay_issue = recover_html_layout(
                tree,
                typst_diagnostics,
                source,
                cfg.root,
                cfg.typst_input,
                temporary / "layout.html",
                typst=cfg.typst,
            )
            if replay_issue:
                layout["issues"].append(dict(feature="html-layout", reason=replay_issue))
    layout["issues"].extend(page_issues)
    for ident, scope in page_scopes.items():
        layout["issues"].extend(dict(issue, page=ident) for issue in scope["issues"])
    layout.update(
        profile=cfg.style,
        recovered_page_breaks=recovered["page"],
        recovered_column_breaks=recovered["column"],
        recovered_grids=recovered["grid"],
        recovered_alignments=recovered["alignment"],
        recovered_drawings=recovered["drawing"],
        recovered_columns=bool(recovered.get("columns_blocks")),
        recovered_flow_layout=recovered.get("flow_layout", {}),
        page_scopes=page_scopes,
        pagination="Word reflows text; Typst line breaks and automatic page placement are not copied.",
    )
    if general:
        layout["not_transferred"] = [
            "Per-glyph font fallback and shaping, special text fills, and exact paragraph line metrics.",
            "Automatic line wrapping, page boundaries, column balancing, and float positions.",
            "Breaks emitted only by the paged target without a corresponding HTML flow boundary.",
        ]
        layout["approximations"] = []
        if layout["page_number"] is not None:
            layout["approximations"].append(
                "Vertical placement of the native Word page-number field."
            )
        if layout["running_text"]:
            layout["approximations"].append(
                "Plain headers and footers use the Word paragraph style and placement."
            )
        if recovered["grid"]:
            layout["approximations"].append(
                "Grids use Word tables with evaluated fixed, percentage, and fractional tracks. "
                "Auto tracks are estimated. Grid gaps, exact row sizes, and complex cell decoration may differ."
            )
    if recovered["drawing"]:
        layout.setdefault("approximations", []).append(
            "Typst drawings are vector pictures with PNG fallbacks; their contents are not Word shapes."
        )
    for feature, count in layout["recovered_flow_layout"].items():
        reason = {
            "stack": "Kept the children as editable blocks in source order. Direction and spacing may differ.",
            "place": "Kept the anchored content in the editable flow. Coordinates and layering were lost.",
        }[feature]
        layout["issues"].append(dict(feature=feature, reason=reason, count=count))

    setup = layout["page_setup"]
    to_mm = 25.4 / 72
    width_mm = setup["width"] * to_mm if setup else 210
    height_mm = setup["height"] * to_mm if setup else 297
    if custom_margin:
        margins = dict.fromkeys(("left", "right", "top", "bottom"), cfg.margin_mm)
        for scope in page_scopes.values():
            section = scope["page_setup"]
            pt = cfg.margin_mm / to_mm
            if 2 * pt >= min(section["width"], section["height"]):
                raise ConfigurationError("--margin-mm leaves no positive text area on a source section")
            section["margins"] = dict.fromkeys(margins, pt)
    elif setup:
        margins = {edge: value * to_mm for edge, value in setup["margins"].items()}
    elif xlxb:
        margins = dict(left=20, right=20, top=29, bottom=25)
    else:
        margins = dict.fromkeys(("left", "right", "top", "bottom"), 25 if general else 18)
    if automatic_page_ranges and (cfg.columns is not None or cfg.gutter_mm is not None):
        for scope in page_scopes.values():
            section = scope["page_setup"]
            count = cfg.columns if cfg.columns is not None else section["columns"]
            width = section["width"] - section["margins"]["left"] - section["margins"]["right"]
            gutter = section["gutter"] if section["columns"] > 1 else 7 / to_mm
            if cfg.gutter_mm is not None:
                gutter = cfg.gutter_mm / to_mm
            if count > 1 and not 0 <= gutter * (count - 1) < width:
                raise ConfigurationError("--gutter-mm is outside the usable width of a source section")
            section.update(columns=count, gutter=gutter if count > 1 else 0)
    if cfg.columns is None:
        if (
            general
            and setup.get("columns", 1) == 1
            and not recovered.get("columns_blocks")
            and (body_cols := layout.get("body_columns"))
        ):
            cfg.columns = body_cols["columns"]
            if cfg.gutter_mm is None:
                cfg.gutter_mm = body_cols["gutter"] * to_mm
        else:
            cfg.columns = setup.get("columns", 1 if general else 2)
    if cfg.gutter_mm is None:
        if setup.get("columns", 1) > 1:
            cfg.gutter_mm = setup["gutter"] * to_mm
        else:
            cfg.gutter_mm = 21.6 * to_mm if xlxb else 7
    full_mm = width_mm - margins["left"] - margins["right"]
    if full_mm <= 0 or margins["top"] + margins["bottom"] >= height_mm:
        raise ConfigurationError("Margins leave no positive text area on the source page")
    if cfg.columns > 1 and not 0 <= cfg.gutter_mm * (cfg.columns - 1) < full_mm:
        raise ConfigurationError("--gutter-mm is outside the usable page width")
    column_mm = (full_mm - cfg.gutter_mm * (cfg.columns - 1)) / cfg.columns
    if cfg.columns == 1 and (cols_spec := recovered.get("columns_spec")):
        rec_cols, rec_gutter, ratio = cols_spec
        rec_gutter += full_mm * ratio
        if rec_cols > 1 and 0 <= rec_gutter * (rec_cols - 1) < full_mm:
            column_mm = (full_mm - rec_gutter * (rec_cols - 1)) / rec_cols
    layout["applied_mm"] = dict(
        width=width_mm,
        height=height_mm,
        margins=margins,
        columns=cfg.columns,
        gutter=cfg.gutter_mm if cfg.columns > 1 else 0,
    )
    for diagnostic in typst_diagnostics:
        diagnostic.setdefault("status", "unmapped")
    page_columns = cfg.columns
    for mark in tree.xpath('//*[@data-tw-typst-column-break or @data-tydo-page-edge]'):
        if edge := mark.get("data-tydo-page-edge"):
            scope = page_scopes[mark.get("data-tydo-page-id")]
            page_columns = scope["page_setup"]["columns"] if edge == "start" else cfg.columns
            continue
        column_count = page_columns
        for owner in mark.iterancestors("div"):
            role = owner.get("data-tw")
            if role == "columns":
                column_count = int(owner.get("data-tw-columns", "2"))
            elif role in ("page", "front-page"):
                scope = page_scopes.get(owner.get("data-tw-page-id"))
                column_count = scope["page_setup"]["columns"] if scope else 1
            elif role in ("single-page", "single-section", "cover-page", "contributions-page"):
                column_count = 1
            else:
                continue
            break
        if column_count == 1:
            mark.set("data-tw", "page-break")
        del mark.attrib["data-tw-typst-column-break"]
    return tree, layout, full_mm, column_mm
