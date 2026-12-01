"""Keep SVG pictures usable in readers that need a raster fallback."""

import re
import subprocess
from dataclasses import dataclass, field
from hashlib import sha1
from io import BytesIO
from pathlib import Path

from docx.oxml.ns import qn

_SVG_BLIP = "{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip"
_MISSING_SVG_FALLBACK = re.compile(r"Could not convert image ([0-9a-f]{40})\.svg:")
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass
class _FallbackRequest:
    svg: bytes
    width: float
    height: float
    blips: list = field(default_factory=list)


def _fallback_requests(doc):
    requests = {}
    for shape in doc.inline_shapes:
        for blip in shape._inline.xpath(".//a:blip"):
            vector = blip.find(f".//{_SVG_BLIP}")
            if vector is None or blip.get(qn("r:embed")):
                continue
            identifier = vector.get(qn("r:embed"))
            vector_part = doc.part.related_parts.get(identifier)
            if not vector_part or vector_part.content_type != "image/svg+xml":
                continue
            width, height = shape.width.pt, shape.height.pt
            request = requests.setdefault(
                identifier, _FallbackRequest(vector_part.blob, width, height)
            )
            if max(width, height) > max(request.width, request.height):
                request.width, request.height = width, height
            request.blips.append(blip)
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


def add_svg_fallbacks(doc, directory: Path, typst: str, pandoc_warnings: list[str]):
    """Fill missing DrawingML bitmap relations and keep the SVG relation intact."""
    audit = {"svg_fallbacks": 0, "recovered_pandoc_warnings": []}
    requests = _fallback_requests(doc)
    if not requests:
        return audit
    images, error = _render_fallbacks(requests, directory, typst)
    if error:
        audit["fallback_error"] = error
        pandoc_warnings.append(f"Could not generate an SVG bitmap fallback with Typst: {error}")
        return audit
    successful_hashes = set()
    for request, image in zip(requests, images, strict=True):
        identifier, _ = doc.part.get_or_add_image(BytesIO(image))
        for blip in request.blips:
            blip.set(qn("r:embed"), identifier)
        audit["svg_fallbacks"] += len(request.blips)
        # Pandoc gives data-URI media its SHA-1 filename. Only clear warnings for
        # SVGs whose bitmap relationship we actually restored.
        successful_hashes.add(sha1(request.svg, usedforsecurity=False).hexdigest())
    for warning in list(pandoc_warnings):
        match = _MISSING_SVG_FALLBACK.match(warning)
        if match and match[1] in successful_hashes:
            audit["recovered_pandoc_warnings"].append(warning)
            pandoc_warnings.remove(warning)
    return audit
