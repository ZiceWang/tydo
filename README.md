# tydo

Convert Typst projects to editable Word documents.

## Why another Typst-to-DOCX converter?

I built this for my own papers. The converters I found covered only part of
what I needed for Word review. I wanted two-column layouts, editable equations
and grids, and working cross-references, including in documents assembled
with custom Typst functions.

The earlier `sghng/typ2docx` used a PDF-to-Word pipeline with a separate pass
for equations. It focused on preserving math for academic submissions, and
its repository is now archived. [Project README](https://github.com/sghng/typ2docx#readme)

I wanted to start from first principles. Let Typst evaluate the source,
then ask which parts Word can represent natively. This converter combines
Typst's HTML with evaluated layout and text properties. Pandoc writes the
initial DOCX, and `tydo` adds Word sections, numbering, cross-references,
and formatting for the supported subset.

Each export includes an audit of known approximations and unsupported
features. Word reflows the document, so line breaks, page breaks, and float
positions can differ from Typst.
See the [support matrix](https://github.com/ZiceWang/tydo/blob/main/SUPPORT.md) for coverage and limitations.

## Quick start

Install Python 3.12+, Typst 0.15.1+, and Pandoc 3.14+. With Typst and Pandoc on
`PATH`, install `tydo` from PyPI:

```sh
uv tool install tydo
# or: pip install tydo
tydo paper.typ -o draft.docx
```

Or install from a local checkout:

```sh
uv tool install .
tydo examples/paper-features.typ -o work/paper-features.docx
```

The command writes a DOCX and an adjacent `.audit.json`. Without `-o`,
`tydo paper.typ` writes `paper-editable.docx` beside the source. Pass
`--strict` to stop before writing if a known conversion loss is reported.
Interactive terminals show a summary. Pipes and redirects receive JSON, and
`--json` selects JSON explicitly. See `tydo --help` for options.

Typst resolves imports and assets relative to the project. Use `--root` to
set the project root, and `--typst` or `--pandoc` to override the executable
paths. See [configuration](https://github.com/ZiceWang/tydo/blob/main/SUPPORT.md#configuration) for template overrides
and tool discovery.

## Python API

```python
from tydo import ConversionOptions, convert

result = convert("paper.typ", "draft.docx", options=ConversionOptions(strict=True))
print(result.output, result.report)
```

## Examples and tests

- [Two-column paper](https://github.com/ZiceWang/tydo/blob/main/examples/paper-features.typ) with wide figures and tables,
  editable equations, and footnotes.
- [Font gallery](https://github.com/ZiceWang/tydo/blob/main/examples/font-gallery.typ) with Latin and CJK type specimens.
- [Stress test](https://github.com/ZiceWang/tydo/blob/main/examples/stress.typ) with long tables, merged cells, and mixed
  column layouts.

Run `uv sync --locked`, `uv run ruff check`, and `uv run pytest` from the checkout.

## License

[MIT](https://github.com/ZiceWang/tydo/blob/main/LICENSE).
