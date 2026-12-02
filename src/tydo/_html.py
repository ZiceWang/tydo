"""Normalize Typst HTML before handing it to Pandoc."""

import copy
import json

from lxml import html

_CHINESE_SCRIPTS = {"CN": "Hans", "SG": "Hans", "TW": "Hant", "HK": "Hant", "MO": "Hant"}


def discard_unused_math_styles(tree):
    """Strip Typst's generated MathML style if the remaining HTML has no math."""
    if tree.find(".//math") is None:
        for style in tree.xpath("//head/style[not(@*)]"):
            css = style.text or ""
            if css.startswith("/* Alignment */\nmtable.right-align mtd,") and (
                "/* Other rules for scriptlevel, displaystyle and math-shift */" in css
            ):
                style.drop_tree()


def prepare_standard_blocks(tree, general):
    """Translate semantics that Pandoc's HTML reader would otherwise flatten."""
    language = tree.get("lang", "").split("-")
    if len(language) == 2 and language[0].lower() == "zh":
        region = language[1].upper()
        if script := _CHINESE_SCRIPTS.get(region):
            # Pandoc's Chinese dictionaries are keyed by script. Keep the source region.
            tree.set("lang", f"zh-{script}-{region}")
    for node in tree.xpath('//span[@style="text-decoration: underline"]'):
        node.tag = "u"
        node.attrib.pop("style")
    for node in tree.xpath("//mark"):
        node.tag = "span"
        node.set("custom-style", "Typst Highlight")
    for entries in tree.xpath('//section[@role="doc-bibliography"]/ul'):
        for entry in list(entries.findall("li")):
            entry.tag = "div"
            entry.set("custom-style", "Bibliography")
            entries.addprevious(entry)
        entries.drop_tree()
    if not general:
        return
    for node in tree.xpath("//h1[not(ancestor::nav)]"):
        node.tag = "div"
        node.set("custom-style", "Title")
    for nav in tree.xpath('//nav[@role="doc-toc"]'):
        for heading in nav.xpath("./h2"):
            heading.tag = "div"
            heading.set("custom-style", "TOC Heading")
        for outline in nav.xpath("./ol | ./ul"):
            for item in outline.xpath(".//li"):
                link = item.find("a")
                if link is None:
                    link = item.find("div/a")
                if link is None:
                    continue
                depth = sum(a.tag == "li" for a in item.iterancestors()) + 1
                entry = html.Element("div", {"custom-style": f"TOC {min(depth, 9)}"})
                entry.append(copy.deepcopy(link))
                outline.addprevious(entry)
            outline.drop_tree()


def prepare_footnotes(tree):
    # Typst marks the surrounding superscript; Pandoc recognizes the anchor role.
    for wrapper in tree.xpath('//sup[@role="doc-noteref"]'):
        wrapper.tag = "span"
        wrapper.attrib.pop("role", None)
        for anchor in wrapper.xpath("./a"):
            anchor.set("role", "doc-noteref")
    # Native Word footnotes supply their own reference mark, so omit HTML backlinks.
    for backlink in tree.xpath('//*[@role="doc-endnotes"]//*[@role="doc-backlink"]'):
        backlink.drop_tree()


def prepare_semantic_blocks(tree):
    """Turn data-tw HTML hints into marker paragraphs that survive Pandoc."""
    sections, blocks, flow_breaks, rules = [], [], {}, {}
    journal = None
    for node in tree.xpath("//*[@data-tw-journal]"):
        journal = {child.get("class"): child.text_content().strip() for child in node}
        journal.update(
            first_page=int(node.get("data-tw-journal")),
            year=node.get("data-year"),
            volume=node.get("data-volume"),
            issue=node.get("data-issue"),
        )
        node.drop_tree()
    sec_i = blk_i = brk_i = rule_i = 0
    for node in list(tree.xpath("//*[@data-tw]")):
        role = (node.get("data-tw") or "").strip()
        if not role:
            continue
        if role == "rule":
            rule_i += 1
            token = f"TWRULE{rule_i:05}"
            p = html.Element("p")
            p.text = token
            node.addprevious(p)
            spec = json.loads(node.get("data-tw-rule", '[0.5, "000000"]'))
            node.getparent().remove(node)
            rules[token] = spec
        elif role in ("page-break", "column-break"):
            brk_i += 1
            token = f"TWPAGEBREAK{brk_i:05}"
            p = html.Element("p")
            p.text = token
            node.addprevious(p)
            node.getparent().remove(node)
            flow_breaks[token] = role.removesuffix("-break")
        elif role in ("single-page", "single-section", "cover-page", "contributions-page", "columns"):
            sec_i += 1
            start, end = f"TWSECSTART{sec_i:05}", f"TWSECEND{sec_i:05}"
            before, after = html.Element("p"), html.Element("p")
            before.text, after.text = start, end
            node.addprevious(before)
            node.addnext(after)
            section = dict(
                index=sec_i,
                start=start,
                end=end,
                role=role,
                mode="continuous" if role in ("single-section", "columns") else "page",
            )
            if role == "columns":
                section["columns"] = int(node.attrib.pop("data-tw-columns", "2"))
                section["gutter_mm"] = float(node.attrib.pop("data-tw-gutter-mm", "7"))
            sections.append(section)
        else:
            blk_i += 1
            start, end = f"TWBLKSTART{blk_i:05}", f"TWBLKEND{blk_i:05}"
            before, after = html.Element("p"), html.Element("p")
            before.text, after.text = start, end
            node.addprevious(before)
            node.addnext(after)
            block = dict(index=blk_i, start=start, end=end, role=role)
            if role == "source-table":
                for attribute, key in (
                    ("data-tw-grid-tracks", "grid_tracks"),
                    ("data-tw-table-properties", "table_properties"),
                ):
                    if attribute in node.attrib:
                        block[key] = json.loads(node.attrib.pop(attribute))
                cell_alignments = {}
                table = node.find("table")
                if table is not None:
                    for r_idx, tr in enumerate(table.xpath(".//tr")):
                        c_idx = 0
                        for td in tr.xpath("./td | ./th"):
                            span = int(td.get("colspan", "1"))
                            marks = td.xpath(".//*[@data-tw-cell-align]")
                            if marks:
                                cell_alignments[(r_idx, c_idx)] = marks[0].get("data-tw-cell-align")
                                for mark in marks:
                                    mark.drop_tag()
                            c_idx += span
                if cell_alignments:
                    block["cell_alignments"] = cell_alignments
            blocks.append(block)
    return dict(
        sections=sections, blocks=blocks, flow_breaks=flow_breaks, rules=rules, journal=journal
    )


def normalize_bookmarks(tree):
    def _clean_id(value):
        return value.replace("-", "_").replace(":", "_")

    identifiers = [_clean_id(node.get("id")) for node in tree.xpath("//*[@id]")]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError(
            "Duplicate HTML IDs after bookmark normalization; rename conflicting labels"
        )
    for node in tree.xpath("//*[@id]"):
        node.set("id", _clean_id(node.get("id")))
    for node in tree.xpath('//a[starts-with(@href,"#")]'):
        node.set("href", "#" + _clean_id(node.get("href")[1:]))
    # A linked citation can also be a backlink target; preserve both roles.
    for node in tree.xpath("//a[@id]"):
        ident = node.attrib.pop("id")
        wrapper = html.Element("span", id=ident)
        node.addprevious(wrapper)
        wrapper.append(node)
    # The source title is already a body paragraph; prevent a duplicate metadata title.
    for title in tree.xpath("//head/title"):
        title.getparent().remove(title)
