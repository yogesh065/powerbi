"""Pure calculation logic (no UI) so it can be unit tested."""
import numpy as np
import pandas as pd

REQUIRED_COLS = ["Date", "Team", "Tests_Executed", "Tests_Passed", "Hours_Available", "Hours_Used"]
NUMERIC_COLS = REQUIRED_COLS[2:]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def load_and_validate(raw: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in REQUIRED_COLS if c not in raw.columns]
    if missing:
        raise ValueError(f"Missing columns: {', '.join(missing)}")
    df = raw[REQUIRED_COLS].copy()
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    for c in NUMERIC_COLS:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["Date"])
    df[NUMERIC_COLS] = df[NUMERIC_COLS].fillna(0)
    if (df[NUMERIC_COLS] < 0).any().any():
        raise ValueError("Negative values found in numeric columns.")
    df["Team"] = df["Team"].astype(str)
    return df


def _pct(num, den):
    return np.where(den > 0, num / den * 100, 0.0)


def monthly_summary(df: pd.DataFrame, year: int, team: str | None = None) -> pd.DataFrame:
    d = df[df["Date"].dt.year == year]
    if team:
        d = d[d["Team"] == team]
    if d.empty:
        return pd.DataFrame()
    g = (d.groupby(d["Date"].dt.month)[NUMERIC_COLS].sum().sort_index())
    out = pd.DataFrame({"Month": [MONTHS[m - 1].title() for m in g.index]})
    for c in NUMERIC_COLS:
        out[c] = g[c].values
        out[f"YTD_{c}"] = g[c].cumsum().values
    out["Pass_Rate_%"] = _pct(out["Tests_Passed"], out["Tests_Executed"]).round(1)
    out["YTD_Pass_Rate_%"] = _pct(out["YTD_Tests_Passed"], out["YTD_Tests_Executed"]).round(1)
    out["Utilisation_%"] = _pct(out["Hours_Used"], out["Hours_Available"]).round(1)
    out["YTD_Utilisation_%"] = _pct(out["YTD_Hours_Used"], out["YTD_Hours_Available"]).round(1)
    return out


def answer_question(q: str, s: pd.DataFrame) -> str:
    """Simple rule-based 'agent'. Swap for an LLM later (send only this summary, never raw/sensitive rows)."""
    q = q.lower()
    metric = "Pass_Rate_%" if "pass" in q else "Utilisation_%" if "util" in q else "Tests_Executed"
    label = metric.replace("_%", " %").replace("_", " ")
    if "ytd" in q:
        val = s.iloc[-1][f"YTD_{metric}"]
        return f"YTD {label} (through {s.iloc[-1]['Month']}): {val:,.1f}"
    for i, m in enumerate(MONTHS):
        if m in q:
            row = s[s["Month"] == m.title()]
            if row.empty:
                return f"No data for {m.title()}."
            return f"{label} in {m.title()}: {row.iloc[0][metric]:,.1f}"
    if "best" in q or "highest" in q:
        r = s.loc[s[metric].idxmax()]
        return f"Highest {label}: {r['Month']} ({r[metric]:,.1f})"
    if "worst" in q or "lowest" in q:
        r = s.loc[s[metric].idxmin()]
        return f"Lowest {label}: {r['Month']} ({r[metric]:,.1f})"
    return "Try: 'utilisation in March', 'ytd pass rate', 'best month', 'lowest utilisation'."


def sample_data(seed: int = 7) -> pd.DataFrame:
    """Synthetic data only - no real/customer data."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2026-01-01", "2026-11-30", freq="W")
    rows = []
    for d in dates:
        for t in ["Team A", "Team B", "Team C"]:
            ex = int(rng.integers(80, 200))
            avail = 40 * 5
            rows.append([d, t, ex, int(ex * rng.uniform(0.8, 0.98)), avail, int(avail * rng.uniform(0.6, 0.95))])
    return pd.DataFrame(rows, columns=REQUIRED_COLS)
