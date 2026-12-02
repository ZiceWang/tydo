"""End-to-end CLI regressions with Typst and Pandoc."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1] / "examples"
NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
}


def W(key):
    return "{" + NS["w"] + "}" + key


def convert(source, target, *args):
    result = subprocess.run(
        [sys.executable, "-m", "tydo", "--input", str(source), "--output", str(target), *args],
        capture_output=True,
        encoding="utf-8",
    )
    if result.returncode:
        raise AssertionError(result.stderr)
    summary = json.loads(result.stdout)
    assert Path(summary["output"]) == target.resolve()
    assert Path(summary["report"]) == target.with_suffix(".audit.json").resolve()
    with ZipFile(target) as z:
        xml = E.fromstring(z.read("word/document.xml"))
    report = json.loads(target.with_suffix(".audit.json").read_text(encoding="utf-8"))
    assert report["missing_targets"] == []
    return xml, report


def fields(xml):
    return xml.xpath("//w:fldSimple/@w:instr", namespaces=NS)


def test_cli_color_modes_keep_the_same_help_text():
    def help_output(*options):
        return subprocess.check_output(
            [sys.executable, "-m", "tydo", "--help", *options],
            env={**os.environ, "NO_COLOR": "1", "TERM": "dumb"},
            encoding="utf-8",
        )

    plain = help_output()
    colored = help_output("--color", "always")
    assert "\x1b[" not in plain
    assert "\x1b[" in colored
    assert re.sub(r"\x1b\[[0-9;]+m", "", colored) == plain == help_output("--color", "never")


def test_original_paper(tmp_path):
    work = tmp_path
    # Regression: the original paper must keep every math token and its numbered refs.
    original, report = convert(ROOT / "paper.typ", work / "original.docx")
    assert (report["omml"], report["equation_SEQ"], report["equation_REF"]) == (30, 10, 16)
    assert (report["figure_SEQ"], report["table_SEQ"], report["caption_REF"]) == (1, 2, 5)
    assert report["columns"] == ["1", "2"]
    assert len(original.xpath('//w:p[w:pPr/w:pStyle/@w:val="Bibliography"]', namespaces=NS)) == 3
    with ZipFile(ROOT / "paper-editable.docx") as z:
        reference = E.fromstring(z.read("word/document.xml"))
    assert original.xpath("//m:t/text()", namespaces=NS) == reference.xpath(
        "//m:t/text()", namespaces=NS
    )


def test_wide_figure_and_table(tmp_path):
    work = tmp_path
    # A wide image/table must actually use a wider native geometry, with caption fields.
    demo, report = convert(ROOT / "paper-features.typ", work / "demo.docx")
    assert report["wide_figures"] == 1 and report["wide_tables"] == 1
    assert report["columns"] == ["1", "2", "1", "2", "1", "2"]
    assert (report["omml"], report["equation_SEQ"], report["footnotes"]) == (2, 1, 1)
    assert (report["figure_SEQ"], report["table_SEQ"], report["caption_REF"]) == (2, 1, 11)
    widths = [int(x) for x in demo.xpath("//wp:inline/wp:extent/@cx", namespaces=NS)]
    assert len(widths) == 2 and widths[0] > widths[1] * 1.9
    table = next(
        t
        for t in demo.xpath("//w:body/w:tbl", namespaces=NS)
        if len(t.findall("w:tblGrid/w:gridCol", NS)) == 7
    )
    assert int(table.find("w:tblPr/w:tblW", NS).get(W("w"))) > 9800
    assert len(table.findall("w:tr/w:trPr/w:tblHeader", NS)) == 1
    body = demo.find("w:body", NS)
    caption = next(
        n
        for n in body
        if "TWCAP" not in "".join(n.itertext())
        and n.xpath('.//w:fldSimple[contains(@w:instr,"SEQ Table")]', namespaces=NS)
    )
    assert body.index(caption) < body.index(table)
    assert not demo.xpath("//w:sectPr/w:footnotePr", namespaces=NS)


def test_imported_macros_and_column_options(tmp_path):
    work = tmp_path
    # A second document, arbitrary path with spaces, an imported macro, unlabeled
    # wide figure, unnumbered math, a counter reset and native footnotes.
    shutil.copyfile(ROOT / "risk-curve.png", work / "asset.png")
    (work / "figures.typ").write_text(
        """#let wide(body, caption: none) = figure(body,
      scope: "parent", placement: top, caption: caption)
