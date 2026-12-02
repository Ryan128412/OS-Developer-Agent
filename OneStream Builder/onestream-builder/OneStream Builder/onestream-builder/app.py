"""OneStream Builder dashboard.  Run:  streamlit run app.py

Upload the client's trial balance / mapping workbooks, point each input at the right sheet
and columns, review validation, download the XML. No AI calls, no tokens.
"""
from __future__ import annotations

import copy
import hashlib
import json

import pandas as pd
import streamlit as st

from osbuilder import load_config, load_workbooks, run
from osbuilder.ingest import apply_header_row, find_column, find_sheet

st.set_page_config(page_title="OneStream Builder", layout="wide")

SECTION_LABELS = {
    "trial_balance": "Trial balance",
    "account_mapping": "Account mapping",
    "hierarchy": "Account hierarchy (optional)",
    "entity_mapping": "Entity mapping (optional)",
    "security": "Security (optional)",
}
REQUIRED = {"trial_balance": {"entity", "account", "amount"}, "account_mapping": {"source", "target"},
            "hierarchy": {"member"}, "entity_mapping": {"source", "target"}, "security": {"group"}}
NONE = "(none)"


# ---------------------------------------------------------------- sidebar: settings

st.sidebar.title("Settings")
cfg_file = st.sidebar.file_uploader("Load a saved client config (.json)", type=["json"])
base_cfg = json.load(cfg_file) if cfg_file else load_config()
cfg = copy.deepcopy(base_cfg)
ver = hashlib.md5(json.dumps(base_cfg, sort_keys=True).encode()).hexdigest()[:8]   # resets widgets on new config

with st.sidebar.expander("OneStream application", expanded=True):
    cfg["onestream_version"] = st.text_input("OneStream version", cfg["onestream_version"], key="v" + ver)
    cfg["cube"] = st.text_input("Cube", cfg["cube"], key="c" + ver)
    cfg["account_dimension"] = st.text_input("Account dimension", cfg["account_dimension"], key="ad" + ver)
    cfg["entity_dimension"] = st.text_input("Entity dimension", cfg["entity_dimension"], key="ed" + ver)
    cfg["top_entity"] = st.text_input("Top entity", cfg["top_entity"], key="te" + ver)
    cfg["default_currency"] = st.text_input("Default currency", cfg["default_currency"], key="cur" + ver)
    cfg["scenario"] = st.text_input("Scenario", cfg["scenario"], key="sc" + ver)

with st.sidebar.expander("Trial balance rules"):
    cfg["default_period"] = st.text_input("Period if the TB has none (e.g. 2026M12)", cfg.get("default_period", ""),
                                          key="dp" + ver)
    cfg["tolerance"] = st.number_input("Tolerance", value=float(cfg["tolerance"]), step=0.01, key="tol" + ver)
    cfg["require_balanced_tb"] = st.checkbox("Out-of-balance TB is an error", cfg["require_balanced_tb"],
                                             key="bal" + ver)
    signs = ["debit_positive", "natural"]
    cfg["tb_sign_convention"] = st.selectbox("TB sign convention", signs,
                                             index=signs.index(cfg.get("tb_sign_convention", "debit_positive")),
                                             key="sign" + ver)
    views = ["YTD", "Periodic"]
    cfg["tb_amount_view"] = st.selectbox("TB amounts are", views, index=views.index(cfg.get("tb_amount_view", "YTD")),
                                         key="tbv" + ver)


# ---------------------------------------------------------------- main: upload

st.title("OneStream Builder")
st.caption("Client trial balance and mapping files in, OneStream XML out. Runs locally with no AI calls.")

uploads = st.file_uploader("Client Excel workbooks (TB, mappings, hierarchy, security)",
                           type=["xlsx", "xlsm", "xls"], accept_multiple_files=True)
if not uploads:
    st.info("Upload one or more workbooks to start. Try samples/sample_client_tb.xlsx (run samples/make_sample.py).")
    st.stop()


@st.cache_data(show_spinner="Reading workbooks...")
def _read(blobs: tuple) -> dict:
    import io
    files = []
    for name, data in blobs:
        f = io.BytesIO(data)
        f.name = name
        files.append(f)
    return load_workbooks(files)


