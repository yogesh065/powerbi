"""
Test & Utilisation Agent - Streamlit app
Upload a Power BI export (CSV/Excel) -> validated Monthly Actual, YTD, Pass Rate, Utilisation + Q&A.
Run:  pip install -r requirements.txt && streamlit run app.py
"""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from gemini_agent import DEFAULT_MODEL, ask_gemini
from powerbi_api import fetch_table
from metrics import (REQUIRED_COLS, answer_question, apply_mapping, fiscal_year, fy_label, guess_mapping,
                     filter_df, is_partial_month, load_and_validate, monthly_summary, sample_data,
                     team_summary, to_excel_bytes, MONTHS)

st.set_page_config(page_title="Test & Utilisation Agent", layout="wide")
st.title("Test & Utilisation Agent")
st.caption("Monthly Actual vs YTD, from your Power BI export")


def _secret(key, default=""):
    try:
        return st.secrets.get(key, default)
    except Exception:  # no secrets.toml
        return default


@st.cache_data(show_spinner=False)
def read_file(data: bytes, name: str) -> pd.DataFrame:
    import io
    return pd.read_csv(io.BytesIO(data)) if name.lower().endswith(".csv") else pd.read_excel(io.BytesIO(data))


with st.sidebar:
    st.header("1. Data")
    source = st.radio("Source", ["Upload file", "Power BI API", "Sample data"], horizontal=True)
    file = None
    if source == "Upload file":
        file = st.file_uploader("Upload Power BI export (CSV or Excel)", type=["csv", "xlsx"])
    elif source == "Power BI API":
        pbi = dict(_secret("powerbi", {}) or {})
        with st.expander("Power BI connection", expanded=not pbi):
            tenant = st.text_input("Tenant ID", pbi.get("tenant_id", ""))
            client = st.text_input("Client ID", pbi.get("client_id", ""))
            secret = st.text_input("Client secret", pbi.get("client_secret", ""), type="password")
            group = st.text_input("Workspace (group) ID", pbi.get("group_id", ""))
            dataset = st.text_input("Dataset ID", pbi.get("dataset_id", ""))
            dax = st.text_area("DAX query", pbi.get("dax", "EVALUATE 'Utilisation'"))
        if st.button("Fetch from Power BI", type="primary"):
            try:
                with st.spinner("Querying Power BI..."):
                    st.session_state["pbi_df"] = fetch_table(tenant, client, secret, group, dataset, dax)
            except Exception as e:
                st.error(str(e))
    st.markdown("**Required columns:**  \n" + ", ".join(REQUIRED_COLS))


try:
    if source == "Upload file" and file is not None:
        raw = read_file(file.getvalue(), file.name)
    elif source == "Power BI API" and "pbi_df" in st.session_state:
        raw = st.session_state["pbi_df"]
    else:
        if source != "Sample data":
            st.info("Showing sample data until you upload a file or fetch from Power BI.")
        raw = sample_data()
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
    df, rejected, report = load_and_validate(apply_mapping(raw, mapping), return_report=True)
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
    st.header("3. AI agent")
    gem_key = _secret("GEMINI_API_KEY") or st.text_input("Gemini API key (free tier)", type="password",
                                                         help="Get one free at aistudio.google.com/apikey")
    gem_model = _secret("GEMINI_MODEL", DEFAULT_MODEL)
    st.caption(f"Gemini: {'on (' + gem_model + ')' if gem_key else 'off, using rule-based answers'}")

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

st.subheader("Ask the agent")
st.caption("Only the aggregated monthly summary is sent to Gemini, never raw rows.")
hist = st.session_state.setdefault("chat", [])
for h in hist:
    st.chat_message(h["role"]).write(h["text"])
q = st.text_input("e.g. 'utilisation in March', 'why did utilisation drop?', 'ytd pass rate'")
cq1, cq2 = st.columns([1, 6])
if cq2.button("Clear chat"):
    st.session_state["chat"] = []
    st.rerun()
if q and st.session_state.get("last_q") != q:
    st.session_state["last_q"] = q
    meta = {"Year": fy_label(year, fy_start), "Teams": ", ".join(teams) or "All",
            "Date range": f"{start} to {end}", "Target utilisation %": target}
    with st.spinner("Thinking..."):
        ans, src = ask_gemini(q, summary, gem_key, gem_model, meta, hist)
    hist += [{"role": "user", "text": q}, {"role": "assistant", "text": ans}]
    st.info(ans)
    st.caption(f"Answered by: {src}")
