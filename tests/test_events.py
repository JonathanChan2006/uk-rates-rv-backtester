import datetime as dt

import openpyxl
import pandas as pd
import pytest

from rvbt.events import load_operations, to_events


def write_results(path, rows):
    """A results workbook laid out like the Bank's: a title row, then headers."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([None, "Gilt Sales"])
    ws.append([None, "Operation date", "Settlement date", "ISIN", "Bond\n",
               "Total offers received (proceeds £mn)", "Total allocation (proceeds £mn)"])
    for row in rows:
        ws.append([None, *row])
    wb.save(path)


def test_operations_parse_maturity_from_bond_name(tmp_path):
    path = tmp_path / "sales.xlsx"
    day = dt.datetime(2023, 1, 30)
    write_results(path, [
        (day, day, "X1", "UKT_0.125_300126", 900.0, 400.0),
        (day, day, "X2", "UKT_1.5_220726", 50.0, 0.0),       # nothing allocated: dropped
        (day, day, "X3", "UKT_4.25_071255", 300.0, 100.0),
    ])
    ops = load_operations(path)
    assert list(ops["bond"]) == ["UKT_0.125_300126", "UKT_4.25_071255"]
    assert ops["maturity"].iloc[0] == pd.Timestamp("2026-01-30")
    assert ops["years"].iloc[0] == pytest.approx(3.0, abs=0.01)
    assert ops["maturity"].iloc[1] == pd.Timestamp("2055-12-07")


def test_events_group_by_sector_and_weight_maturity_by_cash():
    day = pd.Timestamp("2023-01-30")
    ops = pd.DataFrame({
        "date": [day, day, day],
        "years": [4.0, 6.0, 33.0],
        "proceeds": [300.0, 100.0, 500.0],
    })
    events = to_events(ops, "sale").set_index("sector")
    assert list(events.index) == ["short", "long"]
    assert events.loc["short", "avg_years"] == pytest.approx(4.5)   # (4*300 + 6*100) / 400
    assert events.loc["short", "tenor"] == 4.5
    assert events.loc["short", "proceeds"] == 400.0
    assert events.loc["long", "tenor"] == 25.0                       # capped where OIS ends
