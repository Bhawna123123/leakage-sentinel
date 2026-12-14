import streamlit as st
from src.views.workspace_components.ingestion import render_ingestion_panel
from src.views.workspace_components.reports import render_kpi_and_analytics
from src.views.workspace_components.queue import render_two_panel_queue
from src.engine.db import fetch_run_states


def render_workspace_page(user_email: str, user_perms: dict):
    render_ingestion_panel(user_email, user_perms)

    if st.session_state.get("audit_results") is not None:
        st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)
        audit_results = st.session_state["audit_results"]
        extracted_rules = st.session_state["extracted_rules"]
        active_provider = st.session_state["selected_provider"]
        active_api_key = st.session_state["custom_api_key"]

        active_run_id = st.session_state.get("current_run_id")
        if active_run_id:
            latest_states = fetch_run_states(active_run_id)
            if latest_states is not None:
                st.session_state["exception_states"] = latest_states

        render_kpi_and_analytics(audit_results, extracted_rules)
        st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)
        render_two_panel_queue(
            audit_results,
            extracted_rules,
            user_email,
            user_perms,
            active_provider,
            active_api_key,
        )