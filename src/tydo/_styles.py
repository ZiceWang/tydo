"""Word typography and paragraph styling."""

import re

from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from docx.text.paragraph import Paragraph

from ._fonts import DEFAULT_FAMILY, DEFAULT_SIZE, set_font_families
from ._xml import W as NS
from ._xml import element as el


def _configure_general_styles(doc, paragraph_style=None):
    defaults = doc.styles.element.find("w:docDefaults/w:rPrDefault/w:rPr", NS)
    if defaults is not None:
        set_font_families(defaults, DEFAULT_FAMILY, DEFAULT_FAMILY)
    par_cfg = paragraph_style or {}
    par_justify = bool(par_cfg.get("justify"))
    par_indent = float(par_cfg.get("first_line_indent") or 0)
    par_indent_all = bool(par_cfg.get("indent_all"))
    body_names = ("Normal", "Body Text", "First Paragraph", "Compact", "Bibliography")
    heading_names = tuple(f"Heading {level}" for level in range(1, 10))
    for name in (*body_names, "Title", *heading_names, "Caption", "Footnote Text"):
        if name not in doc.styles:
            continue
        style = doc.styles[name]
        set_font_families(style.element.get_or_add_rPr(), DEFAULT_FAMILY, DEFAULT_FAMILY)
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.font.size = Pt(DEFAULT_SIZE)
        if name not in (*body_names, "Title", *heading_names):
            continue
        paragraph = style.paragraph_format
        if name in ("Normal", "Body Text", "First Paragraph"):
            paragraph.alignment = (
                WD_ALIGN_PARAGRAPH.JUSTIFY if par_justify else WD_ALIGN_PARAGRAPH.LEFT
            )
            apply_indent = (
                par_indent > 0 and (name != "First Paragraph" or par_indent_all)
            )
            paragraph.first_line_indent = Pt(par_indent if apply_indent else 0)
        else:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph.first_line_indent = Pt(0)
        paragraph.space_before = Pt(0)
        paragraph.space_after = Pt(0 if name == "Compact" else DEFAULT_SIZE * 0.75)
        paragraph.line_spacing = 1.0
        if name in body_names:
            continue
        if name == "Title":
            scale, above, below = 1.7, 1.125 * 1.7, 0.75 * 1.7
        else:
            level = heading_names.index(name) + 1
            scale = {1: 1.4, 2: 1.2}.get(level, 1)
            above, below = (1.8 if level == 1 else 1.44), 0.75
        style.font.size = Pt(round(DEFAULT_SIZE * scale * 2) / 2)
        style.font.bold = True
        style.font.italic = False
        style.font.small_caps = False
        paragraph.space_before = Pt(DEFAULT_SIZE * above)
        paragraph.space_after = Pt(DEFAULT_SIZE * below)
        paragraph.keep_with_next = True
        paragraph.keep_together = True


