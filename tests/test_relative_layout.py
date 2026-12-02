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


@pytest.mark.parametrize(
    ("tracks", "table_twips", "column_twips"),
    [("15%, 35%", "2000", ["600", "1400"]), ("1.5em, 50pt", "1600", ["600", "1000"])],
)
def test_measured_grid_tracks_keep_partial_table_width(tmp_path, tracks, table_twips, column_twips):
    source = tmp_path / "relative-grid.typ"
    source.write_text(
        "#set page(width: 240pt, height: 350pt, margin: 20pt)\n"
        "#set text(size: 20pt)\n"
        "#set figure.caption(position: top)\n"
        f"#let legend(item, key) = grid(columns: ({tracks}), item, key)\n"
        "#figure(legend[Metric][Description], kind: table, caption: [Legend]) <legend>\n\n"
        "See @legend.\n",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_grids"] == 1
    assert result.audit["table_SEQ"] == result.audit["caption_REF"] == 1
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
    [table] = document.iterfind(f".//{W}tbl")
    width = table.find(f"{W}tblPr/{W}tblW")
    assert width.get(f"{W}type") == "dxa" and width.get(f"{W}w") == table_twips
    assert [
        column.get(f"{W}w") for column in table.iterfind(f"{W}tblGrid/{W}gridCol")
    ] == column_twips


def test_fixed_grid_overflow_is_audited_when_scaled_to_fit(tmp_path):
    source = tmp_path / "overflow.typ"
    source.write_text(
        "#set page(width: 140pt, height: 350pt, margin: 20pt)\n"
        "= Fixed grid\n"
        "#grid(columns: (50pt, 150pt), [First], [Second])\n",
        encoding="utf-8",
    )
    result = convert(source)
    assert result.audit["warnings"] == [
        "A fixed-width table was scaled to fit the available text width."
    ]
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
    [table] = document.iterfind(f".//{W}tbl")
    assert table.find(f"{W}tblPr/{W}tblW").get(f"{W}w") == "2000"
    assert [column.get(f"{W}w") for column in table.iterfind(f"{W}tblGrid/{W}gridCol")] == [
        "500",
        "1500",
    ]


def test_grid_uses_native_spans_coordinates_and_repeated_header(tmp_path):
    source = tmp_path / "merged-grid.typ"
    source.write_text(
        """#let report() = grid(columns: (1fr, 2fr, 1fr),
  grid.header(grid.cell(colspan: 2)[Heading], [C]),
  grid.cell(rowspan: 2)[Down], [E], [F],
  grid.cell(x: 2, y: 2)[Placed],
)
= Merged grid
#report()
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_grids"] == 1
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
    [table] = document.iterfind(f".//{W}tbl")
    header, first, second = table.iterfind(f"{W}tr")
    assert header.find(f"{W}trPr/{W}tblHeader") is not None
    assert header.find(f"{W}tc/{W}tcPr/{W}gridSpan").get(f"{W}val") == "2"
    assert first.find(f"{W}tc/{W}tcPr/{W}vMerge").get(f"{W}val") == "restart"
    assert second.find(f"{W}tc/{W}tcPr/{W}vMerge") is not None
    assert ["".join(cell.itertext()) for cell in second.iterfind(f"{W}tc")] == ["", "", "Placed"]


def test_grid_mixes_fixed_percentage_fractional_and_auto_tracks(tmp_path):
    source = tmp_path / "mixed-grid.typ"
    source.write_text(
        """#set page(width: 240pt, height: 350pt, margin: 20pt)
= Mixed widths
#grid(columns: (30pt, 25%, 1fr, 2fr), [Fixed], [Share], [One], [Two])

#grid(columns: (20pt, auto, 1fr), [Fixed], [X], [Rest])
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_grids"] == 2
    assert any(
        "Auto tracks are estimated" in note for note in result.audit["layout"]["approximations"]
    )
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
    widths = [
        [int(column.get(f"{W}w")) for column in table.iterfind(f"{W}tblGrid/{W}gridCol")]
        for table in document.iterfind(f".//{W}tbl")
    ]
    assert widths[0] == [600, 1000, 800, 1600]
    fixed, measured, flexible = widths[1]
    assert fixed == 400 and 0 < measured < flexible
    assert abs(sum(widths[1]) - 4000) <= 1
