"""Command-line interface; conversion can also be called without a terminal."""

import argparse
import json
import sys
from importlib.metadata import version
from pathlib import Path

from .converter import convert
from .model import ConfigurationError, ConversionError, ConversionOptions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="typ2docx", description="Convert a Typst document to editable Word."
    )
    parser.add_argument("source", type=Path, nargs="?", help="Entry .typ file")
    parser.add_argument("--input", type=Path, help="Entry .typ file (compatibility alias)")
    parser.add_argument("-o", "--output", type=Path, help="Target .docx path")
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('typ2docx')}")
    parser.add_argument("--typst", help="Typst executable")
    parser.add_argument("--pandoc", help="Pandoc executable")
    parser.add_argument("--root", type=Path, help="Typst project root for imports and assets")
    parser.add_argument("--columns", type=int, choices=range(1, 5))
    parser.add_argument("--margin-mm", type=float)
    parser.add_argument("--gutter-mm", type=float)
    parser.add_argument("--wide-placement", choices=["flow", "page"], default="flow")
    parser.add_argument("--style", choices=["auto", "general", "ieee", "xlxb"], default="auto")
    parser.add_argument("--typst-input", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument("--report", type=Path, help="Audit path (default: OUTPUT.audit.json)")
    parser.add_argument("--strict", action="store_true", help="Fail before writing on known losses")
    args = parser.parse_args(argv)
    if (args.source is None) == (args.input is None):
        parser.error("give one source file, as a positional argument or --input")
    options = ConversionOptions(
        **{
            key: value
            for key, value in vars(args).items()
            if key not in ("source", "input", "output")
        }
    )
    try:
        result = convert(args.source or args.input, args.output, options=options)
    except ConfigurationError as exc:
        parser.error(str(exc))
    except (ConversionError, OSError) as exc:
        print(f"typ2docx: {exc}", file=sys.stderr)
        return 1
    for item in result.audit["typst_diagnostics"]:
        if item["status"] == "unmapped":
            location = f"{item['file']}:{item['line']}:" if "file" in item else "Typst:"
            print(f"{location} {item['message']}", file=sys.stderr)
    for item in result.audit["layout"]["issues"]:
        print(f"{item['feature']}: {item['reason']}", file=sys.stderr)
    for item in result.audit["warnings"]:
        print(item, file=sys.stderr)
    for item in result.audit["pandoc_warnings"]:
        print(f"Pandoc: {item}", file=sys.stderr)
    # A JSON result also makes the command practical in scripts.
    print(json.dumps(result.summary, ensure_ascii=False))
    return 0