def configure_styles(doc, xlxb, general, paragraph_style=None):
    # Fonts and spacing use widely available Windows academic fonts.
    body_size = 10.5 if xlxb else 10
    body_indent = 21 if xlxb else 20
    body_spacing = 1.0

    def _style_by_name(name):
        for st in doc.styles:
            if st.name == name:
                return st
        for st in doc.styles:
            if st.style_id == name:
                return st
        return None

    highlight = _style_by_name("Typst Highlight")
    if highlight is not None and highlight.type == WD_STYLE_TYPE.CHARACTER:
        highlight.font.highlight_color = WD_COLOR_INDEX.YELLOW
        # Some renderers only honor highlight when it is on the run itself.
        for prop in doc.element.body.xpath(".//w:rPr"):
            style = prop.find(qn("w:rStyle"))
            if style is not None and style.get(qn("w:val")) == highlight.style_id:
                prop.get_or_add_highlight().val = WD_COLOR_INDEX.YELLOW
    if general:
        _configure_general_styles(doc, paragraph_style)
    academic_styles = [
        "Normal",
        "Body Text",
        "First Paragraph",
        "Title",
        "Subtitle",
        "Caption",
        "Bibliography",
        "Heading 1",
        "Heading 2",
        "Heading 3",
        "Heading 4",
        "Footnote Text",
        "Footnote Reference",
    ]
    for name in [] if general else academic_styles:
        s = _style_by_name(name)
        if s is None:
            continue
        s.font.name = "Times New Roman"
        s.font.size = Pt(body_size)
        s.font.color.rgb = RGBColor(0, 0, 0)
        pr = s.element.get_or_add_rPr()
        fonts = pr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = el("w:rFonts")
            pr.insert(0, fonts)
        fonts.set(qn("w:eastAsia"), "SimSun")
        if hasattr(s, "paragraph_format"):
            s.paragraph_format.space_after = Pt(3)
            s.paragraph_format.line_spacing = body_spacing
    for name in [] if general else ["Normal", "Body Text", "First Paragraph"]:
        s = _style_by_name(name)
        if s is None:
            continue
        f = s.paragraph_format
        f.first_line_indent = Pt(body_indent)
        f.space_before = Pt(0)
        f.space_after = Pt(2 if xlxb else 0)
    # Nominal IEEEtran 1.8b conference skips vs Acta Psychologica Sinica (xlxb).
    if xlxb:
        heading_spacing = {
            "Heading 1": (9, 5),
            "Heading 2": (6, 3),
            "Heading 3": (4, 2),
            "Heading 4": (3, 1),
        }
        heading_cfg = {
            "Heading 1": dict(
                size=14,
                bold=False,
                italic=False,
                small_caps=False,
                align=WD_ALIGN_PARAGRAPH.LEFT,
                ea="SimSun",
            ),
            "Heading 2": dict(
                size=10.5,
                bold=False,
                italic=False,
                small_caps=False,
                align=WD_ALIGN_PARAGRAPH.LEFT,
                ea="SimHei",
            ),
            "Heading 3": dict(
                size=10.5,
                bold=False,
                italic=False,
                small_caps=False,
                align=WD_ALIGN_PARAGRAPH.LEFT,
                ea="SimHei",
            ),
            "Heading 4": dict(
                size=10.5,
                bold=False,
                italic=False,
                small_caps=False,
                align=WD_ALIGN_PARAGRAPH.LEFT,
                ea="SimHei",
            ),
        }
    else:
        heading_spacing = {
            "Heading 1": (6.75, 3.15),
            "Heading 2": (6.75, 3.15),
            "Heading 3": (0, 0),
            "Heading 4": (0, 0),
        }
        heading_cfg = {
            "Heading 1": dict(
                size=11,
                bold=True,
                italic=False,
                small_caps=True,
                align=WD_ALIGN_PARAGRAPH.CENTER,
                ea="SimHei",
            ),
            "Heading 2": dict(
                size=10.5,
                bold=True,
                italic=True,
                small_caps=False,
                align=WD_ALIGN_PARAGRAPH.LEFT,
                ea="KaiTi",
            ),
            "Heading 3": dict(
                size=10.5,
                bold=True,
                italic=True,
                small_caps=False,
                align=WD_ALIGN_PARAGRAPH.LEFT,
                ea="KaiTi",
            ),
            "Heading 4": dict(
                size=10.5,
                bold=True,
                italic=True,
                small_caps=False,
                align=WD_ALIGN_PARAGRAPH.LEFT,
                ea="KaiTi",
            ),
        }
    for name, hcfg in ({} if general else heading_cfg).items():
        s = _style_by_name(name)
        if s is None:
            continue
        s.font.bold = hcfg["bold"]
        s.font.size = Pt(hcfg["size"])
        s.font.italic = hcfg["italic"]
        s.font.small_caps = hcfg["small_caps"]
        before, after = heading_spacing[name]
        s.paragraph_format.space_before = Pt(before)
        s.paragraph_format.space_after = Pt(after)
        s.paragraph_format.keep_with_next = True
        s.paragraph_format.alignment = hcfg["align"]
        s.element.get_or_add_rPr().find(qn("w:rFonts")).set(qn("w:eastAsia"), hcfg["ea"])
    if not general and (s := _style_by_name("Title")) is not None:
        s.font.size = Pt(20 if xlxb else 17)
    if not general and (s := _style_by_name("Subtitle")) is not None:
        s.font.size = Pt(13 if xlxb else 10.5)
    if not general and (s := _style_by_name("Caption")) is not None:
        s.font.size = Pt(9)
        s.font.italic = False
    if not general and (s := _style_by_name("Bibliography")) is not None:
        s.font.size = Pt(9 if xlxb else 8.5)
    if not general and (s := _style_by_name("Footnote Text")) is not None:
        s.font.size = Pt(9)
        s.paragraph_format.space_before = Pt(0)
        s.paragraph_format.space_after = Pt(0)
    if (s := _style_by_name("Hyperlink")) is not None:
        s.font.color.rgb = RGBColor(0, 0, 0)
        if not general:
            s.font.underline = False
    return heading_cfg, heading_spacing


