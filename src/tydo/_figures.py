"""Figure markers, native captions and image sizing."""

import re
from collections import Counter

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from docx.text.paragraph import Paragraph
from lxml import html

from ._fonts import FONT_STYLE_PREFIX
from ._media import picture_stories
from ._xml import W, element, field, text_run
from ._xml import element as el


def _caption_prefix(caption):
    yield caption, "text"
    for child in caption:
        if child.tag != "span" or not child.get("custom-style", "").startswith(FONT_STYLE_PREFIX):
            break
        yield child, "text"
        yield child, "tail"


def prepare_figures(tree, metadata, warnings, positions=None):
    figures = tree.xpath("//figure")
    if len(figures) != len(metadata):
        raise ValueError(
            "Figure structure differs between Typst evaluation and HTML; "
            "custom figure show rules need an HTML-compatible branch."
        )
    counts = Counter()
    records = []
    caption_positions = iter(positions or [])
    existing_ids = {re.sub(r"[^A-Za-z0-9_]", "_", ident) for ident in tree.xpath("//*[@id]/@id")}
    source_label_counts = Counter(
        re.sub(r"[^A-Za-z0-9_]", "_", entry["label"]) for entry in metadata if entry["label"]
    )
    for i, (node, meta) in enumerate(zip(figures, metadata), 1):
        if node.xpath("ancestor::figure"):
            raise ValueError("Nested figures are not supported; flatten the figure wrapper.")
        if label := meta["label"]:
            html_id = node.get("id")
            if html_id is not None and html_id != label and not re.fullmatch(r"loc-\d+", html_id):
                raise ValueError(f"Figure label mismatch: {label} / {html_id}")
            # Typst emits the ID only when a link needs it. Preserve a unique
            # unused label as a bookmark too, while keeping explicit ID checks.
            bookmark = re.sub(r"[^A-Za-z0-9_]", "_", label)
            if (
                html_id is None
                and source_label_counts[bookmark] == 1
                and bookmark not in existing_ids
            ):
                node.set("id", label)
                existing_ids.add(bookmark)
        wide = meta["scope"] == "parent" and meta["placement"] != "none"
        if meta["scope"] == "parent" and not wide:
            warnings.append("scope: parent with placement: none has no full-width effect in Typst.")
        start, end, token = (f"TWFIGSTART{i:05}", f"TWFIGEND{i:05}", f"TWCAP{i:05}")
        before, after = html.Element("p"), html.Element("p")
        before.text, after.text = start, end
        node.addprevious(before)
        node.addnext(after)
        kind = meta["kind"]
        sequence = "Table" if kind == "table" else "Figure" if kind == "image" else "Float" + str(i)
        if meta["numbered"]:
            counts[kind] += 1
        caption = node.find("figcaption")
        caption_position = next(caption_positions, None) if caption is not None else None
        if caption is not None and caption_position == "top":
            node.remove(caption)
            node.insert(0, caption)
        caption_field = False
        if caption is not None and meta["numbered"] and meta["decimal"]:
            # Only replace the prefix text. Keep links, inline math and emphasis intact.
            slots = list(_caption_prefix(caption))
            prefix = "".join(getattr(node, attribute) or "" for node, attribute in slots)
            match = re.match(r"^(\D*?)(\d+)(?=\s|[:：.]|$)", prefix)
            if match:
                expected = counts[kind]
                if int(match[2]) != expected:
                    warnings.append(
                        f"{node.get('id', i)} uses a reset/custom counter; caption stays static."
                    )
                else:
                    offset = 0
                    for part, attribute in slots:
                        value = getattr(part, attribute) or ""
                        left, right = match.start(2) - offset, match.end(2) - offset
                        offset += len(value)
                        if left >= len(value) or right <= 0:
                            continue
                        replacement = value[:left] + token if left >= 0 else ""
                        setattr(part, attribute, replacement + value[right:])
                    caption_field = True
        if caption is not None and meta["numbered"] and not caption_field:
            warnings.append(
                f"{node.get('id', i)}: caption number kept as source text (custom numbering)."
            )
        has_table = bool(node.xpath(".//table"))
        text_figure = not has_table and not node.xpath(".//img | .//svg")
        if has_table or text_figure:
            # Keep Pandoc from wrapping editable tables and text diagrams in
            # another table just to position their caption.
            node.tag = "div"
            if caption is not None:
                caption.tag = "div"
                caption.set("custom-style", "Caption")
        records.append(
            dict(
                index=i,
                start=start,
                end=end,
                token=token,
                wide=wide,
                label=node.get("id"),
                bookmark=f"tw_caption_{i:05}",
                sequence=sequence,
                number=counts[kind],
                field=caption_field,
                kind=kind,
                placement=meta["placement"],
                caption_top=caption_position == "top",
                text_figure=text_figure,
            )
        )
    return records


