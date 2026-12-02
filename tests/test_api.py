from zipfile import ZipFile

import pytest
from lxml import etree

from tydo import ConversionOptions, StrictConversionError, convert


def test_source_front_pages_keep_their_own_layout_and_restart_body_numbering(tmp_path):
    source = tmp_path / "front.typ"
    source.write_text(
        """#set page(margin: 18mm)
#let front(body, ..style) = context if target() == "html" {
  html.elem("div", attrs: ("data-tw": "front-page", "data-tw-page-start": "7"),
    html.elem("div", attrs: (
      "data-tw": "paragraph", "data-tw-paragraph": json.encode(style.named()),
    ), body))
} else { page(numbering: none, body) }
#front(align: "right", space_before_pt: 23, size_pt: 20)[Project Atlas]
#front(align: "left", space_before_pt: 9, size_pt: 13)[Design Review]
= Ordinary body
An ordinary paragraph follows.
#context if target() == "html" {
  html.elem("div", attrs: ("data-tw": "keep-table"), table(columns: 1, [First], [Last]))
} else { table(columns: 1, [First], [Last]) }
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(style="ieee", margin_mm=18))
    assert result.audit["front_pages"] == 2
    with ZipFile(result.output) as package:
        xml = etree.fromstring(package.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    for title, align, space, size in (
        ("Project Atlas", "right", "460", "40"), ("Design Review", "left", "180", "26"),
    ):
        [paragraph] = xml.xpath("//w:p[w:r/w:t=$title]", namespaces=ns, title=title)
        assert paragraph.xpath("w:pPr/w:jc/@w:val", namespaces=ns) == [align]
        assert paragraph.xpath("w:pPr/w:spacing/@w:before", namespaces=ns) == [space]
        assert paragraph.xpath("w:r/w:rPr/w:sz/@w:val", namespaces=ns) == [size]
    sections = xml.xpath("//w:sectPr", namespaces=ns)
    for section in sections[:2]:
        assert section.xpath("w:cols/@w:num", namespaces=ns) == ["1"]
        assert section.xpath("w:pgMar/@w:top", namespaces=ns) == ["1020"]
        assert not section.xpath("w:footerReference", namespaces=ns)
    assert sections[2].xpath("w:pgNumType/@w:start", namespaces=ns) == ["7"]
    rows = xml.xpath("//w:tbl/w:tr", namespaces=ns)
    assert rows[0].xpath(".//w:pPr/w:keepNext/@w:val", namespaces=ns) == ["1"]
    assert rows[1].xpath(".//w:pPr/w:keepNext/@w:val", namespaces=ns) == ["0"]


def test_native_pages_recover_geometry_and_local_columns_from_evaluated_content(tmp_path):
    source = tmp_path / "mixed.typ"
    source.write_text(
        """#set page(margin: 18mm, numbering: "1", header: [Running body label])
#let wide(body) = page(
  flipped: true, margin: (x: 12mm, y: 17mm), header: [Running appendix label], body,
)
Before the standalone pages.

#page(width: 180mm, height: 230mm, margin: 14mm, columns: 2)[
  Narrow page.

  #colbreak()
  Second paragraph on the narrow page.
]
#wide[
  Before the local columns.

  #columns(2, gutter: 5% + 3mm)[
    Left column.
    #grid(columns: (1fr, 2fr), [Header], [Value])
    #colbreak()
    Right column.
  ]

  After the local columns.
]
Ordinary body resumes.
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    layout = result.audit["layout"]
    assert [scope["source_pages"] for scope in layout["page_scopes"].values()] == [[2, 2], [3, 3]]
    assert layout["applied_mm"]["columns"] == 1
    assert layout["recovered_grids"] == 1
    assert layout["recovered_column_breaks"] == 2
    with ZipFile(result.output) as package:
        xml = etree.fromstring(package.read("word/document.xml"))
        headers = b"".join(package.read(name) for name in package.namelist() if name.startswith("word/header"))
        assert headers.count(b"Running body label") == 3
        assert headers.count(b"Running appendix label") == 1
    w = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    assert xml.xpath("//w:sectPr/w:pgSz/@w:w", namespaces=w) == [
        "11906", "10205", "16838", "16838", "16838", "11906"
    ]
    assert xml.xpath("//w:sectPr/w:cols/@w:num", namespaces=w) == ["1", "2", "1", "2", "1", "1"]
    assert xml.xpath("//w:sectPr[w:pgSz/@w:orient='landscape'][w:cols/@w:num='2']/w:cols/@w:space",
                     namespaces=w) == ["944"]
    assert xml.xpath("//w:tblW/@w:w", namespaces=w) == ["7267"]
    assert xml.xpath("//w:br/@w:type", namespaces=w) == ["column", "column"]
    text = " ".join(xml.xpath("//w:t/text()", namespaces=w))
    assert "Left column." in text and "Right column." in text and text.endswith("Ordinary body resumes.")


