---
title: Test Utilisation Agent
emoji: 📊
colorFrom: blue
colorTo: green
sdk: docker
app_port: 8501
pinned: false
---
# Test & Utilisation Agent
Monthly Actual vs YTD for test and utilisation data. Upload a CSV/Excel export from Power BI.
Required columns: Date, Team, Tests_Executed, Tests_Passed, Hours_Available, Hours_Used.

## AI agent (Gemini free tier)
1. Create a free key at https://aistudio.google.com/apikey
2. Streamlit Cloud: App settings -> Secrets, add `GEMINI_API_KEY = "..."` (optional `GEMINI_MODEL`, default `gemini-3.8-flash`).
   Locally: copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml`.
3. Only the aggregated monthly summary is sent to Gemini, never raw rows. With no key, or when the free-tier limit is hit, the app falls back to rule-based answers.

## Power BI API (optional)
Choose **Power BI API** as the source in the sidebar. Requirements:
- Azure AD app registration (free) with a client secret
- Power BI admin enables "Allow service principals to use Power BI APIs" and "Dataset Execute Queries REST API"
- Add the service principal to the workspace as Member/Contributor (service principals can't use My workspace)
- Put the IDs in the `[powerbi]` secrets section, and a DAX query that returns the required columns, e.g.
  `EVALUATE SELECTCOLUMNS('Utilisation', "Date", [Date], "Team", [Team], ...)`
