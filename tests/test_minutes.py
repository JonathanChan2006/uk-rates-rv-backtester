import pandas as pd

from rvbt.data.intraday import SONIA_QUARTERLIES
from rvbt.data.minutes import active_contract, parse_contract


def test_parse_contract_keeps_outrights_only():
    assert parse_contract("R   FMZ0026!") == "2026-12"
    assert parse_contract("SO3 FMH0019!") == "2019-03"
    assert parse_contract("R   FMH0019-R   FMM0019") is None  # calendar spread
    assert parse_contract(float("nan")) is None  # instrument with no symbol


def test_sonia_request_is_quarterly():
    months = {parse_contract(s)[-2:] for s in SONIA_QUARTERLIES}
    assert months == {"03", "06", "09", "12"} and len(SONIA_QUARTERLIES) == 44


def daily(rows):
    return pd.DataFrame(rows, columns=["date", "contract", "volume"]).assign(date=lambda d: pd.to_datetime(d["date"]))


def test_active_contract_uses_yesterdays_volume():
    d = daily([("2024-02-26", "2024-03", 90), ("2024-02-26", "2024-06", 10),
               ("2024-02-27", "2024-03", 40), ("2024-02-27", "2024-06", 60),
               ("2024-02-28", "2024-03", 5), ("2024-02-28", "2024-06", 95)])
    chosen = active_contract(d)
    assert chosen.index[0] == pd.Timestamp("2024-02-27")  # no choice on the first day: nothing to go on
    assert list(chosen) == ["2024-03", "2024-06"]  # the switch seen on the 27th takes effect on the 28th


def test_active_contract_never_rolls_back():
    d = daily([("2024-02-26", "2024-03", 10), ("2024-02-26", "2024-06", 90),
               ("2024-02-27", "2024-03", 80), ("2024-02-27", "2024-06", 20),
               ("2024-02-28", "2024-03", 80), ("2024-02-28", "2024-06", 20),
               ("2024-02-29", "2024-03", 1), ("2024-02-29", "2024-06", 1)])
    assert list(active_contract(d)) == ["2024-06", "2024-06", "2024-06"]


def test_active_contract_ignores_later_data():
    rows = [("2024-02-26", "2024-03", 90), ("2024-02-26", "2024-06", 10),
            ("2024-02-27", "2024-03", 40), ("2024-02-27", "2024-06", 60),
            ("2024-02-28", "2024-03", 5), ("2024-02-28", "2024-06", 95)]
    full = active_contract(daily(rows))
    cut = active_contract(daily(rows[:4]))
    assert list(full.loc[cut.index]) == list(cut)
