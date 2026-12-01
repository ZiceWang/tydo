from pathlib import PurePosixPath
from zipfile import ZipFile

from lxml import etree

from typ2docx import ConversionOptions, convert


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
