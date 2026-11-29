"""Shared types, constants, and dataclasses for statement_schema."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

ANNUAL_FORMS = frozenset({"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"})
QUARTERLY_FORMS = frozenset({"10-Q", "10-Q/A"})
SEMI_ANNUAL_FORMS = frozenset({"6-K", "6-K/A"})
PRELIMINARY_FORMS = frozenset({"8-K", "8-K/A"})
ALL_FORMS = ANNUAL_FORMS | QUARTERLY_FORMS | SEMI_ANNUAL_FORMS

# Forms that may carry a full-year reporting period. Foreign private issuers
# (20-F/40-F filers) routinely furnish their annual financial statements in 6-K
# exhibits rather than tagging them in the 20-F/40-F itself, so a 6-K whose
# duration is ~365 days is treated as an annual period. The ~365-day length —
# not the form alone — is the discriminator; shorter 6-K periods remain interim.
ANNUAL_PERIOD_FORMS = ANNUAL_FORMS | SEMI_ANNUAL_FORMS
SUPERSEDED_SUFFIX = " (superseded)"
Frequency = Literal["annual", "quarterly"]
StatementName = Literal["income_statement", "balance_sheet", "cash_flow"]
CompanyType = Literal["industrial", "financial", "diversified", "insurance"]
_TOLERANCE_FLOOR = 100_000
_TOLERANCE_CAP = 1_000_000

_SCHEMAS_DIR = Path(__file__).resolve().parent / "schemas"


def _tolerance(*values: float | None) -> float:
    """Scale-adaptive tolerance: 0.1% of max magnitude, floored at 100k, capped at 1M."""
    scale = max((abs(v) for v in values if v is not None), default=0)
    return max(_TOLERANCE_FLOOR, min(_TOLERANCE_CAP, scale * 0.001))


_SOURCE_TAG = re.compile(
    r"^(?:preliminary:)?(?:ytd_derived\()?([a-z][a-z\-]*:[A-Za-z0-9_]+)"
)


def source_tag(source: str) -> str | None:
    """Return the concept a value was read from, or None for a derived value."""
    match = _SOURCE_TAG.match(source)

    return match.group(1) if match else None


class ScaledFacts(dict):
    """Company facts with dollar and share values restated at each filer's scale."""


class PreliminaryFacts(dict):
    """Company facts in which only 8-K entries eligible as preliminary data keep their form."""

    pit_mode: bool = False


@dataclass(frozen=True)
class RowDef:
    """A single row definition from the schema."""

    tag: str
    label: str
    description: str
    parent: str | None
    sequence: int
    factor: str
    balance: str
    unit: str  # "monetary", "per_share", or "shares"
    period_type: str  # "duration" or "instant"
    xbrl_tags: tuple[dict[str, str], ...]  # ({"tag": ..., "namespace": ...}, ...)


@dataclass(frozen=True)
class FilingRef:
    """The Company Facts entry a directly reported value came from."""

    accession: str | None = None
    form: str | None = None
    filed: str | None = None


@dataclass
class RowResult:
    """Extracted values for one standardized row."""

    tag: str
    label: str
    description: str
    parent: str | None
    sequence: int | float
    factor: str
    balance: str
    unit: str
    period_type: str
    values: dict[str, float]  # {period_end_date: value}
    sources: dict[str, str] = field(
        default_factory=dict
    )  # {date: "ns:Tag" or "imputed: ..."}
    date_factors: dict[str, str] = field(default_factory=dict)
    filing_refs: dict[str, FilingRef | None] = field(default_factory=dict)

    def clear_filing(self, date: str) -> None:
        """Drop the filing metadata for a value that is no longer directly reported."""
        self.filing_refs.pop(date, None)

    def factor_on(self, date: str) -> str:
        """Factor for a period: the period override, else the schema factor."""
        return self.date_factors.get(date, self.factor)


@dataclass
class ValidationWarning:
    """A discrepancy detected during post-extraction validation."""

    date: str
    tag: str
    expected: float
    actual: float
    formula: str
    identity: str


@dataclass
class StatementResult:
    """A fully extracted statement."""

    statement: str
    company_type: str
    frequency: str
    currency: str
    dates: list[str]
    rows: list[RowResult]
    fiscal_data: dict[str, dict[str, Any]] = field(default_factory=dict)
    diagnostics: list[ValidationWarning] = field(default_factory=list)
    preliminary_dates: set[str] = field(default_factory=set)