def test_explicit_page_anchors_match_across_target_branches(tmp_path):
    source = tmp_path / "branch.typ"
    source.write_text(
        """#set page(margin: 18mm)
#let custom-sheet(id, body) = context if target() == "html" {
  html.elem("div", attrs: ("data-tw": "front-page", "data-tw-page-id": id), body)
} else {
  page(width: 160mm, height: 240mm, margin: 12mm)[
    #metadata((id: id, edge: "start")) <tw-docx-page-boundary>
    #body
    #metadata((id: id, edge: "end")) <tw-docx-page-boundary>
  ]
}
#custom-sheet("draft")[
  Before the columns.
  #columns(2)[First column. #colbreak() Second column.]
  After the columns.
]

Body starts here.
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["page_scopes"]["draft"]["source_pages"] == [1, 1]
    assert result.audit["front_pages"] == 1
    assert result.audit["first_body_section"] == 4
    with ZipFile(result.output) as package:
        xml = etree.fromstring(package.read("word/document.xml"))
    w = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    assert xml.xpath("//w:sectPr/w:pgSz/@w:w", namespaces=w) == ["9071", "9071", "9071", "11906"]
    assert xml.xpath("//w:sectPr/w:pgNumType/@w:start", namespaces=w) == ["1"]


def test_page_set_rules_become_sections_without_markup(tmp_path):
    source = tmp_path / "changes.typ"
    source.write_text(
        """#set page(width: 180mm, height: 230mm, margin: 14mm, columns: 1, header: [Opening header])
Opening paragraph.

#let spread(body) = {
  set page(width: 240mm, height: 180mm, margin: 17mm, columns: 2, header: [Middle header])
  set columns(gutter: 8mm)
  counter(page).update(10)
  body
}
#pagebreak()
#spread[
  Left paragraph.

  #colbreak()
  Right paragraph.
]

#set page(columns: 1, header: none)
Closing paragraph.
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    scopes = list(result.audit["layout"]["page_scopes"].values())
    assert [scope["source_pages"] for scope in scopes] == [[1, 1], [2, 2], [3, 3]]
    assert result.audit["columns"] == ["1", "2", "1"]
    with ZipFile(result.output) as package:
        xml = etree.fromstring(package.read("word/document.xml"))
        headers = b"".join(package.read(name) for name in package.namelist() if name.startswith("word/header"))
    assert b"Opening header" in headers and b"Middle header" in headers
    w = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    assert xml.xpath("//w:sectPr/w:pgSz/@w:w", namespaces=w) == ["10205", "13606", "10205"]
    assert xml.xpath("//w:sectPr/w:pgMar/@w:top", namespaces=w) == ["794", "964", "794"]
    assert xml.xpath("//w:sectPr/w:pgNumType/@w:start", namespaces=w) == ["10"]
    assert xml.xpath("//w:br/@w:type", namespaces=w) == ["column"]
    assert xml.xpath("//w:t/text()", namespaces=w) == [
        "Opening paragraph.", "Left paragraph.", "Right paragraph.", "Closing paragraph."
    ]


def test_page_set_rules_require_matching_target_boundaries(tmp_path):
    source = tmp_path / "branched.typ"
    source.write_text(
        """#set page(columns: 1)
Shared introduction.

#context if target() == "paged" {
  set page(columns: 2)
  [Shared paragraph.]
} else {
  [Shared paragraph.]
}

Shared conclusion.
""",
        encoding="utf-8",
    )
    with pytest.raises(StrictConversionError) as error:
        convert(source, options=ConversionOptions(strict=True))
    layout = error.value.audit["layout"]
    assert not layout["page_scopes"]
    assert any(issue["feature"] == "set-page-boundary" for issue in layout["issues"])


