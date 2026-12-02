"""Keep SVG pictures usable in readers that need a raster fallback."""

import re
import subprocess
from dataclasses import dataclass, field
from hashlib import sha1
from io import BytesIO
from pathlib import Path

from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.oxml import serialize_part_xml
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.shape import InlineShape
from lxml.etree import _Element

_SVG_BLIP = "{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip"
_MISSING_SVG_FALLBACK = re.compile(r"Could not convert image ([0-9a-f]{40})\.svg:")
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass
class _PictureStory:
    name: str
    part: Part
    root: _Element

    def pictures(self):
        return [InlineShape(node) for node in self.root.iter(qn("wp:inline"))]

    def save(self):
        if self.name == "footnotes":
            # python-docx loads footnotes as an opaque OPC part.
            self.part._blob = serialize_part_xml(self.root)


def picture_stories(doc):
    yield _PictureStory("body", doc.part, doc.element.body)
    try:
        notes = doc.part.part_related_by(RT.FOOTNOTES)
    except KeyError:
        return
    yield _PictureStory("footnotes", notes, parse_xml(notes.blob))


def _restore_note_image_relationships(story, document_part, warnings):
    local_relationships = dict(story.part.rels)
    restored = 0
    unresolved = set()
    embed = qn("r:embed")
    for node in story.root.iter(qn("a:blip"), _SVG_BLIP):
        identifier = node.get(embed)
        if not identifier or identifier in local_relationships:
            continue
        # Pandoc can put an image in footnotes.xml but give it a main-part relationship ID.
        rel = document_part.rels.get(identifier)
        if rel is not None and rel.reltype == RT.IMAGE and not rel.is_external:
            node.set(embed, story.part.relate_to(rel.target_part, RT.IMAGE))
            restored += 1
        else:
            unresolved.add(identifier)
    if unresolved:
        warnings.append(
            f"Unresolved footnote image relationships: {', '.join(sorted(unresolved))}."
        )
    if restored:
        story.save()
    return restored


@dataclass
class _FallbackRequest:
    svg: bytes
    width: float
    height: float
    targets: list[tuple[Part, _Element]] = field(default_factory=list)


def _fallback_requests(stories):
    requests = {}
    for story in stories:
        for shape in story.pictures():
            for blip in shape._inline.iter(qn("a:blip")):
                vector = blip.find(f".//{_SVG_BLIP}")
                if vector is None or blip.get(qn("r:embed")):
                    continue
                vector_part = story.part.related_parts.get(vector.get(qn("r:embed")))
                if not vector_part or vector_part.content_type != "image/svg+xml":
                    continue
                width, height = shape.width.pt, shape.height.pt
                request = requests.setdefault(
                    vector_part, _FallbackRequest(vector_part.blob, width, height)
                )
                if max(width, height) > max(request.width, request.height):
                    request.width, request.height = width, height
                request.targets.append((story.part, blip))
    return list(requests.values())


def _render_fallbacks(requests, directory: Path, typst: str):
    directory.mkdir()
    pages = []
    for index, request in enumerate(requests, 1):
        name = f"vector-{index}.svg"
        (directory / name).write_bytes(request.svg)
        scale = min(1, 1080 / max(request.width, request.height, 1))
        width = max(0.5, request.width * scale)
        height = max(0.5, request.height * scale)
        pages.append(
            f'#block(image("{name}", width: {width:.5f}pt, height: {height:.5f}pt, fit: "contain"))'
        )
    source = directory / "fallbacks.typ"
    source.write_text(
        "#set page(width: auto, height: auto, margin: 0pt)\n" + "\n#pagebreak()\n".join(pages),
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            typst,
            "compile",
            "--diagnostic-format",
            "short",
            "--format",
            "png",
            "--ppi",
            "192",
            str(source),
            str(directory / "page-{n}.png"),
        ],
        capture_output=True,
        encoding="utf-8",
    )
    if result.returncode:
        error = next(
            (
                line.split("error: ", 1)[1]
                for line in result.stderr.splitlines()
                if "error: " in line
            ),
            "Typst did not produce fallback images",
        )
        return [], error
    images = {}
    for path in directory.glob("page-*.png"):
        if (match := re.fullmatch(r"page-(\d+)\.png", path.name)) is not None:
            images[int(match[1])] = path.read_bytes()
    expected = list(range(1, len(requests) + 1))
    if sorted(images) != expected or any(
        not data.startswith(_PNG_SIGNATURE) for data in images.values()
    ):
        return [], "Typst returned an unexpected set of PNG fallbacks"
    return [images[index] for index in expected], None


def prepare_picture_media(doc, directory: Path, typst: str, pandoc_warnings: list[str]):
    """Restore footnote image links and fill missing bitmap fallbacks for SVG."""
    audit = {"svg_fallbacks": 0, "footnote_image_relationships": 0, "recovered_pandoc_warnings": []}
    stories = list(picture_stories(doc))
    for story in stories:
        if story.name == "footnotes":
            audit["footnote_image_relationships"] += _restore_note_image_relationships(
                story, doc.part, pandoc_warnings
            )
    requests = _fallback_requests(stories)
    if not requests:
        return audit
    images, error = _render_fallbacks(requests, directory, typst)
    if error:
        audit["fallback_error"] = error
        pandoc_warnings.append(f"Could not generate an SVG bitmap fallback with Typst: {error}")
        return audit
    successful_hashes = set()
    for request, image in zip(requests, images, strict=True):
        image_part = doc.part.package.get_or_add_image_part(BytesIO(image))
        for owner, blip in request.targets:
            blip.set(qn("r:embed"), owner.relate_to(image_part, RT.IMAGE))
        audit["svg_fallbacks"] += len(request.targets)
        # Pandoc gives data-URI media its SHA-1 filename. Only clear warnings for
        # SVGs whose bitmap relationship we actually restored.
        successful_hashes.add(sha1(request.svg, usedforsecurity=False).hexdigest())
    for story in stories:
        story.save()
    for warning in list(pandoc_warnings):
        match = _MISSING_SVG_FALLBACK.match(warning)
        if match and match[1] in successful_hashes:
            audit["recovered_pandoc_warnings"].append(warning)
            pandoc_warnings.remove(warning)
    return audit
