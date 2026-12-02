"""Public conversion API and the ordered transformation pipeline."""

import json
import os
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from docx import Document
from docx.document import Document as WordDocument
from lxml import html

from . import _equations, _figures, _html, _sections, _styles
from ._fonts import apply_font_styles, prepare_font_styles
from ._media import prepare_picture_media
from ._package import build_report, save_stable_docx
from ._prepare import resolve_layout
from ._semantic import apply_semantic_blocks
from ._source import compile_html, inspect_source
from ._svg_html import image_widths, parse_typst_html
from ._tables import collect_table_options, format_tables
from ._toolchain import resolve_tool
from .model import (
    ConfigurationError,
    ConversionError,
    ConversionOptions,
    ConversionResult,
    StrictConversionError,
)


@dataclass
class PreparedDocument:
    doc: WordDocument
    layout: dict[str, Any]
    full_mm: float
    column_mm: float
    figures: list[dict[str, Any]]
    semantic: dict[str, Any]
    source_info: dict[str, Any]
    picture_widths: dict[str, list[str | None]]
    font_audit: dict[str, Any]
    numbering: dict
    equation_markers: dict
    equation_parens: dict
    static_equations: dict
    warnings: list[str]
    typst_diagnostics: list[dict[str, Any]]
    pandoc_warnings: list[str]
    media: dict[str, Any]


def _prepare(source: Path, cfg: ConversionOptions, directory: Path) -> PreparedDocument:
    raw = directory / "source.html"
    command = [cfg.typst, "compile", "--features", "html", str(source), str(raw)]
    if cfg.root:
        command += ["--root", str(cfg.root)]
    for item in cfg.typst_input:
        command += ["--input", item]
    typst_diagnostics = compile_html(command)
    source_info = inspect_source(source, cfg.root, cfg.typst_input, typst=cfg.typst)
    tree = parse_typst_html(raw.read_bytes())
    tree, layout, full_mm, column_mm = resolve_layout(
        source, cfg, source_info, tree, typst_diagnostics, directory
    )
    recovered_layout = list(layout["recovered_flow_layout"])
    if layout["recovered_columns"]:
        recovered_layout.append("columns")
    if recovered_layout:
        source_info = inspect_source(
            source, cfg.root, cfg.typst_input, typst=cfg.typst, recovered_layout=recovered_layout
        )

    warnings = []
    font_audit = prepare_font_styles(tree)
    font_audit["enabled"] = cfg.style == "general"
    for fill, count in sorted(font_audit["unsupported_fills"].items()):
        warnings.append(f"Unsupported Typst text fill ({fill}) in {count} span(s).")
    _html.prepare_standard_blocks(tree, cfg.style == "general")
    _html.prepare_footnotes(tree)
    semantic = _html.prepare_semantic_blocks(tree)
    for section in semantic["sections"]:
        if scope := layout["page_scopes"].get(section.get("page_id")):
            section["page_setup"] = scope["page_setup"]
    figures = _figures.prepare_figures(
        tree, source_info["figures"], warnings, source_info["captions"]
    )
    numbering, markers, parens, static = _equations.prepare_equations(
        tree, source_info["equations"], warnings
    )
    _html.normalize_bookmarks(tree)
    picture_widths = image_widths(tree)
    clean = directory / "normalized.html"
    clean.write_bytes(html.tostring(tree, encoding="utf-8", method="html"))
    intermediate = directory / "pandoc.docx"
    env = os.environ.copy()
    env.setdefault("SOURCE_DATE_EPOCH", "0")
    resource_paths = dict.fromkeys(str(path) for path in (source.parent, cfg.root) if path)
    pandoc = subprocess.run(
        [
            cfg.pandoc,
            str(clean),
            "-f",
            "html",
            "-t",
            "docx",
            "--resource-path",
            os.pathsep.join(resource_paths),
            "-o",
            str(intermediate),
        ],
        capture_output=True,
        encoding="utf-8",
        env=env,
    )
    if pandoc.returncode:
        raise ConversionError(f"Pandoc DOCX export failed:\n{pandoc.stderr.strip()}")
    pandoc_warnings = [
        line.removeprefix("[WARNING] ").strip()
        for line in pandoc.stderr.splitlines()
        if line.startswith("[WARNING]")
    ]
    doc = Document(intermediate)
    media = prepare_picture_media(doc, directory / "vector-fallbacks", cfg.typst, pandoc_warnings)
    # Pandoc prefixes bookmark names with an underscore in its DOCX writer.
    return PreparedDocument(
        doc,
        layout,
        full_mm,
        column_mm,
        figures,
        semantic,
        source_info,
        picture_widths,
        font_audit,
        {"_" + key: value for key, value in numbering.items()},
        markers,
        {"_" + key: value for key, value in parens.items()},
        {"_" + key: value for key, value in static.items()},
        warnings,
        typst_diagnostics,
        pandoc_warnings,
        media,
    )


