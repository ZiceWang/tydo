"""Resolve the Word profile and build the HTML bridge."""

from ._drawings import DRAWING_ELEMENTS
from ._layout import describe_page_layout
from ._source import inspect_paged_layout, recover_html_layout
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
    if general:
        samples, error = inspect_paged_layout(source, cfg.root, cfg.typst_input, typst=cfg.typst)
        layout = describe_page_layout(samples, error)
        source_columns = layout["page_setup"].get("columns", 1)
        tree, recovered, replay_issue = recover_html_layout(
            tree,
            typst_diagnostics,
            source,
            cfg.root,
            cfg.typst_input,
            temporary / "layout.html",
            cfg.columns or source_columns,
            typst=cfg.typst,
            include_fonts=True,
        )
        if replay_issue:
            layout["issues"].append(dict(feature="html-layout", reason=replay_issue))
        if layout["source"] == "typst-paged" and not layout["issues"]:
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
        if any(item["message"].split(" ", 1)[0] in DRAWING_ELEMENTS for item in typst_diagnostics):
            tree, recovered, replay_issue = recover_html_layout(
                tree,
                typst_diagnostics,
                source,
                cfg.root,
                cfg.typst_input,
                temporary / "layout.html",
                cfg.columns or 2,
                typst=cfg.typst,
            )
            if replay_issue:
                layout["issues"].append(dict(feature="html-layout", reason=replay_issue))
    layout.update(
        profile=cfg.style,
        recovered_page_breaks=recovered["page"],
        recovered_column_breaks=recovered["column"],
        recovered_grids=recovered["grid"],
        recovered_alignments=recovered["alignment"],
        recovered_drawings=recovered["drawing"],
        recovered_columns=bool(recovered.get("columns_spec")),
        pagination="Word reflows text; Typst line breaks and automatic page placement are not copied.",
    )
    if general:
        layout["not_transferred"] = [
            "Per-glyph font fallback and shaping, special text fills, and exact paragraph line metrics.",
            "Automatic line wrapping, page boundaries, column balancing, and float positions.",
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

    setup = layout["page_setup"]
    to_mm = 25.4 / 72
    width_mm = setup["width"] * to_mm if setup else 210
    height_mm = setup["height"] * to_mm if setup else 297
    if custom_margin:
        margins = dict.fromkeys(("left", "right", "top", "bottom"), cfg.margin_mm)
    elif setup:
        margins = {edge: value * to_mm for edge, value in setup["margins"].items()}
    elif xlxb:
        margins = dict(left=20, right=20, top=29, bottom=25)
    else:
        margins = dict.fromkeys(("left", "right", "top", "bottom"), 25 if general else 18)
    if cfg.columns is None:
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
        rec_cols, rec_gutter = cols_spec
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
    return tree, layout, full_mm, column_mm
