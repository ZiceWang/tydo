"""Command-line interface; conversion can also be called without a terminal."""

import argparse
import json
import sys
from contextlib import nullcontext
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import TextIO

from rich.console import Console
from rich.padding import Padding
from rich.table import Table
from rich.text import Text
from rich.theme import Theme

from .converter import convert
from .model import (
    ConfigurationError,
    ConversionError,
    ConversionOptions,
    ConversionResult,
    StrictConversionError,
)

_THEME = Theme(
    {
        "brand": "bold #239dad",
        "section": "bold #239dad",
        "option": "bold #239dad",
        "arg": "dim italic",
        "value": "bold",
        "muted": "dim",
        "ok": "bold #10b981",
        "warn": "bold #f59e0b",
        "err": "bold #ef4444",
    }
)

_HELP_GROUPS: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = (
    (
        "Arguments",
        (("SOURCE", "", "Entry .typ file"),),
    ),
    (
        "Files & Output",
        (
            ("--input", "SOURCE", "Alias for SOURCE"),
            ("-o, --output", "FILE", "Word file (default: SOURCE-editable.docx)"),
            ("--report", "FILE", "Audit JSON (default: beside the DOCX)"),
            ("--strict", "", "Stop before writing on any conversion loss"),
            ("--json", "", "Emit JSON summary (automatic when piped)"),
        ),
    ),
    (
        "Layout",
        (
            ("--style", "PROFILE", "auto | general | ieee | xlxb  (default: auto)"),
            ("--columns", "N", "Column count: 1-4"),
            ("--margin-mm", "MM", "Uniform page margins in mm"),
            ("--gutter-mm", "MM", "Space between columns in mm"),
            ("--wide-placement", "MODE", "flow | page  (default: flow)"),
        ),
    ),
    (
        "Project & Toolchain",
        (
            ("--root", "DIR", "Project root for imports and assets"),
            ("--typst-input", "KEY=VALUE", "Pass an input to Typst (repeatable)"),
            ("--typst", "EXE", "Path to Typst executable"),
            ("--pandoc", "EXE", "Path to Pandoc executable"),
        ),
    ),
    (
        "General",
        (
            ("--color", "MODE", "auto | always | never  (default: auto)"),
            ("--version", "", "Show version and exit"),
            ("-h, --help", "", "Show this help and exit"),
        ),
    ),
)

_EXAMPLES: tuple[tuple[str, str], ...] = (
    ("tydo paper.typ", "Write paper-editable.docx beside source"),
    ("tydo paper/main.typ --root . -o draft.docx --strict", "Convert project strictly"),
    ("tydo paper.typ --json", "Print machine-readable JSON"),
)


def _supports_unicode(file: TextIO) -> bool:
    encoding = getattr(file, "encoding", None) or "utf-8"
    try:
        "✓▲✗·".encode(encoding)
    except (LookupError, UnicodeEncodeError):
        return False
    return True


def _console(file: TextIO, color: str) -> Console:
    if color == "always":
        return Console(
            file=file,
            theme=_THEME,
            color_system="truecolor",
            force_terminal=True,
            no_color=False,
            legacy_windows=False,
            highlight=False,
        )
    return Console(
        file=file,
        theme=_THEME,
        color_system=None if color == "never" else "auto",
        highlight=False,
    )


def _display_path(path: Path) -> str:
    try:
        rel = path.resolve().relative_to(Path.cwd().resolve())
        return str(rel)
    except ValueError:
        return str(path)


def _human_size(path: Path) -> str:
    try:
        size = path.stat().st_size
    except OSError:
        return ""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


class _TydoArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ConfigurationError(message)


def _parser() -> argparse.ArgumentParser:
    parser = _TydoArgumentParser(
        prog="tydo",
        usage="%(prog)s <SOURCE> [-o FILE] [options]",
        description="Convert Typst documents to editable Word files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        add_help=False,
    )
    parser.add_argument("source", type=Path, nargs="?", metavar="SOURCE", help="Entry .typ file")
    parser.add_argument("-h", "--help", action="store_true", help="Show this help and exit")
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('tydo')}")
    parser.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="Terminal color mode (default: auto)",
    )

    files = parser.add_argument_group("Files & Output")
    files.add_argument("--input", type=Path, metavar="SOURCE", help="Alias for SOURCE")
    files.add_argument("-o", "--output", type=Path, metavar="FILE")
    files.add_argument("--report", type=Path, metavar="FILE")
    files.add_argument("--strict", action="store_true")
    files.add_argument("--json", action="store_true")

    layout = parser.add_argument_group("Layout")
    layout.add_argument("--style", choices=["auto", "general", "ieee", "xlxb"], default="auto")
    layout.add_argument("--columns", type=int, choices=range(1, 5))
    layout.add_argument("--margin-mm", type=float, metavar="MM")
    layout.add_argument("--gutter-mm", type=float, metavar="MM")
    layout.add_argument("--wide-placement", choices=["flow", "page"], default="flow")

    project = parser.add_argument_group("Project & Toolchain")
    project.add_argument("--root", type=Path, metavar="DIR")
    project.add_argument("--typst-input", action="append", default=[], metavar="KEY=VALUE")
    project.add_argument("--typst", metavar="EXE")
    project.add_argument("--pandoc", metavar="EXE")
    return parser


