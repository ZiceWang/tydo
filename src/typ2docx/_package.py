"""Validate and write stable DOCX packages and audit data."""

import re
import tempfile
from pathlib import Path
from zipfile import ZipFile

from docx.opc.constants import RELATIONSHIP_TYPE
from lxml import etree

from ._xml import W


def build_report(
    doc,
    output,
    records,
    equations,
    warnings,
    caption_refs,
    *,
    typst_diagnostics,
    pandoc_warnings,
    static_equations,
):
    body = doc.element.body
    instructions = body.xpath(".//w:fldSimple/@w:instr | .//w:instrText/text()")
    names = set(body.xpath(".//w:bookmarkStart/@w:name"))
    targets = [m[1] for code in instructions if (m := re.search(r"\bREF\s+(\S+)", code))]
    links = body.xpath(".//w:hyperlink/@w:anchor")
    missing = sorted((set(targets) | set(links)) - names)
    if missing:
        raise ValueError(f"Unresolved internal references: {missing}")
    xml_text = "".join(body.xpath(".//w:t/text()"))
    if re.search(
        r"TW(?:FIGSTART|FIGEND|CAP|EQUATION|SECSTART|SECEND|BLKSTART|BLKEND|PAGEBREAK)\d{5}",
        xml_text,
    ):
        raise ValueError("Conversion markers remain in the document.")
    footnotes = 0
    for rel in doc.part.rels.values():
        if rel.reltype == RELATIONSHIP_TYPE.FOOTNOTES:
            notes = etree.fromstring(rel.target_part.blob)
            footnotes = len(notes.xpath("//w:footnote[not(@w:type)]", namespaces=W))
            break
    return dict(
        file=Path(output).name,
        omml=len(body.xpath(".//m:oMath")),
        equation_SEQ=len(equations),
        equation_REF=sum(
            bool(re.search(r"\bREF\s+" + re.escape(k) + r"\s", code))
            for k in equations
            for code in instructions
        ),
        figure_SEQ=sum("SEQ Figure " in c for c in instructions),
        table_SEQ=sum("SEQ Table " in c for c in instructions),
        caption_REF=caption_refs,
        footnotes=footnotes,
        columns=body.xpath(".//w:cols/@w:num"),
        missing_targets=missing,
        wide_figures=sum(r["wide"] and r["kind"] != "table" for r in records),
        wide_tables=sum(r["wide"] and r["kind"] == "table" for r in records),
        figures=[
            {k: r[k] for k in ["label", "kind", "wide", "placement", "field"]} for r in records
        ],
        warnings=warnings,
        typst_diagnostics=typst_diagnostics,
        pandoc_warnings=pandoc_warnings,
        static_equations=static_equations,
    )


def save_stable_docx(doc, output):
    """Write the completed package with stable ZIP order and timestamps."""
    with tempfile.TemporaryDirectory(prefix=".typst-docx-", dir=output.parent) as directory:
        raw = Path(directory) / "raw.docx"
        stable = Path(directory) / "output.docx"
        doc.save(raw)
        with ZipFile(raw) as source, ZipFile(stable, "w") as target:
            for member in sorted(source.infolist(), key=lambda member: member.filename):
                content = source.read(member)
                member.date_time = (1980, 1, 1, 0, 0, 0)
                target.writestr(member, content)
        stable.replace(output)
