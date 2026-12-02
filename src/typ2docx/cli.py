"""Command-line interface; conversion can also be called without a terminal."""

import argparse
import json
import sys
from contextlib import nullcontext
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .converter import convert
from .model import ConfigurationError, ConversionError, ConversionOptions, ConversionResult


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="typ2docx",
        usage="%(prog)s (SOURCE | --input SOURCE) [-o FILE] [options]",
        description="Convert a Typst document to editable Word.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples\n"
            "  typ2docx paper.typ\n"
            "  typ2docx paper/main.typ --root . -o draft.docx --strict\n"
            "  typ2docx paper.typ --json"
        ),
    )
    parser.add_argument("source", type=Path, nargs="?", metavar="SOURCE", help="Entry .typ file")
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('typ2docx')}")

    files = parser.add_argument_group("Files and output")
    files.add_argument("--input", type=Path, metavar="SOURCE", help="Alias for SOURCE")
    files.add_argument(
        "-o",
        "--output",
        type=Path,
        metavar="FILE",
        help="Word file (default: SOURCE-editable.docx)",
    )
    files.add_argument(
        "--report", type=Path, metavar="FILE", help="Audit JSON (default: beside the DOCX)"
    )
    files.add_argument("--strict", action="store_true", help="Reject known conversion losses")
    files.add_argument("--json", action="store_true", help="Print JSON (automatic when piped)")

    layout = parser.add_argument_group("Layout")
    layout.add_argument(
        "--style",
        choices=["auto", "general", "ieee", "xlxb"],
        default="auto",
        help="Layout profile (default: detect from the source)",
    )
    layout.add_argument("--columns", type=int, choices=range(1, 5), help="Set the column count")
    layout.add_argument("--margin-mm", type=float, metavar="MM", help="Set uniform page margins")
    layout.add_argument(
        "--gutter-mm", type=float, metavar="MM", help="Set the space between columns"
    )
    layout.add_argument(
        "--wide-placement",
        choices=["flow", "page"],
        default="flow",
        help="Keep wide blocks in the flow or move them to a dedicated page",
    )

    project = parser.add_argument_group("Typst project and tools")
    project.add_argument(
        "--root", type=Path, metavar="DIR", help="Project root for imports and assets"
    )
    project.add_argument(
        "--typst-input",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Pass an input to Typst (repeatable)",
    )
    project.add_argument("--typst", metavar="EXE", help="Typst executable")
    project.add_argument("--pandoc", metavar="EXE", help="Pandoc executable")
    return parser


def _notices(result: ConversionResult) -> list[str]:
    audit = result.audit
    notices = []
    for item in audit["typst_diagnostics"]:
        if item["status"] == "unmapped":
            location = f"{item['file']}:{item['line']}:" if "file" in item else "Typst:"
            notices.append(f"{location} {item['message']}")
    notices.extend(f"{item['feature']}: {item['reason']}" for item in audit["layout"]["issues"])
    notices.extend(audit["warnings"])
    notices.extend(f"Pandoc: {item}" for item in audit["pandoc_warnings"])
    return notices


def _print_result(console: Console, result: ConversionResult, elapsed: float, notices: int) -> None:
    title = "Converted with notices" if notices else "Conversion complete"
    heading = Text.assemble(
        (title, "bold yellow" if notices else "bold green"),
        (f"  {elapsed:.2f} s", "dim"),
    )
    files = Table.grid(padding=(0, 2), expand=True)
    files.add_column(style="bold cyan", no_wrap=True)
    files.add_column()
    files.add_row("DOCX", Text(str(result.output)))
    files.add_row("Audit", Text(str(result.report)))

    layout = result.audit["layout"]
    columns = layout["applied_mm"]["columns"]
    stats = [f"Layout {layout['profile']}", f"{columns} column" + ("s" if columns != 1 else "")]
    for count, name in (
        (result.summary["data_tables"], "table"),
        (result.audit["omml"], "formula"),
        (result.audit["footnotes"], "footnote"),
        (notices, "notice"),
    ):
        if count:
            stats.append(f"{count} {name}" + ("s" if count != 1 else ""))
    console.print(
        Panel(
            Group(heading, Text(), files, Text(), Text("  ·  ".join(stats), style="dim")),
            title=Text("typ2docx", style="bold cyan"),
            title_align="left",
            border_style="cyan",
            padding=(1, 2),
            width=min(console.width, 88),
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if (args.source is None) == (args.input is None):
        parser.error("give one source file, as a positional argument or --input")
    source = args.source or args.input
    options = ConversionOptions(
        **{
            key: value
            for key, value in vars(args).items()
            if key not in ("source", "input", "output", "json")
        }
    )
    console = Console() if sys.stdout.isatty() and not args.json else None
    diagnostics = Console(stderr=True) if console is not None and sys.stderr.isatty() else None
    progress = (
        console.status(Text.assemble(("Converting ", "bold cyan"), source.name), spinner="dots")
        if console is not None
        else nullcontext()
    )
    started = perf_counter()
    try:
        with progress:
            result = convert(source, args.output, options=options)
    except ConfigurationError as exc:
        parser.error(str(exc))
    except (ConversionError, OSError) as exc:
        if diagnostics is None:
            print(f"typ2docx: {exc}", file=sys.stderr)
        else:
            diagnostics.print(Text("Conversion stopped", style="bold red"))
            diagnostics.print(Text(str(exc)))
        return 1
    elapsed = perf_counter() - started
    notices = _notices(result)
    if console is not None:
        _print_result(console, result, elapsed, len(notices))
    if notices and diagnostics is not None:
        diagnostics.print(Text("Conversion notices", style="bold yellow"))
    for message in notices:
        if diagnostics is None:
            print(message, file=sys.stderr)
        else:
            diagnostics.print(Text("  " + message))
    if console is None:
        print(json.dumps(result.summary, ensure_ascii=False))
    return 0
