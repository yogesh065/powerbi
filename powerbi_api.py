"""Pull a table straight from a Power BI semantic model via the REST executeQueries API (DAX).
Uses a service principal (client credentials). Requirements:
  - Azure AD app registration (free) with a client secret
  - Tenant settings: 'Allow service principals to use Power BI APIs' and 'Dataset Execute Queries REST API'
  - Service principal added as Member/Contributor of the workspace (service principals cannot use My workspace)
"""
from __future__ import annotations

import re

import pandas as pd
import requests

TOKEN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
SCOPE = "https://analysis.windows.net/powerbi/api/.default"
QUERY_URL = "https://api.powerbi.com/v1.0/myorg/groups/{group}/datasets/{dataset}/executeQueries"


def get_token(tenant_id: str, client_id: str, client_secret: str, timeout: int = 30) -> str:
    r = requests.post(TOKEN_URL.format(tenant=tenant_id), timeout=timeout, data={
        "grant_type": "client_credentials", "client_id": client_id,
        "client_secret": client_secret, "scope": SCOPE})
    if r.status_code != 200:
        raise RuntimeError(f"Azure AD token error {r.status_code}: {r.text[:300]}")
    return r.json()["access_token"]


def clean_column(name: str) -> str:
    """'Table[Column]' or '[Measure]' -> 'Column'."""
    m = re.search(r"\[([^\]]+)\]$", name)
    return m.group(1) if m else name


def rows_to_df(payload: dict) -> pd.DataFrame:
    res = payload["results"][0]
    if "error" in res:
        raise RuntimeError(f"DAX error: {res['error']}")
    rows = res["tables"][0]["rows"]
    df = pd.DataFrame(rows)
    return df.rename(columns={c: clean_column(c) for c in df.columns})


def execute_dax(token: str, group_id: str, dataset_id: str, dax: str, timeout: int = 120) -> pd.DataFrame:
    r = requests.post(QUERY_URL.format(group=group_id, dataset=dataset_id), timeout=timeout,
                      headers={"Authorization": f"Bearer {token}"},
                      json={"queries": [{"query": dax}], "serializerSettings": {"includeNulls": True}})
    if r.status_code != 200:
        raise RuntimeError(f"Power BI API error {r.status_code}: {r.text[:300]}")
    return rows_to_df(r.json())


def fetch_table(tenant_id, client_id, client_secret, group_id, dataset_id, dax) -> pd.DataFrame:
    return execute_dax(get_token(tenant_id, client_id, client_secret), group_id, dataset_id, dax)
