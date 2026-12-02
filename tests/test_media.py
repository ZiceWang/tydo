from pathlib import Path, PurePosixPath
from zipfile import ZipFile

import pytest
from lxml import etree

from tydo import ConversionOptions, convert


def test_svg_retains_vector_and_bitmap_relationships(tmp_path):
    svg = (
        b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50" viewBox="0 0 100 50">'
        b'<rect x="2" y="2" width="96" height="46" fill="#204060"/></svg>'
    )
    (tmp_path / "chart.svg").write_bytes(svg)
    source = tmp_path / "chart.typ"
    source.write_text(
        '= Results\n#image("chart.svg", width: 20mm, alt: "Chart preview")\n', encoding="utf-8"
    )
    result = convert(source, options=ConversionOptions(strict=True))
    embed = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
        relationships = etree.fromstring(package.read("word/_rels/document.xml.rels"))
        paths = {
            rel.get("Id"): str(PurePosixPath("word") / rel.get("Target")) for rel in relationships
        }
        [blip] = document.xpath('//*[local-name()="blip"]')
        [vector] = blip.xpath('.//*[local-name()="svgBlip"]')
        assert package.read(paths[vector.get(embed)]) == svg
        assert package.read(paths[blip.get(embed)]).startswith(b"\x89PNG\r\n\x1a\n")
        assert document.xpath('//*[local-name()="docPr" and @descr="Chart preview"]')
    assert not result.audit["pandoc_warnings"]


def test_macro_drawings_keep_captions_inline_content_and_vector_case(tmp_path):
    (tmp_path / "cards.typ").write_text(
        """#let card(label) = rect(
  width: 34mm, height: 12mm, radius: 2pt,
  fill: gradient.linear(red, blue),
)[#label]
""",
        encoding="utf-8",
    )
    source = tmp_path / "drawing.typ"
    source.write_text(
        """#import "cards.typ": card
#set page(columns: 2)
#set columns(gutter: 7mm)
= Drawing
#figure(card[Signal path], kind: image, caption: [Custom function drawing]) <custom>

Here is @custom.

Inline #circle(radius: 2mm, fill: aqua) marker.
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_drawings"] == 2
    assert result.audit["figure_SEQ"] == result.audit["caption_REF"] == 1
    assert result.audit["media"]["svg_fallbacks"] == 2
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
        [inline_paragraph] = document.xpath('//*[local-name()="p" and contains(., "Inline")]')
        assert "marker." in "".join(inline_paragraph.itertext())
        assert inline_paragraph.xpath('.//*[local-name()="drawing"]')
        vectors = [package.read(name) for name in package.namelist() if name.endswith(".svg")]
        assert any(b"viewBox=" in svg and b"<linearGradient" in svg for svg in vectors)


def test_composed_function_drawings_are_kept_as_whole_figures(tmp_path):
    example = Path(__file__).resolve().parents[1] / "examples" / "drawings.typ"
    result = convert(example, tmp_path / "diagrams.docx", options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_drawings"] == 4
    assert result.audit["figure_SEQ"] == result.audit["caption_REF"] == 3
    assert result.audit["media"]["svg_fallbacks"] == 4
    assert result.summary["data_tables"] == 0
    assert any(item["message"].startswith("align ") for item in result.audit["typst_diagnostics"])
    assert all(item["status"] == "mapped" for item in result.audit["typst_diagnostics"])


def test_stack_with_semantic_content_remains_a_reported_loss(tmp_path):
    source = tmp_path / "mixed.typ"
    source.write_text(
        """= Mixed content
#stack(dir: ltr, rect(width: 10mm, height: 5mm), circle(radius: 2mm))

#stack(dir: ttb, heading[Retain the heading's semantics], [Ordinary text])
""",
        encoding="utf-8",
    )
    result = convert(source)
    assert result.audit["layout"]["recovered_drawings"] == 1
    stacks = [
        item for item in result.audit["typst_diagnostics"] if item["message"].startswith("stack ")
    ]
    assert [item["status"] for item in stacks] == ["mapped", "mapped"]
    assert result.audit["layout"]["recovered_flow_layout"] == {"stack": 1}
    assert [issue["feature"] for issue in result.audit["layout"]["issues"]] == ["stack"]
    with ZipFile(result.output) as package:
        assert b"Retain the heading" in package.read("word/document.xml")


@pytest.mark.parametrize("with_body_math", [False, True])
def test_drawing_formula_labels_keep_body_equations_editable(tmp_path, with_body_math):
    source = tmp_path / "equations.typ"
    body = " Editable body equation: $x+y$." if with_body_math else ""
    source.write_text(
        """#let labeled-axis(label) = block(width: 35mm, height: 12mm)[
  #align(top)[
    #place(top + left, dy: 8mm, line(length: 30mm))
    #place(top + left, dx: 5mm, label)
  ]
]
#figure(labeled-axis([$sqrt(x^2+y^2)$]), caption: [Labeled axis]) <axis>