def _finish(source, cfg, prepared, output, report_path, custom_margin):
    doc = prepared.doc
    body = doc.element.body
    layout = prepared.layout
    semantic = prepared.semantic
    source_front_pages = sum(rec["role"] == "front-page" for rec in semantic["sections"])
    figures = prepared.figures
    full_mm, column_mm = prepared.full_mm, prepared.column_mm
    general, xlxb = cfg.style == "general", cfg.style == "xlxb"
    heading_config, heading_spacing = _styles.configure_styles(
        doc, xlxb, general, layout.get("paragraph")
    )
    math_paragraphs = _equations.locate_equations(body, prepared.equation_markers)
    wide_nodes = _figures.figure_members(body, figures)
    _sections.collect_single_sections(body, semantic["sections"], wide_nodes)
    geometry = layout["applied_mm"]
    margins = geometry["margins"]
    usable_height = geometry["height"] - margins["top"] - margins["bottom"]
    section_sizes = _sections.section_content_sizes(
        semantic["sections"], full_mm, usable_height, layout["issues"]
    )
    single_nodes = {node for section in semantic["sections"] for node in section["members"]}
    assignment_roles = {
        node: section["role"]
        for section in semantic["sections"]
        if section["role"] in ("cover-page", "contributions-page")
        for node in section["members"]
    }
    _styles.format_headings(doc, heading_config, heading_spacing, general, xlxb)
    has_explicit_front = apply_semantic_blocks(body, semantic, cfg.style)
    front = _styles.format_front(doc, has_explicit_front, general, source_front=bool(source_front_pages))
    first_section, final_section, initial_break = _sections.configure_sections(
        doc,
        body,
        geometry["width"],
        geometry["height"],
        margins,
        cfg.columns,
        cfg.gutter_mm,
        xlxb,
        custom_margin,
        general,
        has_explicit_front,
        single_nodes,
        wide_nodes,
        has_body_columns=bool(layout.get("body_columns")) and not layout["recovered_columns"],
    )
    equation_tables, equation_refs = _equations.restore_equations(
        doc,
        body,
        prepared.numbering,
        prepared.static_equations,
        prepared.equation_parens,
        math_paragraphs,
        wide_nodes,
        full_mm,
        column_mm,
        section_sizes,
    )
    caption_refs = _figures.restore_captions(body, figures)
    table_count = format_tables(
        doc,
        equation_tables,
        wide_nodes,
        assignment_roles,
        full_mm,
        column_mm,
        general,
        xlxb,
        prepared.warnings,
        collect_table_options(semantic["blocks"]),
        section_sizes,
    )
    _figures.fit_pictures(
        doc,
        wide_nodes,
        column_mm,
        full_mm,
        max(1, usable_height - 25),
        prepared.picture_widths,
        prepared.warnings,
        section_sizes,
    )
    figure_nodes = _figures.group_figures(doc, figures, xlxb)
    _styles.format_body(doc, single_nodes, figure_nodes, general, xlxb)
    _sections.insert_full_width_sections(
        figures, final_section, cfg.columns, cfg.wide_placement, section_sizes, layout["issues"]
    )
    journal_section = first_section if initial_break is not None else final_section
    assignment = _sections.apply_assignment_pages(body, semantic["sections"], journal_section)
    _sections.apply_single_sections(
        body,
        [s for s in semantic["sections"] if s["parent_index"] is None and s["role"] != "page" and s not in assignment],
        final_section,
        cfg.columns,
        initial_break,
    )
    _sections.apply_scoped_pages(body, semantic["sections"], final_section)
    _equations.configure_math_font(body)
    _styles.disable_grid_snapping(body)
    _sections.apply_page_furniture(
        doc,
        assignment,
        semantic,
        journal_section,
        full_mm,
        layout,
        general,
    )
    _styles.configure_word_defaults(doc, body)
    apply_font_styles(doc, prepared.font_audit)
    metadata = next(iter(prepared.source_info["document"]), {})
    doc.core_properties.title = metadata.get("title") or (front[0].text if front else source.stem)
    authors = metadata.get("author") or []
    doc.core_properties.author = "; ".join(authors) if isinstance(authors, list) else str(authors)

    audit = build_report(
        doc,
        output,
        figures,
        prepared.numbering,
        prepared.warnings,
        caption_refs,
        typst_diagnostics=prepared.typst_diagnostics,
        pandoc_warnings=prepared.pandoc_warnings,
        static_equations=len(prepared.static_equations),
    )
    audit["layout"] = layout
    audit["front_pages"] = source_front_pages
    audit["first_body_section"] = (
        list(body.xpath(".//w:sectPr")).index(assignment[-1]["section_properties"][-1]) + 2
        if assignment else 1
    )
    audit["media"] = prepared.media
    audit["fonts"] = prepared.font_audit
    unmapped = [item for item in prepared.typst_diagnostics if item["status"] == "unmapped"]
    losses = [
        *(
            f"{item.get('file', 'Typst')}:{item.get('line', '?')}: {item['message']}"
            for item in unmapped
        ),
        *(f"{item['feature']}: {item['reason']}" for item in layout["issues"]),
        *prepared.pandoc_warnings,
        *prepared.warnings,
    ]
    if cfg.strict and losses:
        raise StrictConversionError(audit, losses)
    output.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    save_stable_docx(doc, output)
    report_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = dict(
        output=str(output),
        report=str(report_path),
        display_equations=len(math_paragraphs),
        equation_REF_fields=equation_refs,
        data_tables=table_count,
        wide_figures=audit["wide_figures"],
        wide_tables=audit["wide_tables"],
        warnings=prepared.warnings,
        typst_warning_count=len(prepared.typst_diagnostics),
        typst_unmapped_count=len(unmapped),
        layout_issue_count=len(layout["issues"]),
    )
    return ConversionResult(output, report_path, audit, summary)