""",
        encoding="utf-8",
    )
    source = work / "independent paper.typ"
    source.write_text(
        """#import "figures.typ": wide
#set document(title: "Independent converter test", author: "Test author")
#metadata("ieee") <tw-docx-profile>
#set text(font: ("Times New Roman", "SimSun"), size: 10pt)
#set math.equation(numbering: "1")
Independent converter test

Test subtitle

Test author

= Methods
#math.equation(block: true, numbering: none)[$a=b.$]
$ x = y + 1. $ <eq-first>
#counter(math.equation).update(4)
$ z = x + 1. $ <eq-reset>
See @eq-first and @eq-reset. #footnote[First native footnote.]
#wide(image("asset.png", width: 100%), caption: [An unlabeled wide figure with $x$.])
After the full-width section. #footnote[Second native footnote.]
#figure(image("asset.png", width: 30%), numbering: none)
""",
        encoding="utf-8",
    )
    independent, report = convert(source, work / "independent.docx")
    assert report["equation_SEQ"] == 2 and report["equation_REF"] == 2 and report["footnotes"] == 2
    assert report["wide_figures"] == 1 and report["figure_SEQ"] == 1, report
    assert any("\\r 5" in value for value in fields(independent))
    assert len(independent.xpath("//m:oMath", namespaces=NS)) == 4
    assert "Independent converter test" in "".join(independent.xpath("//w:t/text()", namespaces=NS))
    # Parent-scope objects are ordinary full-width content in a single-column export.
    single, report = convert(source, work / "single.docx", "--columns", "1", "--margin-mm", "20")
    assert report["columns"] == ["1"]
    assert int(single.xpath("//wp:inline/wp:extent/@cx", namespaces=NS)[0]) <= 170 * 36000
    # Page mode changes the wide section's start policy, rather than adding manual
    # line breaks into the source text.
    paged, report = convert(source, work / "paged.docx", "--wide-placement", "page")
    assert "nextPage" in paged.xpath("//w:sectPr/w:type/@w:val", namespaces=NS)


def test_xlxb_profile(tmp_path):
    work = tmp_path
    # Acta Psychologica Sinica (xlxb) profile: Heading 4 -> 3, author-year bilingual
    # references, leading single-page cover/contributions and trailing single-page abstract.
    xlxb_src = work / "xlxb_paper.typ"
    xlxb_src.write_text(
        """#set document(title: "心理学论文测试", author: "测试作者")
