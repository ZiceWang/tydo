"""Small primitives for WordprocessingML."""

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


def text_run(text):
    node = element("w:r")
    child = element("w:t")
    child.set(qn("xml:space"), "preserve")
    child.text = text
    node.append(child)
    return node


def field(code, cached):
    node = element("w:fldSimple", instr=code)
    node.append(text_run(str(cached)))
    return node