def convert(
    source: str | Path,
    output: str | Path | None = None,
    *,
    options: ConversionOptions | None = None,
) -> ConversionResult:
    """Convert a source project; return the output paths and the complete audit."""
    source = Path(source).resolve()
    if not source.is_file():
        raise ConfigurationError(f"Input not found: {source}")
    output = (
        Path(output).resolve()
        if output is not None
        else source.with_name(f"{source.stem}-editable.docx")
    )
    cfg = replace(options) if options else ConversionOptions()
    report_path = Path(cfg.report).resolve() if cfg.report else output.with_suffix(".audit.json")
    if len({source, output, report_path}) != 3:
        raise ConfigurationError("Input, output and audit must be distinct files.")
    if cfg.root:
        cfg.root = Path(cfg.root).resolve()
        if not source.is_relative_to(cfg.root):
            raise ConfigurationError("--root must contain the input file.")
    if cfg.margin_mm is not None and not 5 <= cfg.margin_mm <= 40:
        raise ConfigurationError("--margin-mm must be between 5 and 40.")
    if cfg.columns is not None and cfg.columns not in range(1, 5):
        raise ConfigurationError("--columns must be between 1 and 4.")
    if any(not item.partition("=")[0] or "=" not in item for item in cfg.typst_input):
        raise ConfigurationError("--typst-input expects KEY=VALUE.")
    cfg.typst = resolve_tool("typst", cfg.typst, (0, 15, 1))
    cfg.pandoc = resolve_tool("pandoc", cfg.pandoc, (3, 14, 0))
    custom_margin = cfg.margin_mm is not None
    try:
        with TemporaryDirectory(prefix="tydo-") as work:
            prepared = _prepare(source, cfg, Path(work))
        return _finish(source, cfg, prepared, output, report_path, custom_margin)
    except ValueError as exc:
        raise ConversionError(str(exc)) from exc
