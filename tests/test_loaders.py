import datetime as dt

import openpyxl
import pytest

from rvbt.data.loaders import parse_spot_sheet


def test_parse_spot_sheet_handles_boe_layout(tmp_path):
    """Title rows, a 'Refresh' row and an empty holiday row, as in the real files."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "4. spot curve"
    ws.append([None, "UK nominal spot curve"])
    ws.append([None])
    ws.append(["Maturity"])
    ws.append(["years:", 0.49999998, 1, 1.5])
    ws.append(["Refresh", "Refresh", "Refresh", "Refresh"])
    ws.append([dt.datetime(2025, 1, 1), None, None, None])
    ws.append([dt.datetime(2025, 1, 2), 4.45, 4.30, None])
    ws.append([dt.datetime(2025, 1, 3), 4.46, 4.31, 4.24])
    path = tmp_path / "curve.xlsx"
    wb.save(path)

    table = parse_spot_sheet(path, "4. spot curve")
    assert list(table.columns) == [0.5, 1.0, 1.5]
    assert len(table) == 2  # the holiday row is dropped
    assert table.loc["2025-01-02", 1.0] == pytest.approx(4.30)
    assert table.loc["2025-01-03", 1.5] == pytest.approx(4.24)
