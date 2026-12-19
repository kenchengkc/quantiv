"""Select the reports shared by the full and options-free ticker histories."""

from datetime import date
from typing import NamedTuple

from fiscal_calendar import (
    load_fiscal_year_ends,
    load_fiscal_year_naming,
    reporting_fiscal_period,
)

from .shared import jsonable

_FY_NAMING = load_fiscal_year_naming()
_FYE_MONTHS = load_fiscal_year_ends()


def _source_period(day: date, year: int | None, quarter: str | None) -> tuple[int, str] | None:
    quarter = (quarter or "").strip().upper()
    if not year or quarter not in {"Q1", "Q2", "Q3", "Q4"}:
        return None
    # Several feeds fill missing fiscal fields with the announcement quarter.
    if (year, quarter) == (day.year, f"Q{(day.month - 1) // 3 + 1}"):
        return None
    return year, quarter


def historical_period(ticker: str, day: date, year: int | None, quarter: str | None) -> tuple[int, str]:
    supplied = _source_period(day, year, quarter)
    if supplied and ticker not in _FYE_MONTHS:
        return supplied
    return reporting_fiscal_period(ticker, day, _FYE_MONTHS, _FY_NAMING)


class Report(NamedTuple):
    day: date
    timing: str | None
    year: int | None
    quarter: str | None
    eps_actual: float | None
    eps_estimate: float | None
    revenue_actual: float | None
    revenue_estimate: float | None
    source: str | None

    def fields(self) -> dict:
        return {
            "date": self.day.isoformat(),
            "q": f"{self.quarter} {self.year % 100:02d}",
            "fiscal_year": self.year,
            "fiscal_q": self.quarter,
            "eps_actual": jsonable(self.eps_actual),
            "eps_estimate": jsonable(self.eps_estimate),
            "revenue_actual": jsonable(self.revenue_actual),
            "revenue_estimate": jsonable(self.revenue_estimate),
        }

    @property
    def source_period(self):
        return _source_period(self.day, self.year, self.quarter)

    @property
    def priority(self):
        reported = self.eps_actual is not None or self.revenue_actual is not None
        return reported, self.day, "finnhub" in (self.source or "").lower()


def history_reports(conn, ticker: str) -> list[Report]:
    rows = conn.execute(
        """
        SELECT earnings_dt, timing, fiscal_year, fiscal_q,
               eps_actual, eps_estimate, revenue_actual, revenue_estimate, source
        FROM earnings_events WHERE ticker = ?
        ORDER BY earnings_dt DESC LIMIT 20
        """, [ticker],
    ).fetchall()

    # As in the forward calendar, only nearby dates are revision candidates.
    # Distinct supplied periods must survive even when the date heuristic agrees.
    reports: list[Report] = []
    for row in rows:
        report = Report(*row)
        if reports and (reports[-1].day - report.day).days <= 25:
            previous = reports[-1]
            if (previous.day == report.day or not previous.source_period or not report.source_period
                    or previous.source_period == report.source_period):
                reports[-1] = max(previous, report, key=lambda item: item.priority)
                continue
        reports.append(report)

    history = []
    for report in reports[:12]:
        year, quarter = historical_period(ticker, report.day, report.year, report.quarter)
        history.append(report._replace(year=year, quarter=quarter))
    return history
