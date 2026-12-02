"""Command-line interface; conversion can also be called without a terminal."""

import argparse
import json
import sys
from contextlib import nullcontext
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import TextIO

from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.theme import Theme

from .converter import convert
from .model import ConfigurationError, ConversionError, ConversionOptions, ConversionResult

_THEME = Theme(
    {
        "accent": "bold bright_cyan",
        "frame": "cyan",
        "option": "bold cyan",
        "value": "bold",
        "muted": "dim",
        "success": "bold black on bright_green",
        "attention": "bold black on bright_yellow",
        "failure": "bold bright_white on red",
        "warning": "bold yellow",
    }
)


def _console(file: TextIO, color: str) -> Console:
    if color == "always":
        return Console(
            file=file,
            theme=_THEME,
            color_system="standard",
            force_terminal=True,
            no_color=False,
            legacy_windows=False,
        )
    return Console(file=file, theme=_THEME, color_system=None if color == "never" else "auto")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="typ2docx",
        usage="%(prog)s (SOURCE | --input SOURCE) [-o FILE] [options]",
        description="Convert a Typst document to editable Word.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        add_help=False,
        epilog=(
            "Examples:\n"
            "  typ2docx paper.typ\n"
            "  typ2docx paper/main.typ --root . -o draft.docx --strict\n"
            "  typ2docx paper.typ --json"
        ),
    )
    parser.add_argument("source", type=Path, nargs="?", metavar="SOURCE", help="Entry .typ file")
    parser.add_argument("-h", "--help", action="store_true", help="Show this help and exit")
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('typ2docx')}")
    parser.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="Terminal color mode (default: auto)",
    )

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


def _print_help(parser: argparse.ArgumentParser, console: Console) -> None:
    if console.color_system is None or console.no_color:
        parser.print_help(file=console.file)
        return
    help_text = Text(parser.format_help().rstrip("\n"))
    help_text.highlight_regex(r"(?m)^(?:usage:|[^\s:\n][^:\n]*:$)", "accent")
    help_text.highlight_regex(r"(?<!\S)-{1,2}[a-z][a-z-]*\b", "option")
    help_text.highlight_regex(r"\btyp2docx\b", "accent")
    console.print(help_text, soft_wrap=True)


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
        (f" {title} ", "attention" if notices else "success"),
        (f"  {elapsed:.2f} s", "muted"),
    )
    files = Table.grid(padding=(0, 2), expand=True)
    files.add_column(style="option", no_wrap=True)
    files.add_column()
    files.add_row("DOCX", Text(str(result.output), style="value"))
    files.add_row("Audit", Text(str(result.report)))

    layout = result.audit["layout"]
    stats = Text.assemble("Layout ", (layout["profile"], "accent"))
    for count, unit, color in (
        (layout["applied_mm"]["columns"], "column", "accent"),
        (result.summary["data_tables"], "table", "accent"),
        (result.audit["omml"], "formula", "accent"),
        (result.audit["footnotes"], "footnote", "accent"),
        (notices, "notice", "warning"),
    ):
        if count:
            stats.append("  ·  ", style="muted")
            stats.append(str(count), style=color)
            stats.append(f" {unit}" + ("s" if count != 1 else ""))
    console.print(
        Panel(
            Group(heading, Text(), files, Text(), stats),
            title=Text("typ2docx", style="accent"),
            title_align="left",
            border_style="frame",
            padding=(1, 2),
            width=min(console.width, 88),
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.help:
        _print_help(parser, _console(sys.stdout, args.color))
        return 0
    if (args.source is None) == (args.input is None):
        parser.error("give one source file, as a positional argument or --input")
    source = args.source or args.input
    options = ConversionOptions(
        **{
            key: value
            for key, value in vars(args).items()
            if key not in ("source", "input", "output", "json", "help", "color")
        }
    )
    console = _console(sys.stdout, args.color) if sys.stdout.isatty() and not args.json else None
    diagnostics = (
        _console(sys.stderr, args.color)
        if not args.json and (sys.stderr.isatty() or args.color == "always")
        else None
    )
    progress = (
        console.status(
            Text.assemble(("Converting ", "accent"), source.name),
            spinner="dots",
            spinner_style="accent",
        )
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
            diagnostics.print(Text(" Conversion stopped ", style="failure"))
            diagnostics.print(Text(str(exc)))
        return 1
    elapsed = perf_counter() - started
    notices = _notices(result)
    if console is not None:
        _print_result(console, result, elapsed, len(notices))
    if notices and diagnostics is not None:
        diagnostics.print(Text("Conversion notices", style="warning"))
    for message in notices:
        if diagnostics is None:
            print(message, file=sys.stderr)
        else:
            diagnostics.print(Text.assemble(("  • ", "warning"), message))
    if console is None:
        print(json.dumps(result.summary, ensure_ascii=False))
    return 0