def figure_members(body, records):
    """Capture block membership before replacing markers with section breaks."""
    starts = {r["start"]: r for r in records}
    ends = {r["end"]: r for r in records}
    active = None
    for child in body:
        # Pandoc emits generic lxml bookmark nodes alongside python-docx nodes.
        # Clark-name iteration works on both, without their different xpath APIs.
        text = "".join(t.text or "" for t in child.iter(qn("w:t")))
        if text in starts:
            active = starts[text]
            active["start_node"], active["members"] = child, []
        elif text in ends:
            if active is not ends[text]:
                raise ValueError("Figure boundary markers became unbalanced in DOCX.")
            active["end_node"] = child
            active = None
        elif active is not None:
            active["members"].append(child)
    if any("end_node" not in r for r in records):
        raise ValueError("Pandoc lost a figure boundary marker.")
    for record in records:
        # Pandoc's DOCX writer puts Figure captions below the body. Restore the
        # evaluated Typst caption position after the writer has finished.
        if not record["caption_top"]:
            continue
        for node in record["members"]:
            text = "".join(t.text or "" for t in node.iter(qn("w:t")))
            style = node.find("w:pPr/w:pStyle", W)
            if record["token"] in text or (
                style is not None and style.get(qn("w:val")) == "Caption"
            ):
                first = next(
                    (
                        n
                        for n in record["members"]
                        if n.tag in (qn("w:p"), qn("w:tbl")) and n is not node
                    ),
                    None,
                )
                if first is not None:
                    first.addprevious(node)
                break
        record["members"].sort(key=lambda n: body.index(n))
    return {node for r in records if r["wide"] for node in r["members"]}


def restore_captions(body, records):
    book_ids = [int(x.get(qn("w:id"))) for x in body.xpath(".//w:bookmarkStart")]
    next_id = max(book_ids + [20000]) + 1
    references = {}
    for record in records:
        if not record["field"]:
            continue
        found = False
        for block in record["members"]:
            for text in block.iter(qn("w:t")):
                if record["token"] not in (text.text or ""):
                    continue
                run = text.getparent()
                if run.tag != qn("w:r"):
                    raise ValueError("Caption marker is not in a Word text run.")
                before, after = text.text.split(record["token"], 1)
                text.text = before
                properties = run.find(qn("w:rPr"))
                nodes = [
                    element("w:bookmarkStart", id=next_id, name=record["bookmark"]),
                    field(f" SEQ {record['sequence']} \\* ARABIC ", record["number"], properties),
                    element("w:bookmarkEnd", id=next_id),
                ]
                if after:
                    nodes.append(text_run(after, properties))
                for offset, node in enumerate(nodes, 1):
                    run.getparent().insert(run.getparent().index(run) + offset, node)
                next_id += 1
                found = True
                break
            if found:
                break
        if not found:
            raise ValueError(f"Caption marker lost: {record['token']}")
        if record["label"]:
            references["_" + record["label"].replace("-", "_")] = record
    count = 0
    for link in list(body.xpath(".//w:hyperlink")):
        record = references.get(link.get(qn("w:anchor")))
        if record is None:
            continue
        value = "".join(link.xpath(".//w:t/text()"))
        match = re.search(r"\d+\s*$", value)
        if not match:
            continue
        offset = 0
        for text in link.iter(qn("w:t")):
            fragment = text.text or ""
            before = match.start() - offset
            properties = text.getparent().find(qn("w:rPr"))
            if before > 0 and fragment:
                link.addprevious(text_run(fragment[:before], properties))
            if before < len(fragment):
                link.addprevious(field(f" REF {record['bookmark']} \\h ", record["number"], properties))
                break
            offset += len(fragment)
        link.getparent().remove(link)
        count += 1
    return count


