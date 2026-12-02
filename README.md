# typ2docx

Convert a Typst project to editable Word. The default command derives the
supported layout from the source. The adjacent JSON audit records what was
preserved, approximated, or left unmapped.

## Install and use

Requires Python 3.12 or newer, Typst 0.15.1 or newer, and Pandoc 3.14 or newer.
Install from this checkout with uv:

```powershell
uv tool install I:/typ2docx
typ2docx .\main.typ
typ2docx .\paper\main.typ --root . -o .\paper\main.docx
typ2docx .\main.typ --strict
```

Run from any directory. Relative paths are resolved from the working directory.
Typst resolves imports and assets from the source project. Use `--typst` or
`--pandoc` (or `TYP2DOCX_TYPST` and `TYP2DOCX_PANDOC`) to select executables.
On Windows, the command also checks `%LOCALAPPDATA%\typ2docx\bin` when no
suitable executable is on PATH. The wheel does not include either executable.

Without `-o`, the output is written beside the source as `NAME-editable.docx`,
with an adjacent `NAME-editable.audit.json`. In a terminal, the CLI shows
conversion progress and the output paths. Piped or redirected output is JSON,
and `--json` selects it explicitly. Conversion notices go to stderr.
Terminal colors are automatic. Use `--color always` to force them, or
`--color never` to turn them off.
Strict mode rejects known losses before overwriting an existing DOCX.

## Python API

```python
from typ2docx import ConversionOptions, convert

result = convert("main.typ", "main.docx", options=ConversionOptions(strict=True))
print(result.output, result.audit["layout"])
```

`StrictConversionError.audit` contains the audit for a rejected conversion.
Each call uses its own temporary files and does not change the working directory.

## Development

Run `uv sync`, `uv run ruff check`, and `uv run pytest`. See the
[support matrix and limitations](SUPPORT.md).

```powershell
uv run typ2docx examples/stress.typ --typst-input rows=480 -o work/stress.docx --strict
uv run typ2docx examples/stress.typ --typst-input mode=edge -o work/edge.docx
uv run typ2docx examples/font-gallery.typ -o work/font-gallery.docx --strict
```

The [font gallery](examples/font-gallery.typ) uses installed font families and shows
CJK and Latin specimens, script-specific fonts, inline changes, and editable grid cells.

The pipeline queries Typst's page layout and normalizes its HTML for Pandoc.
It then restores native Word sections, equations, captions and references.
The API, CLI, Typst probes, and Word transformations live in separate modules.
