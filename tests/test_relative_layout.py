from zipfile import ZipFile

import pytest
from lxml import etree

from typ2docx import ConversionOptions, convert

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@pytest.mark.parametrize(
    ("settings", "expected_width", "expected_height", "expected_gap"),
    [
        ("", 200, 300, 6.4),
        ("flipped: true,", 300, 200, 27),
    ],
)
def test_relative_page_settings_follow_the_physical_text_area(
    tmp_path, settings, expected_width, expected_height, expected_gap
):
    source = tmp_path / "relative.typ"
    gutter = "#set columns(gutter: 10% + 3pt)\n" if settings else ""
    source.write_text(
        f"#set page(width: 200pt, height: 300pt, columns: 2, {settings} "
        f"margin: (x: 10%, y: 10%))\n{gutter}"
        "= Two columns\nFirst column.\n#colbreak()\nSecond column.\n",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert not result.audit["layout"]["issues"]
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
    [section] = document.iterfind(f".//{W}sectPr")
    size = section.find(f"{W}pgSz")
    assert int(size.get(f"{W}w")) == expected_width * 20
    assert int(size.get(f"{W}h")) == expected_height * 20
    margins = section.find(f"{W}pgMar")
    assert int(margins.get(f"{W}left")) == int(margins.get(f"{W}right")) == expected_width * 2
    assert int(margins.get(f"{W}top")) == int(margins.get(f"{W}bottom")) == expected_height * 2
    assert int(section.find(f"{W}cols").get(f"{W}space")) == round(expected_gap * 20)


def test_graphics_only_document_uses_source_page_settings(tmp_path):
    source = tmp_path / "artwork.typ"
    source.write_text(
        """#let sheet-width = int(sys.inputs.at("width")) * 1mm
#set page(width: sheet-width, height: 160mm, margin: 15mm)
#let seal() = circle(radius: 18mm, fill: blue)
#figure(seal(), caption: none)
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True, typst_input=("width=120",)))
    assert result.audit["layout"]["recovered_drawings"] == 1
    assert result.audit["layout"]["applied_mm"]["width"] == pytest.approx(120)
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
    [size] = document.iterfind(f".//{W}pgSz")
    assert int(size.get(f"{W}w")) == round(120 * 1440 / 25.4)
    assert int(size.get(f"{W}h")) == round(160 * 1440 / 25.4)


def test_percentage_grid_tracks_keep_partial_table_width(tmp_path):
    source = tmp_path / "relative-grid.typ"
    source.write_text(
        """#set page(width: 240pt, height: 350pt, margin: 20pt)
#let legend(item, key) = grid(columns: (15%, 35%), item, key)
= Relative grid
#legend[Metric][Description]
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_grids"] == 1
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
    [table] = document.iterfind(f".//{W}tbl")
    width = table.find(f"{W}tblPr/{W}tblW")
    assert width.get(f"{W}type") == "dxa" and width.get(f"{W}w") == "2000"
    assert [column.get(f"{W}w") for column in table.iterfind(f"{W}tblGrid/{W}gridCol")] == [
        "600",
        "1400",
    ]
