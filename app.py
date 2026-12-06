"""
Test & Utilisation Agent - Streamlit app
Upload a Power BI export (CSV/Excel) -> validated Monthly Actual, YTD, Pass Rate, Utilisation + Q&A.
Run:  pip install -r requirements.txt && streamlit run app.py
"""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from metrics import (REQUIRED_COLS, answer_question, apply_mapping, fiscal_year, fy_label, guess_mapping,
                     filter_df, is_partial_month, load_and_validate, monthly_summary, sample_data,
                     team_summary, to_excel_bytes, MONTHS)

st.set_page_config(page_title="Test & Utilisation Agent", layout="wide")
st.title("Test & Utilisation Agent")
st.caption("Monthly Actual vs YTD, from your Power BI export")


@st.cache_data(show_spinner=False)
def read_file(data: bytes, name: str) -> pd.DataFrame:
    import io
    return pd.read_csv(io.BytesIO(data)) if name.lower().endswith(".csv") else pd.read_excel(io.BytesIO(data))


with st.sidebar:
    st.header("1. Data")
    file = st.file_uploader("Upload Power BI export (CSV or Excel)", type=["csv", "xlsx"])
    use_sample = st.checkbox("Use sample data (synthetic)", value=file is None)
    st.markdown("**Required columns:**  \n" + ", ".join(REQUIRED_COLS))

try:
    raw = read_file(file.getvalue(), file.name) if (file is not None and not use_sample) else sample_data()
except Exception as e:  # unreadable file
    st.error(f"Could not read file: {e}")
    st.stop()

mapping = None
if any(c not in raw.columns for c in REQUIRED_COLS):
    with st.sidebar.expander("Column mapping", expanded=True):
        st.caption("Map your columns to the required fields.")
        guess = guess_mapping(raw.columns)
        opts = [""] + list(raw.columns)
        mapping = {r: st.selectbox(r, opts, index=opts.index(guess[r]) if guess[r] in opts else 0, key=f"map_{r}")
                   for r in REQUIRED_COLS}

try:
    df, rejected, report = load_and_validate(apply_mapping(raw, mapping))
except ValueError as e:
    st.error(str(e))
    st.stop()

if df.empty:
    st.error("No valid rows after validation. See the data quality panel.")

with st.sidebar:
    st.header("2. Settings")
    fy_start = st.selectbox("Fiscal year starts in", range(1, 13), index=3,
                            format_func=lambda m: MONTHS[m - 1].title())
    target = st.slider("Target utilisation %", 0, 100, 80)

with st.expander(f"Data quality: {report['clean_rows']:,} of {report['total_rows']:,} rows valid",
                 expanded=report["clean_rows"] < report["total_rows"]):
    issues = {k: v for k, v in report.items() if k not in ("total_rows", "clean_rows") and v}
    if issues:
        st.warning("Excluded rows: " + ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in issues.items()))
        st.dataframe(rejected, use_container_width=True, hide_index=True)
        st.download_button("Download rejected rows (CSV)", rejected.to_csv(index=False), "rejected_rows.csv")
    else:
        st.success("No data quality issues found.")

if df.empty:
    st.stop()

# Filters
fys = sorted(fiscal_year(df["Date"], fy_start).unique(), reverse=True)
c1, c2, c3 = st.columns([1, 2, 2])
year = c1.selectbox("Year", fys, format_func=lambda y: fy_label(y, fy_start))
all_teams = sorted(df["Team"].unique())
teams = c2.multiselect("Teams / Projects (empty = all)", all_teams)
dmin, dmax = df["Date"].min().date(), df["Date"].max().date()
rng = c3.date_input("Date range", (dmin, dmax), min_value=dmin, max_value=dmax)
start, end = (rng if isinstance(rng, (list, tuple)) and len(rng) == 2 else (dmin, dmax))

view = filter_df(df, teams or None, start, end)
summary = monthly_summary(view, year, None, fy_start)
if summary.empty:
    st.warning("No data for this selection.")
    st.stop()

