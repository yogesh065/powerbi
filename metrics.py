"""Pure calculation logic (no UI) so it can be unit tested."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

REQUIRED_COLS = ["Date", "Team", "Tests_Executed", "Tests_Passed", "Hours_Available", "Hours_Used"]
NUMERIC_COLS = REQUIRED_COLS[2:]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTH_FULL = ["january", "february", "march", "april", "may", "june", "july",
              "august", "september", "october", "november", "december"]


def apply_mapping(raw: pd.DataFrame, mapping: dict[str, str] | None) -> pd.DataFrame:
    """Rename user columns -> required names. mapping = {required: user_col}."""
    if not mapping:
        return raw
    return raw.rename(columns={v: k for k, v in mapping.items() if v and v != k})


def guess_mapping(columns) -> dict[str, str | None]:
    """Best-effort match of user columns to required names (case/space/underscore-insensitive)."""
    norm = {re.sub(r"[^a-z0-9]", "", str(c).lower()): c for c in columns}
    return {r: norm.get(re.sub(r"[^a-z0-9]", "", r.lower())) for r in REQUIRED_COLS}


def load_and_validate(raw: pd.DataFrame, return_report: bool = False):
    """Bad rows are excluded, never zero-filled.
    Default returns clean_df only (backward compatible).
    return_report=True returns (clean_df, rejected_df_with_Issue, report_dict)."""
    missing = [c for c in REQUIRED_COLS if c not in raw.columns]
    if missing:
        raise ValueError(f"Missing columns: {', '.join(missing)}")
    df = raw[REQUIRED_COLS].copy()
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    for c in NUMERIC_COLS:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["Team"] = df["Team"].astype(str).str.strip()

    flags = pd.DataFrame({
        "bad_date": df["Date"].isna(),
        "missing_team": df["Team"].isin(["", "nan", "None"]),
        "missing_numeric": df[NUMERIC_COLS].isna().any(axis=1),
        "negative": (df[NUMERIC_COLS] < 0).any(axis=1),
        "passed_gt_executed": df["Tests_Passed"] > df["Tests_Executed"],
        "used_gt_available": df["Hours_Used"] > df["Hours_Available"],
        "duplicate": df.duplicated(["Date", "Team"], keep="first"),
    })
    bad = flags.any(axis=1)
    rejected = df[bad].copy()
    rejected["Issue"] = [", ".join(flags.columns[row]) for row in flags[bad].to_numpy()]
    report = {"total_rows": len(df), "clean_rows": int((~bad).sum()),
              **{k: int(v) for k, v in flags.sum().items()}}
    clean = df[~bad].reset_index(drop=True)
    return (clean, rejected, report) if return_report else clean


def _pct(num, den):
    num, den = np.asarray(num, float), np.asarray(den, float)
    return np.where(den > 0, num / np.where(den > 0, den, 1) * 100, 0.0)


def fiscal_year(dates: pd.Series, fy_start: int = 1) -> pd.Series:
    """FY identified by its starting calendar year (Apr-2026..Mar-2027 -> 2026 when fy_start=4)."""
    return dates.dt.year - (dates.dt.month < fy_start).astype(int)


def fy_label(fy: int, fy_start: int = 1) -> str:
    return str(fy) if fy_start == 1 else f"FY{fy}-{str(fy + 1)[-2:]}"


def filter_df(df, teams=None, start=None, end=None):
    d = df
    if teams:
        d = d[d["Team"].isin([teams] if isinstance(teams, str) else teams)]
    if start is not None:
        d = d[d["Date"] >= pd.Timestamp(start)]
    if end is not None:
        d = d[d["Date"] <= pd.Timestamp(end)]
    return d


def monthly_summary(df: pd.DataFrame, year: int, team=None, fy_start: int = 1) -> pd.DataFrame:
    """Monthly actuals + YTD for one (fiscal) year. Gap months are shown with zeros and Has_Data=False."""
    d = df[fiscal_year(df["Date"], fy_start) == year]
    d = filter_df(d, team)
    if d.empty:
        return pd.DataFrame()
    period = d["Date"].dt.to_period("M")
    g = d.groupby(period)[NUMERIC_COLS].sum().sort_index()
    first = pd.Period(year=year, month=fy_start, freq="M")
    full = pd.period_range(first, g.index.max(), freq="M")
    has = full.isin(g.index)
    g = g.reindex(full, fill_value=0)
    out = pd.DataFrame({"Month": [MONTHS[p.month - 1].title() for p in full],
                        "Period": [str(p) for p in full], "Has_Data": has})
    for c in NUMERIC_COLS:
        out[c] = g[c].values
        out[f"YTD_{c}"] = g[c].cumsum().values
    out["Pass_Rate_%"] = _pct(out["Tests_Passed"], out["Tests_Executed"]).round(1)
    out["YTD_Pass_Rate_%"] = _pct(out["YTD_Tests_Passed"], out["YTD_Tests_Executed"]).round(1)
    out["Utilisation_%"] = _pct(out["Hours_Used"], out["Hours_Available"]).round(1)
    out["YTD_Utilisation_%"] = _pct(out["YTD_Hours_Used"], out["YTD_Hours_Available"]).round(1)
    # Drop leading empty months (before first data) for readability
    first_data = int(np.argmax(has))
    return out.iloc[first_data:].reset_index(drop=True)


def team_summary(df: pd.DataFrame, year: int, fy_start: int = 1) -> pd.DataFrame:
    d = df[fiscal_year(df["Date"], fy_start) == year]
    if d.empty:
        return pd.DataFrame()
    g = d.groupby("Team")[NUMERIC_COLS].sum().reset_index()
    g["Pass_Rate_%"] = _pct(g["Tests_Passed"], g["Tests_Executed"]).round(1)
    g["Utilisation_%"] = _pct(g["Hours_Used"], g["Hours_Available"]).round(1)
    return g.sort_values("Utilisation_%", ascending=False).reset_index(drop=True)


def is_partial_month(df: pd.DataFrame, period: str) -> bool:
    """True if the latest month's data ends before the month end (e.g. export taken mid-month)."""
    p = pd.Period(period, freq="M")
    d = df[df["Date"].dt.to_period("M") == p]
    return not d.empty and d["Date"].max() < p.end_time.normalize() - pd.Timedelta(days=6)


