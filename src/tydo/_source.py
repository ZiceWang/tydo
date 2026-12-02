"""Compile Typst and recover document information that HTML omits."""

import copy
import json
import re
import subprocess
from pathlib import Path

from lxml import html

from ._drawings import (
    DRAWING_ELEMENTS,
    DRAWING_XPATH,
    PRIMITIVES,
    drawing_replay_matches,
    drawing_rules,
    unwrap_drawing_images,
)
from ._fonts import FONT_MARKERS, FONT_RULE, normalize_font_probe_math
from ._html import discard_unused_math_styles
from ._svg_html import parse_typst_html
from ._table_styles import TABLE_MARKERS, TABLE_PROBE
from .model import ConversionError


def inspect_source(source, root=None, typst_inputs=None, *, typst):
    """Use Typst's evaluated elements, including values generated inside macros."""
    expression = """(
      figures: query(figure).map(it => (
        label: if it.has("label") {str(it.label)} else {none},
        scope: it.scope, placement: repr(it.placement), kind: repr(it.kind),
        decimal: it.numbering == "1", numbered: it.numbering != none,
      )),
      equations: query(math.equation.where(block: true)).map(it => (
        numbered: it.numbering != none,
        decimal: it.numbering == "(1)" or it.numbering == "1",
        parens: it.numbering == "(1)",
        number: if it.numbering != none {
          counter(math.equation).at(it.location()).first()
        } else {none},
        display: if it.numbering != none {
          let value = numbering(it.numbering, ..counter(math.equation).at(it.location()))
          if type(value) == str { value } else { none }
        } else {none},
      )),
      captions: query(figure.caption).map(it => repr(it.position)),
      document: query(document).map(it => (
        title: it.title, author: it.author,
      )),
      profiles: query(<tw-docx-profile>).filter(it => it.func() == metadata).map(it => it.value),
    )"""
    cmd = [typst, "eval", "--features", "html", "--target", "html", expression, "--in", str(source)]
    if root:
        cmd += ["--root", str(root)]
    for item in typst_inputs or []:
        cmd += ["--input", item]
    result = subprocess.run(cmd, capture_output=True, encoding="utf-8")
    if result.returncode:
        raise ConversionError(f"Typst structure evaluation failed:\n{result.stderr.strip()}")
    return json.loads(result.stdout)


def typst_warnings(stderr):
    diagnostics = []
    for line in stderr.splitlines():
        match = re.fullmatch(r"(?:(.+):(\d+):(\d+): )?warning: (.+)", line)
        if not match or match[4].startswith("html export is under active development"):
            continue
        diagnostic = dict(message=match[4])
        if match[1] is not None:
            diagnostic.update(
                file=match[1].removeprefix("\\\\?\\"), line=int(match[2]), column=int(match[3])
            )
        diagnostics.append(diagnostic)
    return diagnostics


def compile_html(command):
    """Keep actionable Typst diagnostics in both the terminal and the audit."""
    result = subprocess.run(
        [*command, "--diagnostic-format", "short"], capture_output=True, encoding="utf-8"
    )
    if result.returncode:
        raise ConversionError(f"Typst HTML export failed:\n{result.stderr.strip()}")
    return typst_warnings(result.stderr)


def _with_typst_probe(source, root, inputs, command, probe):
    project = Path(root).resolve() if root else source.parent
    include = "/" + source.relative_to(project).as_posix()
    wrapper = probe + "\n#include " + json.dumps(include, ensure_ascii=False) + "\n"
    args = [*command, "--root", str(project)]
    for item in inputs:
        args.extend(("--input", item))
    return subprocess.run(args, input=wrapper, capture_output=True, encoding="utf-8")