def test_identical_page_rules_and_paged_only_breaks_preserve_page_boundaries(tmp_path):
    source = tmp_path / "repeated.typ"
    source.write_text(
        """#set page(columns: 1)
Repeated paragraph.

#set page(columns: 1)
Repeated paragraph.

#context if target() == "paged" { pagebreak() }

Repeated paragraph.
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_page_breaks"] == 2
    with ZipFile(result.output) as package:
        xml = etree.fromstring(package.read("word/document.xml"))
    w = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    assert xml.xpath("//w:br/@w:type", namespaces=w) == ["page", "page"]


def test_natural_typst_pagination_does_not_add_word_page_breaks(tmp_path):
    source = tmp_path / "flows.typ"
    source.write_text(
        """#set page(height: 40pt, margin: 4pt)
#for i in range(6) [#i. A series of naturally paginated paragraphs.#parbreak()]
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_page_breaks"] == 0


def test_api_preserves_static_running_text(tmp_path, capsys):
    source = tmp_path / "book.typ"
    source.write_text(
        "#set page(header: [Uniform heading], footer: [Uniform footer])\n"
        "= Chapter one\nBody before.\n#pagebreak()\nBody after.\n",
        encoding="utf-8",
    )
    options = ConversionOptions(strict=True)
    result = convert(source, options=options)
    assert options.style == "auto"
    assert result.output == tmp_path / "book-editable.docx"
    assert result.audit["layout"]["running_text"] == {
        "header": "Uniform heading",
        "footer": "Uniform footer",
    }
    with ZipFile(result.output) as package:
        assert b"Uniform heading" in package.read("word/header1.xml")
        assert b"Uniform footer" in package.read("word/footer1.xml")
    assert capsys.readouterr() == ("", "")


def test_strict_api_returns_losses_without_replacing_output(tmp_path):
    source = tmp_path / "body.typ"
    source.write_text("Before.\n#pagebreak(weak: true)\nAfter.\n", encoding="utf-8")
    output = tmp_path / "existing.docx"
    output.write_bytes(b"the existing document")
    with pytest.raises(StrictConversionError) as error:
        convert(source, output, options=ConversionOptions(strict=True))
    [item] = error.value.audit["typst_diagnostics"]
    assert item["line"] == 2 and item["status"] == "unmapped"
    assert output.read_bytes() == b"the existing document"


@pytest.mark.parametrize(("region", "script"), [("cn", "Hans"), ("tw", "Hant")])
def test_chinese_region_selects_pandoc_translation_dictionary(tmp_path, region, script):
    source = tmp_path / "chinese.typ"
    source.write_text(
        f'#set text(lang: "zh", region: "{region}")\n'
        "#figure(table(columns: 1, [数值]), caption: [一个可编辑的表格]) <values>\n"
        "参见 @values。\n",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["caption_REF"] == result.audit["table_SEQ"] == 1
    with ZipFile(result.output) as package:
        assert f'w:eastAsia="zh-{script}-{region.upper()}"'.encode() in package.read(
            "word/styles.xml"
        )
        assert "一个可编辑的表格".encode() in package.read("word/document.xml")


def test_unmappable_grid_placement_does_not_discard_other_recovered_content(tmp_path):
    source = tmp_path / "mixed.typ"
    source.write_text(
        """#let cells(label) = grid(columns: 2, label, [Second cell])
#cells[Editable top-level grid]

#table(columns: 1, [#cells[Nested grid omitted]])

A #circle(radius: 2mm, fill: green) mark outside.
""",
        encoding="utf-8",
    )
    result = convert(source)
    layout = result.audit["layout"]
    assert layout["recovered_grids"] == layout["recovered_drawings"] == 1
    assert layout["issues"] == [
        dict(
            feature="html-layout",
            reason="Layout replay skipped unsupported placements: grid inside <td>.",
        )
    ]
    assert {d["message"].split()[0]: d["status"] for d in result.audit["typst_diagnostics"]} == {
        "grid": "unmapped",
        "circle": "mapped",
    }
    with ZipFile(result.output) as package:
        document = package.read("word/document.xml")
        assert b"Editable top-level grid" in document and b"<w:drawing>" in document
        assert b"Nested grid omitted" not in document


def test_macro_with_nested_plain_blocks_preserves_grid_and_alignment(tmp_path):
    source = tmp_path / "panel.typ"
    source.write_text(
        """#let panel(value) = block[
  #block[#align(center)[Status *#value*]]
  #grid(columns: (1fr, 3fr), [Metric], [Value])
]
= Page
#panel[Ready]
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_alignments"] == 1
    assert result.audit["layout"]["recovered_grids"] == 1
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
        namespaces = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        assert document.xpath(
            '//w:p[.//w:t="Ready"]/w:pPr/w:jc[@w:val="center"]', namespaces=namespaces
        )
        assert document.xpath('//w:tbl[.//w:t="Metric" and .//w:t="Value"]', namespaces=namespaces)


def test_inline_math_remains_editable_in_recovered_grid_and_alignment(tmp_path):
    source = tmp_path / "statistics.typ"
    source.write_text(
        """#let stats(name, value) = grid(columns: (1fr, 2fr), [#name], [#value])
= Values
#stats[Root][$sqrt(x)$]

#align(right)[Difference $x-y$.]
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["omml"] == 2
    assert (
        result.audit["layout"]["recovered_grids"]
        == result.audit["layout"]["recovered_alignments"]
        == 1
    )
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
        namespaces = {
            "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
            "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
        }
        assert document.xpath('//w:tbl[.//w:t="Root"]//m:oMath', namespaces=namespaces)
        assert document.xpath('//w:p[w:pPr/w:jc[@w:val="right"]]/m:oMath', namespaces=namespaces)


def test_grid_with_incomplete_last_row_keeps_all_cells(tmp_path):
    source = tmp_path / "schedule.typ"
    source.write_text(
        """#let schedule(..slots) = grid(columns: (1fr, 2fr, 1fr), ..slots)
= Schedule
#schedule([Monday], [Tuesday], [Wednesday], [Thursday])
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_grids"] == 1
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
    namespaces = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    rows = document.xpath("//w:tbl/w:tr", namespaces=namespaces)
    cells = [
        ["".join(cell.itertext()) for cell in row.xpath("./w:tc", namespaces=namespaces)]
        for row in rows
    ]
    assert cells == [["Monday", "Tuesday", "Wednesday"], ["Thursday", "", ""]]


def test_cv_layout_recovers_aligned_links_horizontal_rules_and_grid_cells(tmp_path):
    source = tmp_path / "resume.typ"
    source.write_text(
        """#set page(paper: "a4", margin: 15mm)
#align(center)[
  #text(size: 20pt, weight: "bold")[Jane Doe]
  #v(4pt)
  #link("mailto:jane@example.com")[jane\\@example.com] | #link("https://example.com")[Site]
]

#block[
  #text(weight: "bold", fill: rgb("#283f80"))[EDUCATION]
  #line(length: 100%, stroke: 0.5pt + rgb("#283f80"))
]

#align(bottom, grid(
  columns: (1fr, auto),
  grid(columns: 1fr, align(left)[#text(weight: "bold")[Example University]], [B.S. Computer Science]),
  align(right + bottom)[#text(style: "italic")[2024 - 2028]],
))

#grid(
  columns: (auto, 1fr),
  align: horizon,
  text(weight: "bold")[PROJECTS],
  line(length: 100%, stroke: 0.4pt + rgb("#999999")),
)

#grid(
  columns: (1fr, auto),
  [#link("https://example.com/proj")[Project Alpha]],
  align(right)[Open Source],
)
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_alignments"] == 1
    assert result.audit["layout"]["recovered_grids"] == 3
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
        styles = etree.fromstring(package.read("word/styles.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    text_all = "".join(document.xpath("//w:t/text()", namespaces=ns))
    for expected in (
        "Jane Doe",
        "jane@example.com",
        "EDUCATION",
        "Example University",
        "B.S. Computer Science",
        "2024 - 2028",
        "PROJECTS",
        "Project Alpha",
        "Open Source",
    ):
        assert expected in text_all
    assert document.xpath('//w:p[contains(., "Jane Doe")]/w:pPr/w:jc[@w:val="center"]', namespaces=ns)
    assert document.xpath(
        '//w:tc[contains(., "Open Source")]/w:p/w:pPr/w:jc[@w:val="right"]', namespaces=ns
    )
    assert document.xpath(
        '//w:tc[contains(., "2024 - 2028")]/w:p/w:pPr/w:jc[@w:val="right"]', namespaces=ns
    )
    rule_colors = document.xpath("//w:pPr/w:pBdr/w:bottom/@w:color", namespaces=ns)
    assert "283F80" in rule_colors and "999999" in rule_colors
    by_id = {
        s.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}styleId"): s
        for s in styles.xpath("//w:style", namespaces=ns)
    }
    [edu_run] = [
        r for r in document.xpath("//w:r", namespaces=ns) if "EDUCATION" in "".join(r.itertext())
    ]
    edu_style = by_id[edu_run.xpath("./w:rPr/w:rStyle/@w:val", namespaces=ns)[0]]
    assert edu_style.xpath("./w:rPr/w:b", namespaces=ns)
    date_runs = [
        r for r in document.xpath("//w:r", namespaces=ns) if "2024" in "".join(r.itertext())
    ]
    assert date_runs and any(
        by_id[r.xpath("./w:rPr/w:rStyle/@w:val", namespaces=ns)[0]].xpath("./w:rPr/w:i", namespaces=ns)
        for r in date_runs
    )


def test_math_operators_do_not_break_font_replay(tmp_path):
    source = tmp_path / "ops.typ"
    source.write_text(
        """#set text(font: "Times New Roman", size: 10pt)
#text(size: 16pt, weight: "bold")[Operator Test]

$ lim_(n -> infinity) 1/n + max_i x_i + min_i x_i + sin(x) = 0 $
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["omml"] == 1
    assert result.audit["layout"]["issues"] == []
    assert any(
        s["latin"] == "times new roman" and s["size_pt"] == 16.0 and s["bold"]
        for s in result.audit["fonts"]["character_styles"]
    )


def test_columns_block_recovers_body_equations_and_colon_labels(tmp_path):
    source = tmp_path / "twocol.typ"
    source.write_text(
        """#set page(paper: "a4", margin: 18mm)
#text(size: 16pt, weight: "bold")[Conference Paper]

#columns(2, gutter: 8mm)[
  = Introduction
  See @fig:plot and @eq:risk.

  #figure(rect(width: 20mm, height: 10mm, fill: blue), caption: [Sample plot.]) <fig:plot>

  #set math.equation(numbering: "(1)")
  $ cal(L)(theta) = 1/N sum_(i=1)^N x_i $ <eq:risk>
]
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["columns"] == ["1", "2"]
    assert result.audit["omml"] == 1
    assert result.audit["equation_SEQ"] == 1
    assert result.audit["figure_SEQ"] == 1
    assert result.audit["layout"]["recovered_columns"] is True
    assert result.audit["layout"]["recovered_drawings"] == 1
    assert result.audit["missing_targets"] == []


def test_general_mode_adapts_par_indent_justify_paged_columns_and_table_hlines(tmp_path):
    source = tmp_path / "auto_adapt.typ"
    source.write_text(
        """#set page(paper: "a4", margin: 18mm)
#set text(font: ("Times New Roman", "SimSun"), size: 10pt, lang: "zh", region: "CN")
#set par(justify: true, first-line-indent: 2em)
#set columns(gutter: 7mm)

#text(size: 16pt, weight: "bold")[Auto Adapted Paper]

Abstract paragraph.

#show: body => context if target() == "paged" { columns(2, body) } else { body }

= Section One
First paragraph after heading.

Second paragraph should indent.

#figure(
  table(
    columns: (1fr, 1fr),
    stroke: none,
    table.hline(y: 0, stroke: 0.9pt),
    table.header([Item], [Value]),
    table.hline(y: 1, stroke: 0.5pt),
    [A], [1],
    table.hline(stroke: 0.9pt),
  ),
  caption: [Three-line table.],
) <tab-three-line>
""",
        encoding="utf-8",
    )
    result = convert(source)
    assert result.audit["columns"] == ["1", "2"]
    assert result.audit["layout"]["paragraph"] == {
        "justify": True,
        "first_line_indent": 20.0,
        "indent_all": False,
    }
    assert result.audit["layout"]["body_columns"]["columns"] == 2
    assert round(result.audit["layout"]["applied_mm"]["gutter"], 1) == 7.0
    with ZipFile(result.output) as package:
        styles = etree.fromstring(package.read("word/styles.xml"))
        document = etree.fromstring(package.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    by_id = {
        s.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}styleId"): s
        for s in styles.xpath("//w:style", namespaces=ns)
    }
    assert by_id["BodyText"].xpath("./w:pPr/w:jc/@w:val", namespaces=ns) == ["both"]
    assert by_id["BodyText"].xpath("./w:pPr/w:ind/@w:firstLine", namespaces=ns) == ["400"]
    assert by_id["FirstParagraph"].xpath("./w:pPr/w:jc/@w:val", namespaces=ns) == ["both"]
    assert by_id["FirstParagraph"].xpath("./w:pPr/w:ind/@w:firstLine", namespaces=ns) == ["0"]
    assert document.xpath("//w:tblPr/w:tblBorders/w:top/@w:val", namespaces=ns) == ["single"]
    assert document.xpath("//w:tblPr/w:tblBorders/w:bottom/@w:val", namespaces=ns) == ["single"]
    assert document.xpath("//w:tblPr/w:tblBorders/w:insideH/@w:val", namespaces=ns) == ["nil"]
    header_bottoms = document.xpath("//w:tr[1]/w:tc/w:tcPr/w:tcBorders/w:bottom/@w:val", namespaces=ns)
    assert header_bottoms == ["single", "single"]
