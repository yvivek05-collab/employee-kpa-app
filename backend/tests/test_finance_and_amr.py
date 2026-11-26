"""Project Finance month locks and the 30 Cr AMR boundary (2026-11-20)."""
from datetime import date
from app.api.v1.finance import month_state
from app.services import monitoring_rules as R


def test_month_locks_four_days_after_month_end():
    # April 2026 ends 30 Apr: open through 4 May, locked from 5 May.
    assert month_state("2026-27", 0, date(2026, 5, 4))["state"] == "open"
    assert month_state("2026-27", 0, date(2026, 5, 5))["state"] == "locked"
    assert month_state("2026-27", 0, date(2026, 5, 5))["locks_on"] == "2026-05-05"
    # A month that has not started cannot be filled.
    assert month_state("2026-27", 8, date(2026, 11, 20))["state"] == "future"
    # March of the FY (m = 11) locks on 5 April of the next calendar year.
    assert month_state("2026-27", 11, date(2027, 4, 4))["state"] == "open"
    assert month_state("2026-27", 11, date(2027, 4, 5))["state"] == "locked"


def test_thirty_crore_is_corporate_amr():
    assert R.category(30, 30) == "Corporate AMR" and R.default_route(30, 30) == "corporate"
    assert R.category(29.99, 30) == "Plant Level AMR" and R.default_route(29.99, 30) == "plant"