def format_headings(doc, heading_cfg, heading_spacing, general, xlxb):
    # Pandoc maps HTML h2/h3/h4 to Word Heading 2/3/4; normalize the outline.
    heading_remap = {f"Heading {i}": f"Heading {i - 1}" for i in range(2, 7)}
    for p in doc.paragraphs:
        if p.style.name in heading_remap and heading_remap[p.style.name] in doc.styles:
            p.style = heading_remap[p.style.name]
        if general:
            if p.style.name == "Title" or p.style.name.startswith("Heading "):
                previous = p._p.getprevious()
                if previous is None or any(
                    node.get(qn("w:type")) in ("page", "column")
                    for node in previous.iter(qn("w:br"))
                ):
                    p.paragraph_format.space_before = Pt(0)
                elif previous.tag == qn("w:p"):
                    prior = Paragraph(previous, doc)
                    before = p.style.paragraph_format.space_before or 0
                    after = prior.paragraph_format.space_after
                    if after is None:
                        after = prior.style.paragraph_format.space_after or 0
                    # Typst collapses adjacent block gaps to the larger one.
                    p.paragraph_format.space_before = max(0, before - after)
            toc_level = re.fullmatch(r"toc (\d)", p.style.name, re.IGNORECASE)
            if toc_level:
                p.paragraph_format.left_indent = Pt(14 * (int(toc_level[1]) - 1))
                p.paragraph_format.space_after = Pt(3)
            continue
        if p.style.name.startswith("Heading"):
            p.paragraph_format.first_line_indent = Pt(0)
            before, after = heading_spacing.get(p.style.name, (0, 0))
            hcfg = heading_cfg.get(p.style.name, heading_cfg["Heading 3"])
            # LaTeX does not add another before-skip for consecutive headings.
            prior = p._p.getprevious()
            if not xlxb and prior is not None and prior.tag == qn("w:p"):
                prior_style = prior.find("w:pPr/w:pStyle", NS)
                if prior_style is not None and prior_style.get(qn("w:val"), "").startswith(
                    "Heading"
                ):
                    before = 0
            p.paragraph_format.space_before = Pt(before)
            p.paragraph_format.space_after = Pt(after)
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.keep_together = True
            p.alignment = hcfg["align"]
            for r in p.runs:
                r.font.size = Pt(hcfg["size"])
                r.bold = hcfg["bold"]
                r.italic = hcfg["italic"]
                r.font.small_caps = hcfg["small_caps"]
                rpr = r._r.get_or_add_rPr()
                rf = rpr.find(qn("w:rFonts"))
                if rf is None:
                    rf = el("w:rFonts")
                    rpr.insert(0, rf)
                rf.set(qn("w:eastAsia"), hcfg["ea"])
        else:
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY


def format_front(doc, has_explicit_front, general, *, source_front=False):
    paras = doc.paragraphs
    front = []
    summary_labels = ("Abstract.", "Keywords", "摘要", "摘　要", "关键词", "分类号")
    if not general and not has_explicit_front:
        for p in paras:
            if p.style.name == "Heading 1" or p.text.startswith(
                (*summary_labels, "TWFIGSTART", "TWSECSTART")
            ):
                break
            if p.text.strip():
                front.append(p)
        for i, p in enumerate(front):
            p.style = ["Title", "Subtitle", "Normal"][min(i, 2)]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.keep_with_next = True
        if front:
            front[0].paragraph_format.space_after = Pt(7)
    for p in paras:
        if not general and not source_front and p.text.startswith(summary_labels):
            p.paragraph_format.first_line_indent = Pt(0)
    return front