data_rows = summary[summary["Has_Data"]]
last = data_rows.iloc[-1]
prev = data_rows.iloc[-2] if len(data_rows) > 1 else None
gaps = summary.loc[~summary["Has_Data"], "Month"].tolist()
if gaps:
    st.info("No data for: " + ", ".join(gaps) + " (shown as 0 in the table).")
if is_partial_month(view, last["Period"]):
    st.warning(f"{last['Month']} looks incomplete (data ends {view['Date'].max().date()}).")


def delta(col):
    return None if prev is None else f"{last[col] - prev[col]:+,.1f} vs {prev['Month']}"


k1, k2, k3, k4, k5 = st.columns(5)
k1.metric(f"Tests executed ({last['Month']})", f"{int(last['Tests_Executed']):,}", delta("Tests_Executed"))
k2.metric("Tests executed YTD", f"{int(last['YTD_Tests_Executed']):,}")
k3.metric("Pass rate YTD", f"{last['YTD_Pass_Rate_%']:.1f}%", delta("Pass_Rate_%"))
k4.metric("Utilisation (month)", f"{last['Utilisation_%']:.1f}%", delta("Utilisation_%"))
k5.metric("Utilisation YTD", f"{last['YTD_Utilisation_%']:.1f}%",
          f"{last['YTD_Utilisation_%'] - target:+.1f} vs target")

tab1, tab2, tab3 = st.tabs(["Trends", "Teams", "Table"])
with tab1:
    a, b = st.columns(2)
    f1 = go.Figure()
    f1.add_bar(x=summary["Month"], y=summary["Utilisation_%"], name="Monthly")
    f1.add_scatter(x=summary["Month"], y=summary["YTD_Utilisation_%"], name="YTD", mode="lines+markers")
    f1.add_hline(y=target, line_dash="dash", annotation_text=f"Target {target}%")
    f1.update_layout(title="Utilisation %", yaxis_range=[0, 105], height=380)
    a.plotly_chart(f1, use_container_width=True)
    f2 = go.Figure()
    f2.add_bar(x=summary["Month"], y=summary["Tests_Executed"], name="Executed")
    f2.add_bar(x=summary["Month"], y=summary["Tests_Passed"], name="Passed")
    f2.add_scatter(x=summary["Month"], y=summary["Pass_Rate_%"], name="Pass rate %", yaxis="y2", mode="lines+markers")
    f2.update_layout(title="Tests & pass rate", barmode="group", height=380,
                     yaxis2=dict(overlaying="y", side="right", range=[0, 105]))
    b.plotly_chart(f2, use_container_width=True)
with tab2:
    ts = team_summary(filter_df(df, teams or None, start, end), year, fy_start)
    if not ts.empty:
        f3 = go.Figure(go.Bar(x=ts["Team"], y=ts["Utilisation_%"],
                              marker_color=["#2e7d32" if v >= target else "#c62828" for v in ts["Utilisation_%"]]))
        f3.add_hline(y=target, line_dash="dash")
        f3.update_layout(title="Utilisation % by team", height=360)
        st.plotly_chart(f3, use_container_width=True)
        st.dataframe(ts, use_container_width=True, hide_index=True)
with tab3:
    st.dataframe(summary, use_container_width=True, hide_index=True)

d1, d2 = st.columns(2)
d1.download_button("Download summary (CSV)", summary.to_csv(index=False), "monthly_ytd_summary.csv")
d2.download_button("Download report (Excel)",
                   to_excel_bytes({"Monthly": summary, "Teams": team_summary(view, year, fy_start),
                                   "Rejected": rejected}),
                   "utilisation_report.xlsx")

st.subheader("3. Ask the agent")
q = st.text_input("e.g. 'utilisation in March', 'best month', 'ytd pass rate', 'utilisation trend'")
if q:
    st.info(answer_question(q, summary))
