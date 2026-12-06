"""Gemini (free tier) Q&A. Sends ONLY the aggregated monthly summary, never raw rows.
Falls back to the rule-based agent if no key is set or the call fails."""
from __future__ import annotations

import pandas as pd
import requests

from metrics import answer_question

DEFAULT_MODEL = "gemini-3.8-flash"  # free-tier model; override with GEMINI_MODEL secret
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

SYSTEM = ("You are a test & utilisation analyst. Answer ONLY from the monthly summary table provided. "
          "Utilisation % = Hours_Used / Hours_Available; Pass_Rate % = Tests_Passed / Tests_Executed; "
          "YTD_ columns are cumulative within the selected year. Rows with Has_Data=False had no data. "
          "If the answer is not in the data, say so. Be concise; quote numbers with units.")


def build_context(summary: pd.DataFrame, meta: dict | None = None) -> str:
    cols = ["Month", "Has_Data", "Tests_Executed", "Tests_Passed", "Pass_Rate_%", "Hours_Available",
            "Hours_Used", "Utilisation_%", "YTD_Tests_Executed", "YTD_Pass_Rate_%", "YTD_Utilisation_%"]
    head = "\n".join(f"{k}: {v}" for k, v in (meta or {}).items())
    return f"{head}\n\nMonthly summary (CSV):\n{summary[[c for c in cols if c in summary]].to_csv(index=False)}"


def ask_gemini(question: str, summary: pd.DataFrame, api_key: str | None, model: str = DEFAULT_MODEL,
               meta: dict | None = None, history: list[dict] | None = None, timeout: int = 30):
    """Returns (answer, source) where source is 'gemini' or 'rules'."""
    if not api_key:
        return answer_question(question, summary), "rules"
    contents = []
    for h in (history or [])[-6:]:
        contents.append({"role": "user" if h["role"] == "user" else "model", "parts": [{"text": h["text"]}]})
    contents.append({"role": "user", "parts": [{"text": f"{build_context(summary, meta)}\n\nQuestion: {question}"}]})
    body = {"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": contents}
    try:
        r = requests.post(URL.format(model=model), json=body, timeout=timeout,
                          headers={"x-goog-api-key": api_key, "Content-Type": "application/json"})
        if r.status_code == 429:
            return answer_question(question, summary) + "  \n(Gemini free-tier limit reached; rule-based answer shown.)", "rules"
        r.raise_for_status()
        parts = r.json()["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
        return (text or answer_question(question, summary)), "gemini" if text else "rules"
    except Exception as e:  # network / auth / schema errors -> safe fallback
        return answer_question(question, summary) + f"  \n(Gemini unavailable: {type(e).__name__}; rule-based answer shown.)", "rules"
