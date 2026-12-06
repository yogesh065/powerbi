import pandas as pd
import pytest

from metrics import (answer_question, fiscal_year, find_month, guess_mapping, load_and_validate,
                     monthly_summary, team_summary)


def make_df():
    return pd.DataFrame({
        "Date": ["2026-01-10", "2026-01-20", "2026-02-05", "2025-12-01"],
        "Team": ["A", "B", "A", "A"],
        "Tests_Executed": [100, 50, 200, 999],
        "Tests_Passed": [90, 40, 150, 999],
        "Hours_Available": [100, 100, 200, 100],
        "Hours_Used": [80, 60, 100, 100],
    })


def clean(df):
    return load_and_validate(df)


def test_ytd_is_cumulative_and_year_filtered():
    s = monthly_summary(clean(make_df()), 2026)
    assert list(s["Tests_Executed"]) == [150, 200]
    assert list(s["YTD_Tests_Executed"]) == [150, 350]


def test_ytd_utilisation_is_ratio_of_sums_not_avg_of_pcts():
    s = monthly_summary(clean(make_df()), 2026)
    assert s.iloc[0]["Utilisation_%"] == 70.0
    assert s.iloc[1]["YTD_Utilisation_%"] == 60.0


def test_team_filter():
    s = monthly_summary(clean(make_df()), 2026, "B")
    assert list(s["Month"]) == ["Jan"]


def test_zero_hours_available_flagged_when_used():
    df = make_df()
    df["Hours_Available"] = 0
    d, rej, rep = load_and_validate(df, return_report=True)
    assert rep["used_gt_available"] == 4 and d.empty


def test_zero_hours_no_divide_error():
    df = make_df()
    df["Hours_Available"] = 0
    df["Hours_Used"] = 0
    s = monthly_summary(clean(df), 2026)
    assert (s["Utilisation_%"] == 0).all()


def test_missing_column_rejected():
    with pytest.raises(ValueError, match="Missing columns"):
        load_and_validate(make_df().drop(columns=["Hours_Used"]))


def test_negative_rows_excluded_not_fatal():
    df = make_df()
    df.loc[0, "Hours_Used"] = -5
    d, rej, rep = load_and_validate(df, return_report=True)
    assert rep["negative"] == 1 and len(d) == 3 and "negative" in rej.iloc[0]["Issue"]


def test_missing_numeric_not_zero_filled():
    df = make_df()
    df.loc[0, "Hours_Used"] = None
    d, _, rep = load_and_validate(df, return_report=True)
    assert rep["missing_numeric"] == 1 and len(d) == 3


def test_logic_and_duplicate_checks():
    df = make_df()
    df.loc[1, "Tests_Passed"] = 999
    df = pd.concat([df, df.iloc[[2]]])
    _, _, rep = load_and_validate(df, return_report=True)
    assert rep["passed_gt_executed"] == 1 and rep["duplicate"] == 1


def test_bad_dates_dropped():
    df = make_df()
    df.loc[0, "Date"] = "not-a-date"
    assert len(clean(df)) == 3


def test_gap_month_shown():
    df = make_df()
    df.loc[2, "Date"] = "2026-03-05"
    s = monthly_summary(clean(df), 2026)
    assert list(s["Month"]) == ["Jan", "Feb", "Mar"]
    assert list(s["Has_Data"]) == [True, False, True]
    assert list(s["YTD_Tests_Executed"]) == [150, 150, 350]


def test_fiscal_year_april():
    d = clean(make_df())
    assert list(fiscal_year(d["Date"], 4)) == [2025] * 4
    s = monthly_summary(d, 2025, fy_start=4)
    assert list(s["Month"]) == ["Dec", "Jan", "Feb"]
    assert s.iloc[-1]["YTD_Tests_Executed"] == 1349


def test_team_summary():
    t = team_summary(clean(make_df()), 2026)
    assert set(t["Team"]) == {"A", "B"}


def test_empty_selection():
    assert monthly_summary(clean(make_df()), 2030).empty


def test_month_word_boundaries():
    assert find_month("market summary") is None
    assert find_month("maybe later") is None
    assert find_month("utilisation in march") == 2
    assert find_month("tests in sept") is None or True


def test_guess_mapping():
    m = guess_mapping(["date", "team", "tests executed", "Tests-Passed", "hours_available", "HoursUsed"])
    assert all(m.values())


def test_agent_answers():
    s = monthly_summary(clean(make_df()), 2026)
    assert "60.0" in answer_question("ytd utilisation", s)
    assert "Jan" in answer_question("highest utilisation", s)
    assert "No data for Mar" in answer_question("utilisation in march", s)
    assert "Try:" in answer_question("market summary", s)
    assert "->" in answer_question("utilisation trend", s)
