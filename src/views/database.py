import sqlite3
import pandas as pd
import streamlit as st
from src.engine.db import DB_PATH, reset_audit_database, init_db


def render_database_page(user_perms: dict):
    """Admin-only relational database explorer and audit history maintenance page."""
    if not user_perms.get("can_configure_ai", False):
        st.error("Access Denied: Only System Administrators can inspect the database.")
        return

    init_db()
    st.markdown("##### Database Explorer & Schema Inspector")
    st.caption(
        "Inspect live SQLite tables, verify foreign-key relationships, or reset audit history between demo runs."
    )

    tables = [
        "audit_runs",
        "audit_invoice_lines",
        "exception_decisions",
        "users",
        "system_settings",
    ]

    with st.container(border=True):
        c_sel, c_btn = st.columns([3.0, 1.2], vertical_alignment="bottom")
        selected_table = c_sel.selectbox("Inspect Table", options=tables, index=0)
        if c_btn.button("Refresh Table", icon=":material/refresh:", use_container_width=True):
            st.rerun()

        conn = sqlite3.connect(DB_PATH)
        df_table = pd.read_sql_query(f"SELECT * FROM {selected_table}", conn)
        conn.close()

        st.caption(f"Showing **{len(df_table):,}** row(s) from `{selected_table}`")
        st.dataframe(df_table, use_container_width=True, hide_index=True)

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    with st.container(border=True):
        st.markdown("###### Demo & Audit History Maintenance")
        st.caption(
            "Clears all rows from `audit_runs`, `audit_invoice_lines`, and `exception_decisions` while preserving provisioned users and AI engine settings."
        )
        if st.button("Clear Audit History", icon=":material/delete_sweep:", type="secondary"):
            clear_audit_history()
            for k in ["current_run_id", "audit_results", "extracted_rules", "df_roster", "df_invoice", "exception_states"]:
                st.session_state.pop(k, None)
            st.success("Audit history cleared. Next run will start at Run #1.")
            st.rerun()