def format_body(doc, single_sec_nodes, figure_nodes, general, xlxb):
    bib_titles = {"参考文献", "references", "bibliography"}
    in_bib = False
    all_paras = doc.paragraphs
    for idx, p in enumerate(all_paras):
        if p._p in single_sec_nodes or p.text.startswith(("TWSECSTART", "TWSECEND", "TWPAGEBREAK")):
            in_bib = False
        elif p.style.name == "Heading 1":
            clean_title = re.sub(r"^[\d.\sⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩIVX]+", "", p.text).strip().lower()
            in_bib = clean_title in bib_titles
        if not general and (
            re.match(r"^\[\d+\]", p.text)
            or (in_bib and p.text.strip() and not p.style.name.startswith("Heading"))
        ):
            bib_indent = 18 if xlxb else 12
            p.style = "Bibliography"
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.left_indent = Pt(bib_indent)
            p.paragraph_format.first_line_indent = Pt(-bib_indent)
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.line_spacing = 1.08 if xlxb else 1.0
            # Keep English + [Chinese] bilingual pairs together cleanly.
            nxt = all_paras[idx + 1] if idx + 1 < len(all_paras) else None
            is_followed_by_zh = (
                nxt is not None
                and nxt._p not in single_sec_nodes
                and nxt.text.lstrip().startswith("[")
                and not re.match(r"^\[\d+\]", nxt.text.lstrip())
            )
            if is_followed_by_zh:
                p.paragraph_format.space_after = Pt(0.5)
                p.paragraph_format.keep_with_next = True
            else:
                p.paragraph_format.space_after = Pt(3 if xlxb else 2)
            numpr = p._p.get_or_add_pPr().find(qn("w:numPr"))
            if numpr is not None:
                p._p.get_or_add_pPr().remove(numpr)
            # Override inherited list numbering as well.
            numpr = el("w:numPr")
            numpr.append(el("w:numId", val="0"))
            p._p.get_or_add_pPr().append(numpr)
        if (
            p.style.name in ("Caption", "Image Caption", "Table Caption")
            or p.style.style_id == "Caption"
        ):
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.keep_together = True
            if xlxb:
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(2)
                for r in p.runs:
                    r.font.size = Pt(7.5)
        if p._p.xpath(".//w:drawing"):
            p.paragraph_format.first_line_indent = Pt(0)
            if p._p not in figure_nodes:
                p.paragraph_format.keep_with_next = True


def disable_grid_snapping(body):
    # CJK grid snapping can override single spacing and greatly inflate pagination.
    for p in body.xpath(".//w:p"):
        pr = p.find(qn("w:pPr"))
        if pr is None:
            pr = el("w:pPr")
            p.insert(0, pr)
        pr.append(el("w:snapToGrid", val="0"))
    for grid in body.xpath(".//w:docGrid"):
        grid.getparent().remove(grid)


def configure_word_defaults(doc, body):
    settings = doc.settings.element
    settings.append(el("w:updateFields", val="true"))
    notes = settings.find(qn("w:footnotePr"))
    if notes is None:
        notes = el("w:footnotePr")
        settings.append(notes)
    restart = notes.find(qn("w:numRestart"))
    if restart is None:
        restart = el("w:numRestart")
        notes.append(restart)
    restart.set(qn("w:val"), "continuous")
    start = notes.find(qn("w:numStart"))
    if start is None:
        start = el("w:numStart")
        notes.insert(0, start)
    start.set(qn("w:val"), "1")
    # Pandoc's template restarts footnotes in each section. Full-width blocks create
    # extra sections, so let the document-wide continuous numbering take precedence.
    for local in body.xpath(".//w:sectPr/w:footnotePr"):
        local.getparent().remove(local)
    compat = settings.find(qn("w:compat"))
    if compat is None:
        compat = el("w:compat")
        settings.append(compat)
    if compat.find(qn("w:footnoteLayoutLikeWW8")) is None:
        compat.append(el("w:footnoteLayoutLikeWW8"))
