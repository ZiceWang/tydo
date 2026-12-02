from zipfile import ZipFile

from lxml import etree

from tydo import ConversionOptions, convert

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
    source.write_text('#set text(font: ("Georgia", "Arial"))\nFirst choice.\n', encoding="utf-8")
    audit = convert(source, options=ConversionOptions(strict=True)).audit["fonts"]
    assert audit["fallback_lists"] == 1
    assert [(entry["latin"], entry["east_asia"]) for entry in audit["character_styles"]] == [
        ("georgia", "georgia")
    ]


def test_bilingual_fallback_list_pairs_latin_and_cjk_fonts(tmp_path):
    source = tmp_path / "bilingual.typ"
    source.write_text(
        '#set text(font: ("Times New Roman", "SimSun"), size: 10pt)\nEnglish 与中文。\n',
        encoding="utf-8",
    )
    audit = convert(source, options=ConversionOptions(strict=True)).audit["fonts"]
    assert audit["fallback_lists"] == 0
    assert [(entry["latin"], entry["east_asia"]) for entry in audit["character_styles"]] == [
        ("times new roman", "simsun")
    ]


def test_default_word_styles_match_typst_and_text_uses_evaluated_size(tmp_path):
    source = tmp_path / "default.typ"
    source.write_text(
        """#title[Native title]
= First heading
Normal body.
== Second heading
#text(size: 14pt, fill: rgb("#335577"))[Larger colored text.]

#align(right)[Explicit right.]
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    with ZipFile(result.output) as package:
        styles = etree.fromstring(package.read("word/styles.xml"))
        document = etree.fromstring(package.read("word/document.xml"))
    by_id = {style.get(f"{W}styleId"): style for style in styles.iterfind(f"{W}style")}
    for name, size in (("Normal", "22"), ("Title", "37"), ("Heading1", "31"), ("Heading2", "26")):
        style = by_id[name]
        assert style.find(f"{W}pPr/{W}jc").get(f"{W}val") == "left"
        assert style.find(f"{W}rPr/{W}sz").get(f"{W}val") == size
        fonts = style.find(f"{W}rPr/{W}rFonts")
        assert fonts.get(f"{W}ascii") == "Libertinus Serif"
        assert not any(key.lower().endswith("theme") for key in fonts.attrib)
        color = style.find(f"{W}rPr/{W}color")
        assert color.attrib == {f"{W}val": "000000"}
        if name != "Normal":
            assert style.find(f"{W}rPr/{W}b") is not None
    [text_run] = [
        r for r in document.iterfind(f".//{W}r") if "Larger colored text." in "".join(r.itertext())
    ]
    rstyle = text_run.find(f"{W}rPr/{W}rStyle").get(f"{W}val")
    assert by_id[rstyle].find(f"{W}rPr/{W}sz").get(f"{W}val") == "28"
    assert by_id[rstyle].find(f"{W}rPr/{W}color").get(f"{W}val") == "335577"
    [right] = [
        p for p in document.iterfind(f".//{W}p") if "Explicit right." in "".join(p.itertext())
    ]
    assert right.find(f"{W}pPr/{W}jc").get(f"{W}val") == "right"


def test_typst_text_colors_survive_word_styles_and_native_fields(tmp_path):
    source = tmp_path / "colors.typ"
    source.write_text(
        """#let tone(hex, body) = text(fill: rgb(hex), body)
= #tone("#A02040")[Colored heading]

#tone("#147853")[Colored body] *#tone("#8F3FB7")[Colored emphasis]*
#highlight[#tone("#BF4000")[Colored highlight]].

#link("https://example.org")[Default link] and
#link("https://example.org")[#tone("#A03262")[Colored link]].

#grid(columns: 2, [Default], tone("#176076", [Colored grid]))

#figure(rect(width: 10mm, height: 8mm), caption: tone("#3F9B14", [Colored caption])) <shape>

#tone("#87501F")[See @shape.]
Note.#footnote[#tone("#2752B0")[Colored note].]

#set text(fill: rgb("#563F27"))
#figure(rect(width: 10mm, height: 8mm), caption: [Inherited color]) <second>
@second
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    assert result.audit["figure_SEQ"] == result.audit["caption_REF"] == 2
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
        notes = etree.fromstring(package.read("word/footnotes.xml"))
        styles = etree.fromstring(package.read("word/styles.xml"))
    for root, label, rgb in (
        (document, "Colored heading", "A02040"),
        (document, "Colored body", "147853"),
        (document, "Colored emphasis", "8F3FB7"),
        (document, "Colored highlight", "BF4000"),
        (document, "Colored link", "A03262"),
        (document, "Colored grid", "176076"),
        (document, "Colored caption", "3F9B14"),
        (notes, "Colored note", "2752B0"),
    ):
        [run] = [r for r in root.iter(f"{W}r") if label in "".join(r.itertext())]
        assert run.find(f"{W}rPr/{W}color").attrib == {f"{W}val": rgb}
        if label == "Colored highlight":
            assert run.find(f"{W}rPr/{W}highlight").get(f"{W}val") == "yellow"
        if label == "Colored link":
            assert run.getparent().tag == f"{W}hyperlink"
    hyperlink = styles.find(f"{W}style[@{W}styleId='Hyperlink']")
    assert hyperlink.find(f"{W}rPr/{W}color").attrib == {f"{W}val": "000000"}
    instructions = list(document.iter(f"{W}instrText"))
    first_ref = next(i for i in instructions if i.text.startswith(" REF "))
    colored_seq = next(i for i in instructions if i.text.startswith(" SEQ "))
    for instruction, rgb in ((first_ref, "87501F"), (colored_seq, "563F27")):
        assert instruction.text.endswith(r"\* CHARFORMAT ")
        code_run = instruction.getparent()
        result_run = code_run.getnext().getnext()
        assert code_run.find(f"{W}rPr/{W}color").get(f"{W}val") == rgb
        assert result_run.find(f"{W}rPr/{W}color").get(f"{W}val") == rgb


def test_transparent_text_fill_is_reported(tmp_path):
    source = tmp_path / "transparent.typ"
    source.write_text("#text(fill: red.transparentize(45%))[Alpha text.]")
    result = convert(source)
    assert result.audit["fonts"]["unsupported_fills"] == {"transparent color": 1}
    assert any("transparent color" in warning for warning in result.summary["warnings"])


def test_table_and_grid_preserve_default_alignment_and_declared_appearance(tmp_path):
    source = tmp_path / "tables.typ"
    source.write_text(
        """#set page(width: 240pt, height: 350pt, margin: 20pt)
= Tables
#table(columns: (1fr, 2fr), align: (auto, right), [Label], [Value])

#grid(
  columns: (30%, 1fr), inset: (x: 5pt, y: 7pt),
  stroke: (top: 0.5pt + luma(210), bottom: 0.5pt + luma(210)),
  align: (auto, center + horizon), grid.header([Label], [Value]), [Another], [More],
)
""",
        encoding="utf-8",
    )
    result = convert(source, options=ConversionOptions(strict=True))
    with ZipFile(result.output) as package:
        document = etree.fromstring(package.read("word/document.xml"))
    native, grid = document.iterfind(f".//{W}tbl")
    for table, widths, right_alignment in (
        (native, ["1333", "2667"], "right"),
        (grid, ["1200", "2800"], "center"),
    ):
        assert [c.get(f"{W}w") for c in table.iterfind(f"{W}tblGrid/{W}gridCol")] == widths
        row = table.find(f"{W}tr")
        assert [p.get(f"{W}val") for p in row.iterfind(f"{W}tc/{W}p/{W}pPr/{W}jc")] == [
            "left",
            right_alignment,
        ]
    native_border = native.find(f"{W}tblPr/{W}tblBorders/{W}insideV")
    assert native_border.get(f"{W}val") == "single" and native_border.get(f"{W}sz") == "8"
    grid_borders = grid.find(f"{W}tblPr/{W}tblBorders")
    assert grid_borders.find(f"{W}insideV").get(f"{W}val") == "nil"
    rule = grid_borders.find(f"{W}insideH")
    assert rule.get(f"{W}color") == "D2D2D2" and rule.get(f"{W}sz") == "4"
    margins = grid.find(f"{W}tblPr/{W}tblCellMar")
    assert margins.find(f"{W}top").get(f"{W}w") == "140"
    assert margins.find(f"{W}left").get(f"{W}w") == "100"
    assert grid.find(f"{W}tblPr/{W}tblInd").get(f"{W}w") == "100"
    assert grid.find(f"{W}tblPr/{W}tblLook").get(f"{W}firstRow") == "0"
    header_rule = grid.find(f"{W}tr/{W}tc/{W}tcPr/{W}tcBorders/{W}bottom")
    assert header_rule.get(f"{W}color") == "D2D2D2"