#set text(font: ("Times New Roman", "SimSun"), size: 10.5pt, lang: "zh", region: "CN")
#set heading(numbering: "1.1")
#let tw(role, body) = context if target() == "html" { html.elem("div", attrs: ("data-tw": role), body) } else { body }
#tw("cover-page")[
  #tw("cover-subtitle")[心理学期末结业作业]
  #tw("cover-title")[心理学论文测试]
  #tw("cover-date")[2026 年 12 月]
]
#tw("contributions-page")[
  #tw("contributions-title")[小组分工]
  #table(columns: 3, table.header([姓名], [学号], [任务]), [成员], [1], [分析])
]
#context if target() == "html" { html.elem("div", attrs: ("data-tw": "page-break"))[] }
#context if target() == "html" {
  html.elem("div", attrs: ("data-tw-journal": "100", "data-year": "2026", "data-volume": "1", "data-issue": "2"))[
    #html.elem("div", attrs: (class: "name"))[心理学报]
    #html.elem("div", attrs: (class: "english"))[Acta Psychologica Sinica]
    #html.elem("div", attrs: (class: "doi"))[DOI]
    #html.elem("div", attrs: (class: "cstr"))[CSTR]
    #html.elem("div", attrs: (class: "running"))[心理学论文测试]
  ]
}
#tw("front-title")[心理学论文测试]
#tw("noindent")[*摘　要*　测试摘要。]
= 引言
正文内容。
== 研究设计
=== 研究流程
子流程说明，见 @fig-flow。
#figure([实验说明 → 正式实验], kind: image, caption: [流程示例]) <fig-flow>
#heading(numbering: none)[参考文献]
#tw("bib-entry")[Zhuang, J., & Zhou, X. L. (2001). Word length effect. _Acta Psychologica Sinica, 33_, 214–218.]
#tw("bib-zh")[[庄捷, 周晓林. (2001). 言语产生中的词长效应. _心理学报, 33_, 214–218.]]
#tw("single-page")[
  #tw("en-title")[English Title]
  #tw("en-heading")[*Abstract*]
  English abstract body.
]
""",
        encoding="utf-8",
    )
    xlxb_doc, xlxb_report = convert(xlxb_src, work / "xlxb.docx")
    assert xlxb_report["layout"]["profile"] == "xlxb"
    assert xlxb_report["columns"] == ["1", "1", "1", "2", "1"], xlxb_report
    sections = xlxb_doc.xpath("//w:sectPr", namespaces=NS)
    assert [s.find("w:type", NS).get(W("val")) for s in sections] == [
        "nextPage",
        "nextPage",
        "nextPage",
        "continuous",
        "nextPage",
    ]
    assert sections[2].find("w:pgNumType", NS).get(W("start")) == "100"
    assert sections[0].find("w:footerReference", NS) is not None
    assert sections[1].find("w:footerReference", NS) is not None
    with ZipFile(work / "xlxb.docx") as package:
        cover_footer = E.fromstring(package.read("word/footer1.xml"))
    assert cover_footer.xpath("//w:snapToGrid/@w:val", namespaces=NS) == ["0"]
    assert sections[2].find("w:titlePg", NS) is not None
    assert len(xlxb_doc.xpath("//w:body/w:tbl", namespaces=NS)) == 1
    assert not xlxb_doc.xpath('//w:br[@w:type="page"]', namespaces=NS)
    diagram = xlxb_doc.xpath(
        '//w:body/w:p[contains(., "实验说明") and contains(., "正式实验")]', namespaces=NS
    )[0]
    assert diagram.find("w:pPr/w:keepNext", NS).get(W("val"), "1") == "1"
    caption = diagram.getnext()
    assert caption.xpath('./w:fldSimple[contains(@w:instr,"SEQ Figure")]', namespaces=NS)
    assert xlxb_report["caption_REF"] == 1
    p_styles = xlxb_doc.xpath("//w:p/w:pPr/w:pStyle/@w:val", namespaces=NS)
    assert "Heading3" in p_styles and "Bibliography" in p_styles, p_styles
    bib_ps = xlxb_doc.xpath('//w:p[w:pPr/w:pStyle/@w:val="Bibliography"]', namespaces=NS)
    assert len(bib_ps) == 2
    assert all(p.find("w:pPr/w:ind", NS).get(W("hanging")) == "360" for p in bib_ps)


def test_general_document_structure(tmp_path):
    work = tmp_path
    # A plain Typst article, with no academic template or data-tw hints.
    general_src = work / "general.typ"
    general_src.write_text(
        """Opening body text.

#title[Native title]
#outline(depth: 2)
= First <first-heading>

#underline[Underlined] #highlight[Highlighted] #strike[Struck] H#sub[2]O.

- Outer
  + Nested item

/ Term: Definition

#quote(block: true)[Quoted paragraph.]

```text
two lines
  with indent
```