def _print_help(console: Console) -> None:
    pkg_version = version("tydo")
    console.print()
    console.print(
        Text.assemble(
            ("  tydo", "brand"),
            (f" {pkg_version}", "muted"),
            ("  Convert Typst documents to editable Word files", ""),
        )
    )
    console.print()
    console.print(Text("  Usage", style="section"))
    console.print(
        Text.assemble(
            ("    tydo", "value"),
            (" ", ""),
            ("<SOURCE>", "arg"),
            (" ", ""),
            ("[-o FILE]", "muted"),
            (" ", ""),
            ("[options]", "muted"),
        )
    )

    for group_title, rows in _HELP_GROUPS:
        console.print()
        console.print(Text(f"  {group_title}", style="section"))
        grid = Table.grid(padding=(0, 3))
        grid.add_column(width=28, no_wrap=True)
        grid.add_column()
        for flag, metavar, desc in rows:
            left = Text("    ")
            if flag.startswith("-"):
                left.append(flag, style="option")
            else:
                left.append(flag, style="value")
            if metavar:
                left.append(f" {metavar}", style="arg")
            grid.add_row(left, Text(desc))
        console.print(grid)

    console.print()
    console.print(Text("  Examples", style="section"))
    for command, note in _EXAMPLES:
        parts = command.split(" ", 1)
        line = Text.assemble(
            ("    ", ""),
            (parts[0], "brand"),
            (f" {parts[1]}" if len(parts) > 1 else "", "value"),
        )
        console.print(line)
        console.print(Text(f"      {note}", style="muted"))
    console.print()


def _notices(result: ConversionResult) -> list[tuple[str, str]]:
    audit = result.audit
    notices: list[tuple[str, str]] = []
    for item in audit["typst_diagnostics"]:
        if item["status"] == "unmapped":
            location = (
                f"{_display_path(Path(item['file']))}:{item['line']}"
                if "file" in item
                else "Typst"
            )
            notices.append((location, item["message"]))
    notices.extend((item["feature"], item["reason"]) for item in audit["layout"]["issues"])
    notices.extend(("Warning", msg) for msg in audit["warnings"])
    notices.extend(("Pandoc", msg) for msg in audit["pandoc_warnings"])
    return notices


def _format_notice_plain(location: str, message: str) -> str:
    return f"{location}: {message}" if location else message


def _print_result(
    console: Console,
    source: Path,
    result: ConversionResult,
    elapsed: float,
    notice_count: int,
) -> None:
    uni = _supports_unicode(console.file)
    dot = " · " if uni else " | "
    if notice_count:
        icon = "▲" if uni else "!"
        status = f"Converted {source.name} with {notice_count} notice" + (
            "s" if notice_count != 1 else ""
        )
        icon_style = "warn"
    else:
        icon = "✓" if uni else "OK"
        status = f"Converted {source.name}"
        icon_style = "ok"

    console.print()
    console.print(
        Text.assemble(
            (f"  {icon} ", icon_style),
            (status, "value"),
            (f"  in {elapsed:.2f}s", "muted"),
        )
    )
    console.print()

    files = Table.grid(padding=(0, 2))
    files.add_column(style="muted", no_wrap=True)
    files.add_column(overflow="fold")
    size = _human_size(result.output)
    docx_val = Text(_display_path(result.output), style="value")
    if size:
        docx_val.append(f"  ({size})", style="muted")
    files.add_row("    DOCX", docx_val)
    files.add_row("    Audit", Text(_display_path(result.report), style="muted"))
    console.print(files)

    layout = result.audit["layout"]
    meta = Text.assemble(("Profile ", "muted"), (layout["profile"], "brand"))
    figure_count = result.audit.get("figure_SEQ", 0)
    for count, unit, style in (
        (layout["applied_mm"]["columns"], "column", "value"),
        (figure_count, "figure", "value"),
        (result.summary["data_tables"], "table", "value"),
        (result.audit["omml"], "formula", "value"),
        (result.audit["footnotes"], "footnote", "value"),
        (notice_count, "notice", "warn"),
    ):
        if count:
            meta.append(dot, style="muted")
            meta.append(str(count), style=style)
            meta.append(f" {unit}" + ("s" if count != 1 else ""), style="muted")
    console.print()
    console.print(Padding(meta, (0, 0, 0, 4)))
    console.print()


def _print_notices(console: Console, notices: list[tuple[str, str]]) -> None:
    console.print(Text("  Notices", style="warn"))
    grid = Table.grid(padding=(0, 1))
    grid.add_column(style="muted", no_wrap=True)
    grid.add_column(overflow="fold")
    for idx, (location, message) in enumerate(notices, 1):
        body = (
            Text.assemble((f"{location}  ", "option"), (message, ""))
            if location
            else Text(message)
        )
        grid.add_row(f"    {idx}.", body)
    console.print(grid)
    console.print()


