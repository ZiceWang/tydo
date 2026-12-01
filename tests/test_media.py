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
