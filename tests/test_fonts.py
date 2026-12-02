from zipfile import ZipFile

from lxml import etree

from typ2docx import ConversionOptions, convert

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def test_font_families_from_a_typst_function_survive_as_word_styles(tmp_path):
    source = tmp_path / "fonts.typ"
    source.write_text(
        """#set text(font: ((name: "Georgia", covers: "latin-in-cjk"), "SimHei"))
#let custom(family, body) = text(font: family, body)
= Font example
Baseline 中文. A *#custom("Arial")[local font]* and $x+1$.

#grid(columns: (1fr, 2fr), [Plain], [#custom("Consolas")[Grid font]])

#figure(rect(width: 10mm, height: 8mm), caption: [Native caption]) <shape>

See @shape.
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["omml"] == 1
    assert result.audit["figure_SEQ"] == result.audit["caption_REF"] == 1
    assert result.audit["layout"]["recovered_grids"] == 1
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
        styles = etree.fromstring(package.read("word/styles.xml"))
    by_id = {style.get(f"{W}styleId"): style for style in styles.iterfind(f"{W}style")}
    for expected_text, expected_fonts in (
        ("Baseline", ("georgia", "simhei")),
        ("中文.", ("georgia", "simhei")),
        ("local font", ("arial", "arial")),
        ("Grid font", ("consolas", "consolas")),
    ):
        [run] = [
            run
            for run in document.iterfind(f".//{W}r")
            if "".join(run.itertext()).strip() == expected_text
        ]
        style_id = run.find(f"{W}rPr/{W}rStyle").get(f"{W}val")
        fonts = by_id[style_id].find(f"{W}rPr/{W}rFonts")
        assert (fonts.get(f"{W}ascii"), fonts.get(f"{W}eastAsia")) == expected_fonts
        if expected_text == "local font":
            assert run.find(f"{W}rPr/{W}b") is not None


def test_font_audit_identifies_fallback_lists_without_explicit_script_rules(tmp_path):
    source = tmp_path / "fallback.typ"
    source.write_text('#set text(font: ("Georgia", "SimHei"))\nFirst choice.\n', encoding="utf-8")
    audit = convert(source, options=ConversionOptions(strict=True)).audit["fonts"]
    assert audit["fallback_lists"] == 1
    assert [(entry["latin"], entry["east_asia"]) for entry in audit["character_styles"]] == [
        ("georgia", "georgia")
    ]
