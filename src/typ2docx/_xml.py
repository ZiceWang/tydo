"""Small primitives for WordprocessingML."""

from copy import deepcopy

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

W = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}


def element(tag, **attrs):
    node = OxmlElement(tag)
    for key, value in attrs.items():
        node.set(qn("w:" + key), str(value))
    return node


def text_run(text, properties=None):
    node = element("w:r")
    if properties is not None:
        node.append(deepcopy(properties))
    child = element("w:t")
    child.set(qn("xml:space"), "preserve")
    child.text = text
    node.append(child)
    return node


def field(code, cached, properties=None):
    node = element("w:fldSimple", instr=code)
    node.append(text_run(str(cached), properties))
    return node


def preserve_field_format(simple_field):
    """Put the field's display formatting on its instruction for future updates."""
    [result] = simple_field
    properties = result.find(qn("w:rPr"))
    instruction = element("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = simple_field.get(qn("w:instr")).rstrip() + " \\* CHARFORMAT "
    for node in (
        element("w:fldChar", fldCharType="begin"),
        instruction,
        element("w:fldChar", fldCharType="separate"),
        result,
        element("w:fldChar", fldCharType="end"),
    ):
        if node is result:
            run = result
        else:
            run = element("w:r")
            run.append(deepcopy(properties))
            run.append(node)
        simple_field.addprevious(run)
    simple_field.getparent().remove(simple_field)
