import pandas as pd
import pytest

from metrics import load_and_validate, monthly_summary, answer_question


def make_df():
    return pd.DataFrame({
        "Date": ["2026-01-10", "2026-01-20", "2026-02-05", "2025-12-01"],
        "Team": ["A", "B", "A", "A"],
        "Tests_Executed": [100, 50, 200, 999],
        "Tests_Passed": [90, 40, 150, 999],
        "Hours_Available": [100, 100, 200, 100],
        "Hours_Used": [80, 60, 100, 100],
    })


def test_ytd_is_cumulative_and_year_filtered():
    s = monthly_summary(load_and_validate(make_df()), 2026)
    assert list(s["Tests_Executed"]) == [150, 200]
    assert list(s["YTD_Tests_Executed"]) == [150, 350]  # 2025 row excluded


def test_ytd_utilisation_is_ratio_of_sums_not_avg_of_pcts():
    s = monthly_summary(load_and_validate(make_df()), 2026)
    # Jan 140/200=70%, Feb 100/200=50%, YTD 240/400=60%
    assert s.iloc[0]["Utilisation_%"] == 70.0
    assert s.iloc[1]["YTD_Utilisation_%"] == 60.0


def test_team_filter():
    s = monthly_summary(load_and_validate(make_df()), 2026, "B")
    assert list(s["Month"]) == ["Jan"]


def test_zero_hours_available_no_divide_error():
    df = make_df()
    df["Hours_Available"] = 0
    s = monthly_summary(load_and_validate(df), 2026)
    assert (s["Utilisation_%"] == 0).all()


def test_missing_column_rejected():
    with pytest.raises(ValueError, match="Missing columns"):
        load_and_validate(make_df().drop(columns=["Hours_Used"]))


def test_negative_values_rejected():
    df = make_df()
    df.loc[0, "Hours_Used"] = -5
    with pytest.raises(ValueError, match="Negative"):
        load_and_validate(df)


def test_bad_dates_dropped():
    df = make_df()
    df.loc[0, "Date"] = "not-a-date"
    assert len(load_and_validate(df)) == 3


def test_empty_selection():
    assert monthly_summary(load_and_validate(make_df()), 2030).empty


def test_agent_answers():
    s = monthly_summary(load_and_validate(make_df()), 2026)
    assert "60.0" in answer_question("ytd utilisation", s)
    assert "Jan" in answer_question("highest utilisation", s)
    assert "No data for Mar" in answer_question("utilisation in march", s)
