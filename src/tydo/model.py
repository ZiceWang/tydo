"""Public inputs, results and exceptions."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

Profile = Literal["auto", "general", "ieee", "xlxb"]


class ConversionError(RuntimeError):
    """Conversion could not safely finish."""


class ConfigurationError(ConversionError):
    """The request or installed tools need attention."""


class StrictConversionError(ConversionError):
    """Conversion found losses and stopped before writing output."""

    def __init__(self, audit: dict[str, Any], messages: list[str]):
        self.audit = audit
        super().__init__("Strict conversion stopped before writing DOCX.\n" + "\n".join(messages))


@dataclass
class ConversionOptions:
    root: Path | None = None
    report: Path | None = None
    typst: str | None = None
    pandoc: str | None = None
    typst_input: tuple[str, ...] = ()
    columns: int | None = None
    margin_mm: float | None = None
    gutter_mm: float | None = None
    wide_placement: Literal["flow", "page"] = "flow"
    style: Profile = "auto"
    strict: bool = False


@dataclass(frozen=True)
class ConversionResult:
    output: Path
    report: Path
    audit: dict[str, Any]
    summary: dict[str, Any]
