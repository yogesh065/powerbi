from unittest.mock import patch, MagicMock

import pandas as pd

from gemini_agent import ask_gemini, build_context
from metrics import load_and_validate, monthly_summary, sample_data
from powerbi_api import clean_column, rows_to_df


def summary():
    return monthly_summary(load_and_validate(sample_data()), 2026)


def test_backward_compatible_return():
    assert isinstance(load_and_validate(sample_data()), pd.DataFrame)


def test_no_key_falls_back_to_rules():
    ans, src = ask_gemini("ytd utilisation", summary(), None)
    assert src == "rules" and "YTD" in ans


def test_context_has_no_raw_rows():
    ctx = build_context(summary())
    assert "Team A" not in ctx and "Utilisation_%" in ctx


def test_gemini_success():
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": "Utilisation is 78%."}]}}]}
    with patch("gemini_agent.requests.post", return_value=resp) as p:
        ans, src = ask_gemini("how is utilisation?", summary(), "k")
    assert src == "gemini" and "78%" in ans
    assert p.call_args.kwargs["headers"]["x-goog-api-key"] == "k"


def test_gemini_rate_limit_fallback():
    with patch("gemini_agent.requests.post", return_value=MagicMock(status_code=429)):
        ans, src = ask_gemini("ytd utilisation", summary(), "k")
    assert src == "rules" and "limit" in ans


def test_gemini_network_error_fallback():
    with patch("gemini_agent.requests.post", side_effect=ConnectionError()):
        ans, src = ask_gemini("ytd utilisation", summary(), "k")
    assert src == "rules"


def test_powerbi_parsing():
    assert clean_column("Utilisation[Hours_Used]") == "Hours_Used"
    assert clean_column("[Total]") == "Total"
    df = rows_to_df({"results": [{"tables": [{"rows": [
        {"Utilisation[Date]": "2026-01-01", "Utilisation[Team]": "A"}]}]}]})
    assert list(df.columns) == ["Date", "Team"]