sheets = _read(tuple((u.name, u.getvalue()) for u in uploads))
sheet_names = list(sheets)
st.success("Found %d sheet(s): %s" % (len(sheet_names), ", ".join(sheet_names)))

# ---------------------------------------------------------------- column picker

st.header("1. Point to the data")
st.caption("Defaults come from the config. Change anything that doesn't match this client's files, "
           "then save the config so the next run for this client is one click.")

for sec, label in SECTION_LABELS.items():
    scfg = cfg["sheets"].setdefault(sec, {"columns": {}})
    with st.expander(label, expanded=sec in ("trial_balance", "account_mapping")):
        guess = find_sheet(sheets, scfg.get("sheet", ""))
        opts = [NONE] + sheet_names
        c1, c2 = st.columns([3, 1])
        chosen = c1.selectbox("Sheet", opts, index=opts.index(guess) if guess else 0, key="%s_sheet_%s" % (sec, ver))
        hr = c2.number_input("Header row", min_value=1, value=int(scfg.get("header_row", 1)),
                             key="%s_hr_%s" % (sec, ver))
        scfg["header_row"] = int(hr)
        if chosen == NONE:
            scfg["sheet"] = ""
            scfg["optional"] = True if sec not in ("trial_balance", "account_mapping") else scfg.get("optional", False)
            continue
        scfg["sheet"] = chosen
        df = apply_header_row(sheets[chosen], hr)
        cols = [NONE] + [str(c) for c in df.columns]
        grid = st.columns(len(scfg["columns"]) or 1)
        for i, (logical, header) in enumerate(list(scfg["columns"].items())):
            g = find_column(df, header)
            star = " *" if logical in REQUIRED[sec] else ""
            pick = grid[i].selectbox(logical.replace("_", " ").title() + star, cols,
                                     index=cols.index(str(g)) if g is not None else 0,
                                     key="%s_%s_%s" % (sec, logical, ver))
            scfg["columns"][logical] = "" if pick == NONE else pick
        st.dataframe(df.head(8).astype(str), use_container_width=True)

st.download_button("Save this client config", json.dumps(cfg, indent=2), file_name="client_config.json",
                   mime="application/json")

# ---------------------------------------------------------------- run

st.header("2. Validate and generate")
if st.button("Run", type="primary"):
    st.session_state["result"] = run(config=cfg, sheets=sheets)

res = st.session_state.get("result")
if res is None:
    st.stop()

issues = res.issues
n_err = int((issues["level"] == "ERROR").sum())
n_warn = int((issues["level"] == "WARNING").sum())
m = st.columns(5)
m[0].metric("Errors", n_err)
m[1].metric("Warnings", n_warn)
m[2].metric("TB lines", len(res.project.tb))
m[3].metric("Accounts", len(res.project.accounts.members) if res.project.accounts else 0)
m[4].metric("Cube views", len(res.reports))

if n_err:
    st.error("Fix the errors below (usually in the client's mapping file) before loading anything into OneStream.")
else:
    st.success("No errors. Review warnings, then load into a DEV application first.")

t_issues, t_tie, t_exp, t_files = st.tabs(["Issues", "Tie-out", "Expected values", "Files"])
with t_issues:
    levels = st.multiselect("Show", ["ERROR", "WARNING", "INFO"], default=["ERROR", "WARNING"])
    st.dataframe(issues[issues["level"].isin(levels)], use_container_width=True, hide_index=True)
with t_tie:
    st.caption("Source TB total vs. total that made it through mapping, per entity and period.")
    st.dataframe(res.tables.get("tieout", pd.DataFrame()), use_container_width=True, hide_index=True)
with t_exp:
    st.caption("What OneStream should show after the load. Compare with the TB_Validation cube view.")
    st.dataframe(res.tables.get("expected", pd.DataFrame()), use_container_width=True, hide_index=True)
with t_files:
    for name, content in res.files.items():
        if name.endswith(".xml"):
            with st.expander(name):
                st.code(content[:20000] + ("\n... (truncated)" if len(content) > 20000 else ""), language="xml")

st.download_button("Download everything (.zip)", res.zip_bytes(), file_name="onestream_build.zip",
                   mime="application/zip", type="primary" if not n_err else "secondary")
if n_err:
    st.caption("The download is available so you can review it, but don't load it while errors remain.")