_PAGE_PROBE = """
#let tw-length(v) = {
  if type(v) == length { v.to-absolute().pt() }
  else if type(v) == relative {
    if v.ratio == 0% { v.length.to-absolute().pt() }
    else { (v.ratio / 100%, v.length.to-absolute().pt()) }
  }
  else if v == auto { "auto" }
  else { none }
}
#let tw-slot(v) = if v == auto { "auto" } else if v == none { "none" } else { "custom" }
#let tw-running-text(v) = if type(v) == content and v.func() == text { v.text } else { none }
#let tw-page(it) = context [
  #metadata((
    width: tw-length(page.width), height: tw-length(page.height), flipped: page.flipped,
    margin: if type(page.margin) == dictionary {
      page.margin.pairs().map(pair => (pair.first(), tw-length(pair.last()))).to-dict()
    } else { tw-length(page.margin) },
    columns: page.columns, gutter: tw-length(columns.gutter),
    numbering: if type(page.numbering) == str or page.numbering == none { page.numbering } else { "custom" },
    number-align: repr(page.number-align),
    header: tw-slot(page.header), footer: tw-slot(page.footer),
    header-text: tw-running-text(page.header), footer-text: tw-running-text(page.footer),
    background: page.background != none, foreground: page.foreground != none,
    fill: page.fill not in (auto, none, white), bleed: page.bleed != (:),
    physical: here().page(), logical: counter(page).get().first(),
  )) <tw-docx-page-sample>
  #it
]
#show par: tw-page
#show heading: tw-page
#show title: tw-page
#show table: tw-page
"""


def inspect_paged_layout(source, root, inputs, *, typst):
    """Evaluate style at document elements while Typst lays out the paged target."""
    command = [typst, "eval", "--in", "-", "query(<tw-docx-page-sample>).map(it => it.value)"]
    graphics = ("figure", "image", "block", "grid", *PRIMITIVES)
    extra_rules = "\n".join(f"#show {name}: tw-page" for name in graphics)
    # Only sample graphics when there are no text anchors. In prose documents a
    # shape may sit in a floating figure or running header with different styles.
    for probe in (_PAGE_PROBE, _PAGE_PROBE + extra_rules):
        result = _with_typst_probe(source, root, inputs, command, probe)
        if result.returncode:
            first_error = next(
                (line.strip() for line in result.stderr.splitlines() if line.startswith("error:")),
                "Typst paged layout probe failed",
            )
            return [], first_error
        if samples := json.loads(result.stdout):
            return samples, None
    return [], None


def _has_supported_marker_parent(mark, kind=None):
    parent = mark.getparent()
    kind = kind or mark.get("data-tw-auto-break")
    if kind in ("grid", "left", "center", "right"):
        # Pandoc unfolds plain block wrappers into the surrounding Word story.
        while parent.tag == "div" and not parent.attrib:
            parent = parent.getparent()
    return parent.tag == "body" or (
        kind == "grid" and parent.tag == "figure" and parent.getparent().tag == "body"
    )


