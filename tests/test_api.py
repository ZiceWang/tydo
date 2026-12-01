from zipfile import ZipFile

import pytest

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