def find_month(q: str):
    for i in range(12):
        if re.search(rf"\b({MONTHS[i]}|{MONTH_FULL[i]})\b", q) and not (i == 4 and re.search(r"\bmay (be|i)\b", q)):
            return i
    return None


def answer_question(q: str, s: pd.DataFrame) -> str:
    """Rule-based 'agent'. Swap for an LLM later (send only this summary, never raw/sensitive rows)."""
    q = q.lower()
    if s.empty:
        return "No data for this selection."
    if re.search(r"\bpass", q):
        metric = "Pass_Rate_%"
    elif re.search(r"\butil", q):
        metric = "Utilisation_%"
    elif re.search(r"\bpassed\b", q):
        metric = "Tests_Passed"
    else:
        metric = "Tests_Executed"
    label = metric.replace("_%", " %").replace("_", " ")
    data = s[s["Has_Data"]] if "Has_Data" in s else s
    if re.search(r"\b(ytd|year to date|so far)\b", q):
        val = s.iloc[-1][f"YTD_{metric}"]
        return f"YTD {label} (through {s.iloc[-1]['Month']}): {val:,.1f}"
    i = find_month(q)
    if i is not None:
        row = data[data["Month"] == MONTHS[i].title()]
        if row.empty:
            return f"No data for {MONTHS[i].title()}."
        return f"{label} in {MONTHS[i].title()}: {row.iloc[0][metric]:,.1f}"
    if re.search(r"\b(best|highest|max|top)\b", q):
        r = data.loc[data[metric].idxmax()]
        return f"Highest {label}: {r['Month']} ({r[metric]:,.1f})"
    if re.search(r"\b(worst|lowest|min|bottom)\b", q):
        r = data.loc[data[metric].idxmin()]
        return f"Lowest {label}: {r['Month']} ({r[metric]:,.1f})"
    if re.search(r"\b(avg|average|mean)\b", q):
        return f"Average monthly {label}: {data[metric].mean():,.1f}"
    if re.search(r"\b(trend|change|mom)\b", q) and len(data) >= 2:
        a, b = data.iloc[-2], data.iloc[-1]
        return f"{label}: {a['Month']} {a[metric]:,.1f} -> {b['Month']} {b[metric]:,.1f} ({b[metric]-a[metric]:+,.1f})"
    return ("Try: 'utilisation in March', 'ytd pass rate', 'best month', 'lowest utilisation', "
            "'average tests', 'utilisation trend'.")


def to_excel_bytes(sheets: dict[str, pd.DataFrame]) -> bytes:
    import io
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name, d in sheets.items():
            d.to_excel(w, sheet_name=name[:31], index=False)
    return buf.getvalue()


def sample_data(seed: int = 7) -> pd.DataFrame:
    """Synthetic data only - no real/customer data."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2025-04-01", "2026-11-30", freq="W")
    rows = []
    for d in dates:
        for t in ["Team A", "Team B", "Team C"]:
            ex = int(rng.integers(80, 200))
            avail = 40 * 5
            rows.append([d, t, ex, int(ex * rng.uniform(0.8, 0.98)), avail, int(avail * rng.uniform(0.6, 0.95))])
    return pd.DataFrame(rows, columns=REQUIRED_COLS)