def recover_html_layout(
    tree,
    diagnostics,
    source,
    root,
    inputs,
    output,
    columns,
    *,
    typst,
    include_optional=True,
    include_drawings=True,
    include_fonts=False,
):
    """Replay a small layout subset and verify that existing HTML is unchanged."""
    ignored = {f"{name} was ignored during HTML export" for name in ("pagebreak", "colbreak")}
    try_grids = include_optional and any(
        d["message"].startswith("grid was ignored") for d in diagnostics
    )
    try_alignment = include_optional and any(
        d["message"].startswith("align was ignored") for d in diagnostics
    )
    if try_grids:
        ignored.add("grid was ignored during HTML export")
    if try_alignment:
        ignored.add("align was ignored during HTML export")
    drawings = [
        name
        for name in DRAWING_ELEMENTS
        if include_drawings
        and any(d["message"] == f"{name} was ignored during HTML export" for d in diagnostics)
    ]
    ignored.update(f"{name} was ignored during HTML export" for name in drawings)
    counts = dict(page=0, column=0, grid=0, alignment=0, drawing=0)
    if not include_fonts and not any(d["message"] in ignored for d in diagnostics):
        return tree, counts, None

    def rejected(reason):
        if include_fonts or drawings or try_grids or try_alignment:
            fallback, recovered, other = recover_html_layout(
                tree,
                diagnostics,
                source,
                root,
                inputs,
                output,
                columns,
                typst=typst,
                include_optional=include_optional if include_fonts or drawings else False,
                include_drawings=include_drawings if include_fonts else False,
                include_fonts=False,
            )
            return fallback, recovered, f"{reason} {other}" if other else reason
        return tree, counts, reason

    probe = TABLE_PROBE if include_fonts else "#let tw-table-properties(it) = none\n"
    probe += """#show pagebreak: it => if not it.weak and it.to == none {
  html.elem("div", attrs: ("data-tw-auto-break": "page"))[]
} else { it }
#show colbreak: it => if not it.weak {
  html.elem("div", attrs: ("data-tw-auto-break": "column"))[]
} else { it }"""
    if try_grids or try_alignment:
        probe += """
#let tw-inline(c) = {
  if c.func() == text or repr(c.func()) in ("space", "linebreak") { true }
  else if c.func() in (strong, emph) { tw-inline(c.body) }
  else if repr(c.func()) == "styled" { tw-inline(c.fields().child) }
  else if c.func() == math.equation { c.fields().at("block", default: true) == false and not c.has("label") }
  else if repr(c.func()) == "sequence" { c.children.all(tw-inline) }
  else { false }
}"""
    if try_grids:
        probe += """
#let tw-grid-cell(c) = {
  let fields = c.fields()
  table.cell(
    x: fields.at("x", default: auto), y: fields.at("y", default: auto),
    colspan: fields.at("colspan", default: 1), rowspan: fields.at("rowspan", default: 1),
    c.body,
  )
}
#let tw-simple-grid-cell(c) = c.func() == grid.cell and tw-inline(c.body)
#let tw-unit-grid-cell(c) = {
  let fields = c.fields()
  (
    fields.at("x", default: auto) == auto and fields.at("y", default: auto) == auto and
    fields.at("colspan", default: 1) == 1 and fields.at("rowspan", default: 1) == 1
  )
}
#show grid: it => context {
  let n = it.columns.len()
  let cells = it.children
  let fractional = it.columns.all(x => type(x) == fraction and x / 1fr > 0)
  let percentage = (
    n > 0 and it.columns.all(x => type(x) == relative and x.ratio > 0% and x.length == 0pt) and
    it.columns.map(x => x.ratio).sum() <= 100%
  )
  let fixed-widths = if it.columns.all(x => type(x) == relative and x.ratio == 0%) {
    it.columns.map(x => x.length.to-absolute().pt())
  } else { () }
  let fixed = fixed-widths.len() > 0 and fixed-widths.all(x => x >= 0.05)
  let header = cells.len() > 0 and cells.first().func() == grid.header
  let suitable-header = not header or {
    let first = cells.first()
    (
      first.fields().at("repeat", default: true) and first.fields().at("level", default: 1) == 1 and
      first.children.len() > 0 and first.children.all(tw-simple-grid-cell)
    )
  }
  let body = if header { cells.slice(1) } else { cells }
  let all-auto = it.columns.all(x => x == auto)
  let mixed = not (all-auto or fractional or percentage or fixed) and it.columns.all(x => {
    if x == auto { not header and body.all(tw-unit-grid-cell) }
    else if type(x) == fraction { x / 1fr > 0 }
    else if type(x) == relative {
      let points = x.length.to-absolute().pt()
      x.ratio >= 0% and points >= 0 and (x.ratio > 0% or points >= 0.05)
    } else { false }
  })
  let suitable = (
    n > 0 and (fractional or percentage or fixed or all-auto or mixed) and cells.len() > 0 and
    suitable-header and body.all(tw-simple-grid-cell)
  )
  if suitable {
    let weights = if fractional {
      let total = it.columns.sum()
      it.columns.map(track => 100 * (track / total))
    } else if percentage {
      it.columns.map(track => track.ratio / 1%)
    } else { () }
    let attrs = ("data-tw-auto-break": "grid")
    let properties = tw-table-properties(it)
    if properties != none { attrs.insert("data-tw-table-properties", json.encode(properties)) }
    if weights.len() > 0 { attrs.insert("data-tw-grid-percent", weights.map(str).join(",")) }
    if fixed or mixed {
      let tracks = it.columns.enumerate().map(((index, track)) => {
        if track == auto {
          let widths = body.chunks(n).map(row => {
            let cell = row.at(index, default: none)
            if cell != none { measure(cell.body).width.pt() } else { 0 }
          })
          ("auto", 0, calc.max(0.05, ..widths))
        } else if type(track) == fraction {
          ("fraction", track / 1fr, 0)
        } else {
          ("relative", track.ratio / 100%, track.length.to-absolute().pt())
        }
      })
      attrs.insert("data-tw-grid-tracks", json.encode(tracks))
    }
    let items = body.map(tw-grid-cell)
    if header { items.insert(0, table.header(..cells.first().children.map(tw-grid-cell))) }
    html.elem("div", attrs: attrs, table(columns: n, inset: 0pt, stroke: none, ..items))
  } else { it }
}"""
    if try_alignment:
        probe += """
#show align: it => {
  let direction = repr(it.alignment)
  if direction in ("left", "center", "right") and tw-inline(it.body) {
    html.elem("div", attrs: ("data-tw-auto-break": direction), it.body)
  } else { it }
}"""
    if drawings:
        probe += "\n" + drawing_rules(drawings)
    if include_fonts:
        probe += "\n" + FONT_RULE
    command = [
        typst,
        "compile",
        "--features",
        "html",
        "--diagnostic-format",
        "short",
        "-",
        str(output),
    ]
    result = _with_typst_probe(source, root, inputs, command, probe)
    if result.returncode:
        error = next(
            (
                line.split("error: ", 1)[1]
                for line in result.stderr.splitlines()
                if "error: " in line
            ),
            "",
        )
        return rejected(f"HTML layout replay failed: {error or 'no diagnostic available'}.")
    candidate = parse_typst_html(output.read_bytes())
    for marker in candidate.xpath(TABLE_MARKERS):
        if (
            marker.xpath('ancestor::*[@data-tw-auto-break="grid"]')
            or marker.find("table") is None
            or not _has_supported_marker_parent(marker, kind="grid")
        ):
            marker.drop_tag()
    unsupported = set()
    for mark in candidate.xpath("//*[@data-tw-auto-break]"):
        if _has_supported_marker_parent(mark):
            continue
        kind = mark.get("data-tw-auto-break")
        feature = {
            "left": "align",
            "center": "align",
            "right": "align",
            "page": "pagebreak",
            "column": "colbreak",
        }.get(kind, kind)
        unsupported.add((feature, mark.getparent().tag))
        mark.drop_tree()
    stripped = copy.deepcopy(candidate)
    marks = stripped.xpath("//*[@data-tw-auto-break]")
    drawing_marks = stripped.xpath(DRAWING_XPATH) if drawings else []
    font_marks = stripped.xpath(FONT_MARKERS) if include_fonts else []
    table_marks = stripped.xpath(TABLE_MARKERS)
    if not marks and not drawing_marks and not font_marks and not table_marks and not unsupported:
        return tree, counts, None
    for marker in table_marks:
        marker.drop_tag()
    for mark in marks:
        mark.drop_tree()
    for span in font_marks:
        span.drop_tag()
    baseline = copy.deepcopy(tree)
    if include_fonts:
        normalize_font_probe_math(baseline)
        normalize_font_probe_math(stripped)
    if drawing_marks:
        matches = drawing_replay_matches(baseline, stripped)
    else:
        discard_unused_math_styles(baseline)
        discard_unused_math_styles(stripped)
        matches = html.tostring(stripped) == html.tostring(baseline)
    if not matches:
        return rejected("Layout replay changed unrelated HTML content.")
    for mark in candidate.xpath("//*[@data-tw-auto-break]"):
        kind = mark.attrib.pop("data-tw-auto-break")
        if kind in ("left", "center", "right"):
            counts["alignment"] += 1
            mark.set("data-tw", kind)
        elif kind == "grid":
            table = mark.find("table")
            if table is None:
                return rejected("Grid replay did not produce an editable table.")
            counts["grid"] += 1
            if weights := mark.attrib.pop("data-tw-grid-percent", None):
                tracks = html.Element("colgroup")
                for weight in weights.split(","):
                    tracks.append(html.Element("col", style=f"width: {weight}%"))
                table.insert(0, tracks)
            if "data-tw-grid-tracks" in mark.attrib or "data-tw-table-properties" in mark.attrib:
                mark.set("data-tw", "source-table")
        else:
            counts[kind] += 1
            mark.set("data-tw", "page-break" if columns == 1 else f"{kind}-break")
    counts["drawing"] = len(drawing_marks)
    if drawing_marks:
        unwrap_drawing_images(candidate)
    for marker in candidate.xpath(TABLE_MARKERS):
        marker.set("data-tw", "source-table")
        marker.set("data-tw-table-properties", marker.attrib.pop("data-tw-table-probe"))
    # Typst can issue one warning for several calls to the same custom function.
    # Keep the warnings for any feature whose discarded marker could match one.
    mapped_messages = ignored - {
        f"{feature} was ignored during HTML export" for feature, _ in unsupported
    }
    remaining = [d for d in typst_warnings(result.stderr) if d["message"] in ignored]
    for d in diagnostics:
        if d["message"] in mapped_messages and d not in remaining:
            d["status"] = "mapped"
    issue = None
    if unsupported:
        placements = ", ".join(f"{feature} inside <{tag}>" for feature, tag in sorted(unsupported))
        issue = f"Layout replay skipped unsupported placements: {placements}."
    return candidate, counts, issue