def _css_image_width(value):
    number = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
    if match := re.fullmatch(rf"({number})pt", value):
        return 0, float(match[1])
    if match := re.fullmatch(rf"({number})%", value):
        return float(match[1]) / 100, 0
    if match := re.fullmatch(rf"calc\(\s*({number})%\s*([+-])\s*({number})pt\s*\)", value):
        points = float(match[3])
        return float(match[1]) / 100, points if match[2] == "+" else -points
    return None


def fit_pictures(doc, wide_nodes, column_mm, full_mm, max_height_mm, widths, warnings, section_sizes):
    remaining = widths.copy()
    for story in picture_stories(doc):
        shapes = story.pictures()
        declared = remaining.pop(story.name, [])
        if len(declared) != len(shapes):
            warnings.append(
                f"The Word picture count differs from the HTML image count in {story.name}. "
                "Fitted pictures to the current column without CSS widths."
            )
            declared = [None] * len(shapes)
        for shape, width in zip(shapes, declared, strict=True):
            _fit_picture(shape, width, wide_nodes, column_mm, full_mm, max_height_mm, warnings, section_sizes)
        if shapes:
            story.save()
    if any(remaining.values()):
        warnings.append("The HTML has footnote images but Word has no footnotes part.")


def _fit_picture(shape, width, wide_nodes, column_mm, full_mm, max_height_mm, warnings, section_sizes):
    node = shape._inline
    cell_widths = []
    while node.getparent() is not None and node.getparent().tag != qn("w:body"):
        node = node.getparent()
        if node.tag == qn("w:tc"):
            cell_width = node.find("w:tcPr/w:tcW", W)
            if cell_width is not None and cell_width.get(qn("w:type")) == "dxa":
                cell_widths.append(Mm(max(1, int(cell_width.get(qn("w:w"))) * 25.4 / 1440 - 4)))
    limit = Mm(full_mm if node in wide_nodes else column_mm)
    if node in section_sizes:
        usable_width, usable_height, _ = section_sizes[node]
        limit = Mm(usable_width)
        max_height_mm = max(1, usable_height - 25)
    if cell_widths:
        limit = min(limit, *cell_widths)
    desired = min(limit, shape.width)
    if width not in (None, "auto"):
        if css_width := _css_image_width(width):
            fraction, points = css_width
            desired = min(limit, round(limit * fraction + Pt(points)))
            if desired <= 0:
                raise ValueError("Image width must be positive.")
        else:
            warnings.append(
                f"Image width {width!r} could not be resolved. Fitted its intrinsic size to the current column."
            )
    ratio = min(desired / shape.width, Mm(max_height_mm) / shape.height)
    if abs(ratio - 1) > 0.00001:
        shape.height = round(shape.height * ratio)
        shape.width = round(shape.width * ratio)
    props = shape._inline.find(qn("wp:docPr"))
    # Pandoc carries image alt text into title/descr; preserve both attributes.
    if props is not None and not props.get("descr") and props.get("title"):
        props.set("descr", props.get("title"))


def group_figures(doc, figures, xlxb):
    for record in figures:
        record["members"] = [node for node in record["members"] if node.getparent() is not None]
    figure_nodes = {n for record in figures for n in record["members"]}
    for record in figures:
        # Join a table with its caption, but never chain every row of a long table.
        members = [n for n in record["members"] if n.tag in (qn("w:p"), qn("w:tbl"))]
        for node in members:
            if node.tag == qn("w:p"):
                p = Paragraph(node, doc)
                p.paragraph_format.keep_with_next = node is not members[-1]
                if record["text_figure"] or node.xpath(".//w:drawing"):
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p.paragraph_format.first_line_indent = Pt(0)
                    if xlxb:
                        for r in p.runs:
                            r.font.size = Pt(7.5)
            elif node is not members[-1]:
                for p in node.xpath("./w:tr[last()]//w:p"):
                    pr = p.find(qn("w:pPr"))
                    if pr is None:
                        pr = el("w:pPr")
                        p.insert(0, pr)
                    pr.append(el("w:keepNext", val="1"))
    return figure_nodes
