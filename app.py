"""
Test & Utilisation Agent - starter Streamlit app
------------------------------------------------
Step 1: Export your Power BI table to CSV/Excel (or later, pull it via the Power BI REST API).
Step 2: Upload it here.
Step 3: The app computes Monthly Actual, YTD, Utilisation % and answers simple questions.

Run:  pip install streamlit pandas openpyxl
      streamlit run app.py
"""
import pandas as pd
import streamlit as st

from metrics import REQUIRED_COLS, load_and_validate, monthly_summary, answer_question, sample_data

st.set_page_config(page_title="Test & Utilisation Agent", layout="wide")
st.title("Test & Utilisation Agent")
st.caption("Monthly Actual vs YTD, from your Power BI export")

with st.sidebar:
    st.header("1. Data")
    file = st.file_uploader("Upload Power BI export (CSV or Excel)", type=["csv", "xlsx"])
    use_sample = st.checkbox("Use sample data (synthetic)", value=file is None)
    st.markdown("**Required columns:**  \n" + ", ".join(REQUIRED_COLS))

try:
    if file is not None and not use_sample:
        raw = pd.read_csv(file) if file.name.endswith(".csv") else pd.read_excel(file)
    else:
        raw = sample_data()
    df = load_and_validate(raw)
except ValueError as e:
    st.error(str(e))
    st.stop()

# Filters
c1, c2 = st.columns(2)
year = c1.selectbox("Year", sorted(df["Date"].dt.year.unique(), reverse=True))
teams = ["All"] + sorted(df["Team"].unique())
team = c2.selectbox("Team / Project", teams)

summary = monthly_summary(df, year, None if team == "All" else team)

if summary.empty:
    st.warning("No data for this selection.")
    st.stop()

# KPI cards (latest month)
last = summary.iloc[-1]
k1, k2, k3, k4 = st.columns(4)
k1.metric(f"Tests executed ({last['Month']})", f"{int(last['Tests_Executed']):,}")
k2.metric("Tests executed YTD", f"{int(last['YTD_Tests_Executed']):,}")
k3.metric("Utilisation (month)", f"{last['Utilisation_%']:.1f}%")
k4.metric("Utilisation YTD", f"{last['YTD_Utilisation_%']:.1f}%")

st.subheader("Monthly Actual vs YTD")
st.dataframe(summary, use_container_width=True, hide_index=True)

st.subheader("Utilisation trend")
st.line_chart(summary.set_index("Month")[["Utilisation_%", "YTD_Utilisation_%"]])

st.download_button("Download summary (CSV)", summary.to_csv(index=False), "monthly_ytd_summary.csv")

st.subheader("2. Ask the agent")
q = st.text_input("e.g. 'utilisation in March', 'best month', 'ytd pass rate'")
if q:
    st.info(answer_question(q, summary))