See @axis."""
        + body,
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_drawings"] == 1
    assert result.audit["figure_SEQ"] == result.audit["caption_REF"] == 1
    with ZipFile(result.output) as package:
        [vector] = [name for name in package.namelist() if name.endswith(".svg")]
        svg = etree.fromstring(package.read(vector))
        assert svg.xpath('//*[local-name()="use"]')  # Formula glyphs on the otherwise plain axis.
        document = etree.fromstring(package.read("word/document.xml"))
        body_equations = document.xpath('//*[local-name()="oMath"]')
        assert len(body_equations) == int(with_body_math)
        if with_body_math:
            assert "x+y" in "".join(body_equations[0].itertext())


def test_typst_and_html_images_keep_their_own_evaluated_widths(tmp_path):
    picture = Path(__file__).resolve().parents[1] / "examples" / "risk-curve.png"
    (tmp_path / "asset.png").write_bytes(picture.read_bytes())
    source = tmp_path / "images.typ"
    source.write_text(
        """#set page(width: 200pt, height: 350pt, margin: 20pt)
= Images
#image("asset.png", alt: "Typst image", width: 25% + 3pt)

#context if target() == "html" {
  html.elem("img", attrs: (src: "asset.png", alt: "HTML image", style: "width: calc(50% - 5pt)"))
}
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
        widths = {
            picture.xpath('./*[local-name()="docPr"]/@descr')[0]: int(
                picture.xpath('./*[local-name()="extent"]/@cx')[0]
            )
            for picture in document.xpath('//*[local-name()="inline"]')
        }
        assert widths == {"Typst image": 43 * 12700, "HTML image": 75 * 12700}


def test_svg_in_footnote_uses_own_width_and_image_relationships(tmp_path):
    svg = (
        b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50">'
        b'<rect width="100" height="50" fill="blue"/></svg>'
    )
    (tmp_path / "asset.svg").write_bytes(svg)
    source = tmp_path / "media-notes.typ"
    source.write_text(
        """#set page(width: 200pt, height: 350pt, margin: 20pt)
= Media in notes
#image("asset.svg", alt: "Before", width: 13pt)

A note.#footnote[See #image("asset.svg", alt: "In note", width: 25%).]

#image("asset.svg", alt: "After", width: 39pt)
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["footnotes"] == 1
    embed = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
    with ZipFile(result.output) as package:
        for part, expected in (("document", [13, 39]), ("footnotes", [40])):
            root = etree.fromstring(package.read(f"word/{part}.xml"))
            pictures = root.xpath('//*[local-name()="inline"]')
            assert [int(p.xpath('./*[local-name()="extent"]/@cx')[0]) for p in pictures] == [
                points * 12700 for points in expected
            ]
            relationships = etree.fromstring(package.read(f"word/_rels/{part}.xml.rels"))
            paths = {
                relation.get("Id"): str(PurePosixPath("word") / relation.get("Target"))
                for relation in relationships
            }
            for picture in pictures:
                [blip] = picture.xpath('.//*[local-name()="blip"]')
                [vector] = blip.xpath('.//*[local-name()="svgBlip"]')
                assert package.read(paths[vector.get(embed)]) == svg
                assert package.read(paths[blip.get(embed)]).startswith(b"\x89PNG\r\n\x1a\n")


def test_drawing_function_survives_inside_footnote(tmp_path):
    source = tmp_path / "note-drawing.typ"
    source.write_text(
        """#let marker() = circle(radius: 2mm, fill: blue)
A statement.#footnote[Before #marker() after.]
Another statement.#footnote[An ordinary note.]
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["layout"]["recovered_drawings"] == 1
    assert result.audit["footnotes"] == 2
    with ZipFile(result.output) as package:
        notes = etree.fromstring(package.read("word/footnotes.xml"))
        [drawing] = notes.xpath('//*[local-name()="drawing"]')
        [paragraph] = drawing.xpath('ancestor::*[local-name()="p"]')
        assert "Before  after." in "".join(paragraph.itertext())
        assert "An ordinary note." in "".join(notes.itertext())


def test_unreferenced_figure_label_remains_a_word_bookmark(tmp_path):
    source = tmp_path / "figures.typ"
    source.write_text(
        """#let sample() = rect(width: 15mm, height: 10mm)
#figure(sample(), caption: [Unused figure label]) <unused-vector>
#figure(sample(), caption: [Referenced figure]) <linked-vector>

Text referencing @linked-vector.
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["figure_SEQ"] == 2 and result.audit["caption_REF"] == 1
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
        bookmark_name = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}name"
        bookmarks = document.xpath('//*[local-name()="bookmarkStart"]')
        assert "_unused_vector" in {bookmark.get(bookmark_name) for bookmark in bookmarks}