#table(
  columns: 3,
  table.header(table.cell(colspan: 3)[Group], [A], [B], [C]),
  table.cell(rowspan: 2)[Spanning row], [One], [Two],
  [Three], [Four],
)

== Second <second-heading>

[1] This is a body paragraph.

#set math.equation(numbering: "Eq. I")
$ x = y + 1 $ <custom-eq>
See @custom-eq.

#table(columns: 1)[#math.equation(block: true, numbering: "(1)")[$u = v$] <inside-eq>]
See @inside-eq.
""",
        encoding="utf-8",
    )
    general_path = work / "general.docx"
    general_doc, general_report = convert(general_src, general_path, "--strict")
    assert general_report["layout"]["source"] == "typst-paged"
    assert general_report["columns"] == ["1"] and general_report["static_equations"] == 1
    assert general_report["omml"] == 2 and general_report["equation_REF"] == 1
    assert not general_report["typst_diagnostics"]
    paras = general_doc.xpath("//w:body/w:p", namespaces=NS)
    text_and_style = {
        "".join(n.xpath(".//w:t/text()", namespaces=NS)): n.xpath(
            "./w:pPr/w:pStyle/@w:val", namespaces=NS
        )
        for n in paras
    }
    assert text_and_style["Native title"] == ["Title"]
    assert text_and_style["Opening body text."] != ["Title"]
    assert text_and_style["[1] This is a body paragraph."] != ["Bibliography"]
    assert text_and_style["First"] == ["Heading1"]
    assert "SourceCode" in [style for styles in text_and_style.values() for style in styles]
    assert general_doc.xpath(
        '//w:p[w:pPr/w:pStyle/@w:val="TOC2"]/w:hyperlink/@w:anchor', namespaces=NS
    ) == ["_second_heading"]
    assert general_doc.xpath('//w:numPr/w:ilvl[@w:val="1"]', namespaces=NS)
    for property_name in ("u", "strike", "vertAlign"):
        assert general_doc.xpath(f"//w:rPr/w:{property_name}", namespaces=NS)
    with ZipFile(general_path) as z:
        styles = E.fromstring(z.read("word/styles.xml"))
    assert styles.xpath(
        '//w:style[w:name/@w:val="Typst Highlight"]//w:highlight/@w:val', namespaces=NS
    ) == ["yellow"]
    assert general_doc.xpath(
        '//w:r[w:t="Highlighted"]/w:rPr/w:highlight/@w:val', namespaces=NS
    ) == ["yellow"]
    merged = general_doc.xpath("//w:body/w:tbl", namespaces=NS)[0]
    assert len(merged.xpath("./w:tr/w:trPr/w:tblHeader", namespaces=NS)) == 2
    widths = [int(w) for w in merged.xpath("./w:tblGrid/w:gridCol/@w:w", namespaces=NS)]
    merged_width = int(
        merged.xpath('.//w:tcPr[w:gridSpan/@w:val="3"]/w:tcW/@w:w', namespaces=NS)[0]
    )
    assert abs(merged_width - sum(widths)) <= 1
    assert merged.xpath(".//w:vMerge/@w:val", namespaces=NS) == ["restart", "continue"]
    assert general_doc.xpath(
        '//w:bookmarkStart[@w:name="_custom_eq"]/following-sibling::w:r/w:t[. = "Eq. I"]',
        namespaces=NS,
    )
    assert general_doc.xpath(
        '//w:hyperlink[@w:anchor="_custom_eq"]//w:t[contains(., "Equation")]', namespaces=NS
    )
    assert general_doc.xpath(
        '//w:tbl[w:tr/w:tc//w:bookmarkStart/@w:name="_inside_eq"]//m:oMath', namespaces=NS
    )


def test_source_layout_is_reproducible(tmp_path):
    work = tmp_path
    # The source layout is explicit, but only after applying an imported template.
    (work / "geometry.typ").write_text(
        """#let geometry(body) = {
  set page(paper: "us-letter", flipped: true, columns: 2,
    margin: (left: 19mm, right: 31mm, top: 22mm, bottom: 25mm),
    numbering: "1", number-align: top + right)
  set columns(gutter: 9mm)
  counter(page).update(20)
  body
}
""",
        encoding="utf-8",
    )
    layout_src = work / "imported-layout.typ"
    layout_src.write_text(
        """#import "geometry.typ": geometry
