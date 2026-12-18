import json
from datetime import datetime, timedelta
import pandas as pd
import streamlit as st
from src.agents.extractor import ContractSchema
from src.engine.db import fetch_audit_history, load_audit_run_by_id


# def _compute_run_kpis(run_id: int) -> tuple[float, float, float, float]:
#     """Computes live Total Invoice Billed, Leakage Identified, Leakage Prevented, and Authorized Waivers for a run."""
#     loaded = load_audit_run_by_id(run_id)
#     if not loaded:
#         return 0.0, 0.0, 0.0, 0.0

#     audit_results = loaded.get("audit_results", {})
#     exc_states = loaded.get("exception_states", {})
#     exceptions_list = audit_results.get("exceptions", [])

#     total_billed = float(audit_results.get("total_billed", 0.0))
#     identified = float(audit_results.get("total_leakage", 0.0) + audit_results.get("total_penalty", 0.0))
#     prevented = 0.0
#     waived = 0.0

#     for idx, exc in enumerate(exceptions_list, start=1):
#         state_obj = exc_states.get(idx) or exc_states.get(str(idx)) or {}
#         stage = state_obj.get("stage", "NEW") if isinstance(state_obj, dict) else "NEW"
#         impact = float(exc.get("impact", 0.0))

#         if stage == "MITIGATED":
#             prevented += impact
#         elif stage == "WAIVED":
#             waived += impact

#     return total_billed, identified, prevented, waived

def _compute_run_kpis(run_id: int) -> tuple[float, float, float, float]:
    """Computes live Total Invoice Billed, Leakage Identified, Leakage Prevented, and Authorized Waivers for a run."""
    loaded = load_audit_run_by_id(run_id)
    if not loaded:
        return 0.0, 0.0, 0.0, 0.0

    audit_results = loaded.get("audit_results", {})
    exc_states = loaded.get("exception_states", {})
    exceptions_list = audit_results.get("exceptions", [])

    total_billed = float(audit_results.get("total_billed", 0.0))
    identified = float(audit_results.get("total_leakage", 0.0) + audit_results.get("total_penalty", 0.0))
    prevented = 0.0
    waived = 0.0

    for idx, exc in enumerate(exceptions_list, start=1):
        state_obj = exc_states.get(idx) or exc_states.get(str(idx)) or {}
        stage = state_obj.get("stage", "NEW") if isinstance(state_obj, dict) else "NEW"
        impact = float(exc.get("impact", 0.0))
        is_sla = "SLA" in exc.get("type", "")

        if stage == "MITIGATED" and not is_sla:
            prevented += impact
        elif stage == "WAIVED":
            waived += impact

    return total_billed, identified, prevented, waived


