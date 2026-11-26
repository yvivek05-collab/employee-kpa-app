from app.services.workflow import aggregate


def test_non_numeric_values_do_not_break_annual_totals():
    rows = [{'actual': 'Completed', 'month': '2026-04-01'}, {'actual': 'Pending', 'month': '2026-05-01'}]
    assert aggregate(rows, 'actual', 'Sum') is None
    assert aggregate(rows, 'actual', 'Latest') == 'Pending'


def test_numeric_sum_and_average():
    rows = [{'actual': '10', 'month': '2026-04-01'}, {'actual': '20', 'month': '2026-05-01'}]
    assert aggregate(rows, 'actual', 'Sum') == '30'
    assert aggregate(rows, 'actual', 'Average') == '15'