#show: geometry
= First
Body before page break.
#pagebreak()
= Second
Body after page break.
""",
        encoding="utf-8",
    )
    layout_path = work / "imported-layout.docx"
    layout_doc, layout_report = convert(layout_src, layout_path, "--strict")
    assert layout_report["columns"] == ["2"]
    assert layout_report["layout"]["recovered_page_breaks"] == 1
    assert not layout_report["layout"]["issues"]
    assert all(d["status"] == "mapped" for d in layout_report["typst_diagnostics"])
    section = layout_doc.find("w:body/w:sectPr", NS)
    size = section.find("w:pgSz", NS)
    assert (size.get(W("w")), size.get(W("h")), size.get(W("orient"))) == (
        "15840",
        "12240",
        "landscape",
    )
    margins = section.find("w:pgMar", NS)
    for edge, mm in {"left": 19, "right": 31, "top": 22, "bottom": 25}.items():
        assert abs(int(margins.get(W(edge))) - mm / 25.4 * 1440) <= 1
    assert abs(int(section.find("w:cols", NS).get(W("space"))) - 9 / 25.4 * 1440) <= 1
    assert section.find("w:pgNumType", NS).get(W("start")) == "20"
    assert section.find("w:headerReference", NS) is not None
    assert len(layout_doc.xpath('//w:br[@w:type="page"]', namespaces=NS)) == 1
    stable_path = work / "same-layout.docx"
    convert(layout_src, stable_path, "--strict")
    assert stable_path.read_bytes() == layout_path.read_bytes()


def test_layout_loss_diagnostics(tmp_path):
    work = tmp_path
    loss_src = work / "layout.typ"
    loss_src.write_text("Before\n#pagebreak(weak: true)\nAfter\n", encoding="utf-8")
    loss_path = work / "layout.docx"
    _, loss_report = convert(loss_src, loss_path, "--style", "general")
    [warning] = loss_report["typst_diagnostics"]
    assert (
        warning["line"] == 2
        and "pagebreak" in warning["message"]
        and warning["status"] == "unmapped"
    )
    previous = loss_path.read_bytes()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "tydo",
            "--input",
            str(loss_src),
            "--output",
            str(loss_path),
            "--style",
            "general",
            "--strict",
        ],
        capture_output=True,
        encoding="utf-8",
    )
    assert result.returncode and "pagebreak" in result.stderr
    assert loss_path.read_bytes() == previous
    loss_src.write_text(
        """#show pagebreak: it => context if target() == "html" {
  html.elem("div", attrs: ("data-tw": "page-break"))[]
} else { it }
Before
#pagebreak()
After
""",
        encoding="utf-8",
    )
    bridged, _ = convert(loss_src, loss_path, "--style", "general", "--strict")
    assert len(bridged.xpath('//w:br[@w:type="page"]', namespaces=NS)) == 1

    loss_src.write_text(
        """#set page(header: context [Custom header #counter(page).display()], margin: 20mm, columns: 5)