def render_history_page():
    st.markdown("##### Historical Audit Runs")
    st.caption(
        "Filter past client audits by run date or billing period, export executive KPI summaries to CSV, or select any row to open it in the Workspace."
    )

    history_rows = fetch_audit_history()
    if not history_rows:
        st.info(
            "No historical audit runs recorded yet. Run an audit in **Reconciliation Workspace** to log your first entry."
        )
        return

    enriched_rows = []
    for r in history_rows:
        run_id = int(r[0])
        total_billed, identified, prevented, waived = _compute_run_kpis(run_id)
        enriched_rows.append({
            "Run ID": run_id,
            "Timestamp": r[1],
            "Submitted By": r[2],
            "LLM Engine": r[3],
            "Client": r[4],
            "Projects / SOWs": r[5],
            "Billing Period": r[6] or "Current Cycle",
            "Total Invoice Billed ($)": round(total_billed, 2),
            "Leakage Identified ($)": round(identified, 2),
            "Leakage Prevented ($)": round(prevented, 2),
            "Authorized Waivers ($)": round(waived, 2),
            "Exceptions": int(r[11]),
        })

    df_hist = pd.DataFrame(enriched_rows)
    df_hist["Parsed_Date"] = pd.to_datetime(df_hist["Timestamp"], errors="coerce")

    now = datetime.now()
    f_col1, f_col2, f_col3 = st.columns([2.0, 1.8, 1.2])
    with f_col1:
        date_filter = st.radio(
            "Filter Period",
            options=["Today", "This Week", "This Month", "All Time"],
            horizontal=True,
            label_visibility="collapsed",
        )
    with f_col2:
        search_client = st.text_input(
            "Search",
            placeholder="Filter by client, project, or billing period...",
            label_visibility="collapsed",
        )

    if date_filter == "Today":
        df_filtered = df_hist[df_hist["Parsed_Date"].dt.date == now.date()]
    elif date_filter == "This Week":
        week_start = now.date() - timedelta(days=7)
        df_filtered = df_hist[df_hist["Parsed_Date"].dt.date >= week_start]
    elif date_filter == "This Month":
        df_filtered = df_hist[
            (df_hist["Parsed_Date"].dt.year == now.year)
            & (df_hist["Parsed_Date"].dt.month == now.month)
        ]
    else:
        df_filtered = df_hist

    if search_client.strip():
        q = search_client.strip().lower()
        df_filtered = df_filtered[
            df_filtered["Client"].str.lower().str.contains(q, na=False)
            | df_filtered["Projects / SOWs"].str.lower().str.contains(q, na=False)
            | df_filtered["Billing Period"].str.lower().str.contains(q, na=False)
        ]

    display_df = df_filtered.drop(columns=["Parsed_Date"]).reset_index(drop=True)

    with f_col3:
        st.download_button(
            label="Export CSV",
            icon=":material/download:",
            data=display_df.to_csv(index=False).encode("utf-8"),
            file_name=f"leakage_sentinel_audit_runs_{datetime.now().strftime('%Y%m%d')}.csv",
            mime="text/csv",
            use_container_width=True,
            disabled=display_df.empty
        )

    if display_df.empty:
        st.info(f"No audit runs found for **{date_filter}**.")
        return

    event = st.dataframe(
        display_df,
        use_container_width=True,
        hide_index=True,
        height=360,
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "Total Invoice Billed ($)": st.column_config.NumberColumn(format="$%.2f"),
            "Leakage Identified ($)": st.column_config.NumberColumn(format="$%.2f"),
            "Leakage Prevented ($)": st.column_config.NumberColumn(format="$%.2f"),
            "Authorized Waivers ($)": st.column_config.NumberColumn(format="$%.2f"),
        },
    )

    selected_rows = event.selection.rows if event and event.selection else []
    c_msg, c_btn = st.columns([3.5, 1.5])
    if selected_rows:
        chosen_row = display_df.iloc[selected_rows[0]]
        chosen_id = int(chosen_row["Run ID"])
        c_msg.info(
            f"Selected **Run #{chosen_id}** - **{chosen_row['Client']}** | {chosen_row['Billing Period']} ({chosen_row['Projects / SOWs']}) - Submitted by `{chosen_row['Submitted By']}`"
        )
        if c_btn.button(
            "Open Selected Run", icon=":material/open_in_new:", type="primary", use_container_width=True
        ):
            loaded = load_audit_run_by_id(chosen_id)
            if loaded:
                saved_inv_rows = loaded["audit_results"].get("invoice_records")
                restored_df_inv = pd.DataFrame(saved_inv_rows) if saved_inv_rows else None
                st.session_state.update({
                    "current_run_id": loaded["id"],
                    "billing_period": loaded.get("billing_period", "Current Cycle"),
                    "audit_results": loaded["audit_results"],
                    "extracted_rules": ContractSchema.model_validate_json(
                        loaded["rules_json"]
                    ),
                    "exception_states": loaded["exception_states"],
                    "df_roster": None,
                    "df_invoice": restored_df_inv,
                    "contract_text": (
                        f"[Loaded Historical Audit Run #{loaded['id']} • Submitted by {loaded['auditor_email']} on {loaded['timestamp']}. Raw PII source files purged per retention policy.]"
                    ),
                    "active_dialog": None,
                    "nav_page": "Reconciliation Workspace",
                })
                st.rerun()
    else:
        c_msg.caption(
            "Click any checkbox on the left of a table row to select a run and open it in the Workspace."
        )