def _format_error_line(line: str) -> Text:
    # Highlight `path:line: message` diagnostics consistently with Notices.
    parts = line.split(": ", 1)
    if len(parts) == 2 and parts[0] and not parts[0].startswith(" "):
        return Text.assemble((f"{parts[0]}  ", "option"), (parts[1], ""))
    return Text(line)


def _print_error(console: Console, heading: str, exc: Exception, hint: str | None = None) -> None:
    uni = _supports_unicode(console.file)
    icon = "✗" if uni else "ERR"
    console.print()
    console.print(Text.assemble((f"  {icon} ", "err"), (heading, "value")))
    lines = [line for line in str(exc).splitlines() if line.strip()]
    if lines and lines[0].rstrip(".") == heading.rstrip("."):
        lines = lines[1:]
    if lines:
        console.print()
        if len(lines) > 1:
            grid = Table.grid(padding=(0, 1))
            grid.add_column(style="muted", no_wrap=True)
            grid.add_column(overflow="fold")
            for idx, line in enumerate(lines, 1):
                grid.add_row(f"    {idx}.", _format_error_line(line))
            console.print(grid)
        else:
            console.print(Padding(_format_error_line(lines[0]), (0, 0, 0, 4)))
    if hint:
        console.print()
        console.print(Padding(Text(hint, style="muted"), (0, 0, 0, 4)))
    console.print()


def _is_bare_invocation(argv: list[str] | None) -> bool:
    tokens = sys.argv[1:] if argv is None else list(argv)
    if not tokens:
        return True
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--color" and i + 1 < len(tokens):
            i += 2
            continue
        if tok.startswith("--color="):
            i += 1
            continue
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    try:
        args = parser.parse_args(raw_argv)
    except ConfigurationError as exc:
        color = "auto"
        for i, tok in enumerate(raw_argv):
            if tok == "--color" and i + 1 < len(raw_argv):
                color = raw_argv[i + 1]
            elif tok.startswith("--color="):
                color = tok.split("=", 1)[1]
        if sys.stderr.isatty() or color == "always":
            _print_error(
                _console(sys.stderr, color),
                "Invalid arguments",
                exc,
                hint="Run `tydo --help` to see all options.",
            )
        else:
            print(f"tydo: error: {exc}", file=sys.stderr)
        return 2

    if args.help or _is_bare_invocation(raw_argv):
        _print_help(_console(sys.stdout, args.color))
        return 0

    if (args.source is None) == (args.input is None):
        err = ConfigurationError("give one source file, as a positional argument or --input")
        if sys.stderr.isatty() or args.color == "always":
            _print_error(
                _console(sys.stderr, args.color),
                "Missing or duplicate source file",
                err,
                hint="Run `tydo <file.typ>` or `tydo --help`.",
            )
        else:
            print(f"tydo: error: {err}", file=sys.stderr)
        return 2

    source = args.source or args.input
    options = ConversionOptions(
        **{
            key: value
            for key, value in vars(args).items()
            if key not in ("source", "input", "output", "json", "help", "color")
        }
    )
    interactive = (sys.stdout.isatty() or args.color == "always") and not args.json
    console = _console(sys.stdout, args.color) if interactive else None
    diagnostics = (
        _console(sys.stderr, args.color)
        if not args.json and (sys.stderr.isatty() or args.color == "always")
        else None
    )
    progress = (
        console.status(
            Text.assemble(("tydo  ", "brand"), ("Converting ", "muted"), (source.name, "value")),
            spinner="dots",
            spinner_style="brand",
        )
        if console is not None and sys.stdout.isatty()
        else nullcontext()
    )

    started = perf_counter()
    try:
        with progress:
            result = convert(source, args.output, options=options)
    except ConfigurationError as exc:
        if diagnostics is None:
            print(f"tydo: error: {exc}", file=sys.stderr)
        else:
            _print_error(diagnostics, "Configuration error", exc)
        return 2
    except StrictConversionError as exc:
        if diagnostics is None:
            print(f"tydo: {exc}", file=sys.stderr)
        else:
            _print_error(
                diagnostics,
                "Strict conversion stopped before writing DOCX",
                exc,
                hint="Run without --strict to write the DOCX with notices.",
            )
        return 1
    except (ConversionError, OSError) as exc:
        if diagnostics is None:
            print(f"tydo: {exc}", file=sys.stderr)
        else:
            _print_error(diagnostics, "Conversion failed", exc)
        return 1

    elapsed = perf_counter() - started
    notices = _notices(result)
    if console is not None:
        _print_result(console, source, result, elapsed, len(notices))
    if notices:
        if diagnostics is not None:
            _print_notices(diagnostics, notices)
        else:
            for location, message in notices:
                print(_format_notice_plain(location, message), file=sys.stderr)
    if console is None:
        print(json.dumps(result.summary, ensure_ascii=False))
    return 0