Body for the unsupported layout fixture.
""",
        encoding="utf-8",
    )
    _, loss_report = convert(loss_src, loss_path)
    assert {issue["feature"] for issue in loss_report["layout"]["issues"]} == {"columns", "header"}
    assert loss_report["columns"] == ["1"]


def test_composite_stress_fixture(tmp_path):
    work = tmp_path
    # Exercise interacting features in one document, then increase the table volume.
    stress_src = ROOT / "stress.typ"
    stress, stress_report = convert(
        stress_src, work / "stress.docx", "--strict", "--typst-input", "rows=480"
    )
    assert stress_report["columns"] == ["3", "1", "3", "1", "3"]
    assert stress_report["layout"]["recovered_column_breaks"] == 1
    assert stress_report["layout"]["recovered_page_breaks"] == 1
    assert stress_report["footnotes"] == 3 and stress_report["omml"] == 4
    assert stress_report["equation_REF"] == 1 and stress_report["static_equations"] == 1
    assert stress_report["wide_figures"] == 1 and stress_report["wide_tables"] == 1
    assert stress.xpath("//w:br/@w:type", namespaces=NS) == ["column", "page"]
    first_section = stress.xpath("(.//w:sectPr)[1]", namespaces=NS)[0]
    assert first_section.xpath("./w:type/@w:val", namespaces=NS) in ([], ["nextPage"])
    assert first_section.find("w:pgNumType", NS).get(W("start")) == "7"
    all_text = stress.xpath("//w:t/text()", namespaces=NS)
    assert [t for t in all_text if t.startswith("CASE-")] == [f"CASE-{i}" for i in range(1, 481)]
    assert any("Final sentinel" in t for t in all_text)
    assert stress.xpath(
        '//w:tbl[w:tr/w:tc//w:t="CASE-480"]/w:tr[1]/w:trPr/w:tblHeader', namespaces=NS
    )
    assert stress.xpath('//w:tbl[w:tr/w:tc//w:t="Merged group heading"]//w:vMerge', namespaces=NS)
    assert stress.xpath('//wp:docPr[@descr="Wide stress plot"]', namespaces=NS)


def test_edge_stress_fixture(tmp_path):
    work = tmp_path
    stress_src = ROOT / "stress.typ"
    edge, edge_report = convert(
        stress_src, work / "edge.docx", "--typst-input", "mode=edge", "--typst-input", "rows=12"
    )
    assert edge_report["columns"] == ["4", "1", "4", "1", "4"]
    assert edge_report["layout"]["recovered_grids"] == 4
    assert edge_report["layout"]["recovered_alignments"] == 1
    assert edge.xpath(
        '//w:p[contains(., "Right-aligned stress paragraph.")]/w:pPr/w:jc[@w:val="right"]',
        namespaces=NS,
    )
    assert edge.xpath(
        '//w:tbl[.//w:t="Left grid cell" and .//w:t="Right grid cell"]', namespaces=NS
    )
    weighted = edge.xpath('//w:tbl[.//w:t="bold label"]', namespaces=NS)[0]
    first, second = map(int, weighted.xpath("./w:tblGrid/w:gridCol/@w:w", namespaces=NS))
    assert abs(second - 3 * first) <= 3
    assert weighted.xpath('.//w:r[w:t="bold label"]/w:rPr/w:b', namespaces=NS)
    assert weighted.xpath('.//w:r[w:t="Value"]/w:rPr/w:i', namespaces=NS)
    captioned = edge.xpath('//w:tbl[.//w:t="Figure grid label"]', namespaces=NS)[0]
    assert captioned.xpath("./w:tblGrid/w:gridCol/@w:w", namespaces=NS) == [str(first), str(second)]
    assert edge_report["table_SEQ"] == 2
    assert edge.xpath(
        '//w:p[contains(., "captioned grid")]/w:fldSimple[contains(@w:instr, "REF")]', namespaces=NS
    )
    lost = [d for d in edge_report["typst_diagnostics"] if d["status"] == "unmapped"]
    assert sum(d["message"].startswith("pagebreak") for d in lost) == 2
    assert sum(d["message"].startswith("grid") for d in lost) == 1
    assert sum(d["message"].startswith("align") for d in lost) == 1
    assert edge.xpath('//w:tbl[.//w:t="Mixed A" and .//w:t="B"]', namespaces=NS)
    assert not edge.xpath('//w:t[contains(., "Grid with footer")]', namespaces=NS)
    assert {issue["feature"] for issue in edge_report["layout"]["issues"]} == {"header", "page-break-parity"}
