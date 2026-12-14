import pandas as pd
import streamlit as st
from src.engine.db import fetch_decision_history

def render_governance_page():
    st.markdown("##### Governance Decisions & Waiver Audit Trail")
    st.caption("End-to-end chronological audit log tracking every exception from Analyst submission through Finance-Admin authorization and remediation closure.")

    decision_rows = fetch_decision_history()
    if not decision_rows:
        st.info("No governance events recorded yet.")
        return

    df_dec = pd.DataFrame(
        decision_rows,
        columns=["Decision ID", "Run ID", "Timestamp", "Actor Email", "Client", "Project", "Resource", "Exception Type", "Impact ($)", "Lifecycle Event", "Justification / Reference"]
    )
    df_dec["Run ID"] = df_dec["Run ID"].apply(lambda x: f"#{int(x)}" if pd.notna(x) else "—")

    f1, f2, f3 = st.columns([1.2, 1.5, 1.8])
    with f1:
        run_options = ["All Runs"] + list(dict.fromkeys(df_dec["Run ID"].tolist()))
        run_filter = st.selectbox("Filter by Run ID", options=run_options, label_visibility="collapsed")
    with f2:
        decision_filter = st.selectbox(
            "Filter by Event",
            options=["All Events", "DETECTED", "RAISED_FOR_APPROVAL", "AUTHORIZED", "WAIVED", "BILLING_REMEDIATED", "IT_TICKET_EMAILED"],
            label_visibility="collapsed"
        )
    with f3:
        search_term = st.text_input("Search", placeholder="Search actor email or resource...", label_visibility="collapsed")

    if run_filter != "All Runs":
        df_dec = df_dec[df_dec["Run ID"] == run_filter]

    if decision_filter != "All Events":
        df_dec = df_dec[df_dec["Lifecycle Event"] == decision_filter]

    if search_term.strip():
        q = search_term.strip().lower()
        df_dec = df_dec[
            df_dec["Actor Email"].str.lower().str.contains(q, na=False) |
            df_dec["Resource"].str.lower().str.contains(q, na=False)
        ]

    st.dataframe(df_dec, use_container_width=True, hide_index=True, height=360)
