from zipfile import ZipFile

import pytest
from lxml import etree

from typ2docx import ConversionOptions, StrictConversionError, convert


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
