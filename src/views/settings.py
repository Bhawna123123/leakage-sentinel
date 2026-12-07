import os
import sqlite3
import pandas as pd
import streamlit as st
from src.engine.db import DB_PATH, get_setting, set_setting, reset_audit_database

def render_settings_page(user_perms: dict):
    st.markdown("##### System & AI Engine Configuration")
    st.caption("Admin changes persist globally across all sessions. API keys and SMTP secrets are managed strictly via server `.env` variables.")

    if not user_perms["can_configure_ai"]:
        st.warning("🔒 System & AI Engine configuration is restricted to **Admin** roles.")
        return

    saved_provider = get_setting("default_provider", "Gemini")
    saved_it_email = get_setting("it_helpdesk_email", os.environ.get("IT_HELPDESK_EMAIL", "it-security-desk@company.com"))

    gemini_ready = bool(os.environ.get("GEMINI_API_KEY", "").strip())
    openai_ready = bool(os.environ.get("OPENAI_API_KEY", "").strip())
    smtp_ready = bool(os.environ.get("SMTP_HOST", "").strip() and os.environ.get("SMTP_USER", "").strip() and os.environ.get("SMTP_PASS", "").strip())

    with st.container(border=True):
        st.markdown("###### 🤖 Default AI Extraction Engine")
        provider_choice = st.radio(
            "Select Active LLM Provider",
            options=["Gemini", "OpenAI"],
            index=0 if saved_provider == "Gemini" else 1,
            horizontal=True
        )

        c1, c2 = st.columns(2)
        c1.info(f"**GEMINI_API_KEY (.env):** {'✅ Configured' if gemini_ready else '⚠️ Missing'}")
        c2.info(f"**OPENAI_API_KEY (.env):** {'✅ Configured' if openai_ready else '⚠️ Missing'}")

        st.markdown("---")
        st.markdown("###### 🎫 IT Security Ticketing Endpoint (SLA Breaches)")
        it_email_input = st.text_input(
            "IT Helpdesk / ServiceNow Intake Email",
            value=saved_it_email,
            help="Persisted in SQLite. SLA access revocation tickets are emailed directly to this address."
        )
        st.caption(f"**SMTP Mail Server (.env):** {'✅ Live TLS Enabled' if smtp_ready else 'ℹ️ Demo Mode (Set SMTP_HOST, SMTP_USER, SMTP_PASS in .env for live dispatch)'}")

        if st.button("💾 Save Global Configuration", type="primary"):
            set_setting("default_provider", provider_choice)
            set_setting("it_helpdesk_email", it_email_input.strip())
            st.session_state["selected_provider"] = provider_choice
            st.success(f"Saved! Global AI Engine: **{provider_choice}** | IT Ticketing Email: **{it_email_input.strip()}**")
            st.rerun()

    st.markdown("<br>", unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown("###### 🗄️ SQLite Database Inspector & Demo Reset")
        st.caption("Inspect live database tables or clear test audit runs before a live presentation.")

        table_choice = st.selectbox(
            "Inspect Table",
            options=["audit_runs", "exception_decisions", "users", "system_settings"]
        )
        conn = sqlite3.connect(DB_PATH)
        df_table = pd.read_sql_query(f"SELECT * FROM {table_choice}", conn)
        conn.close()
        st.dataframe(df_table, use_container_width=True, hide_index=True)

        st.markdown("---")
        c_warn, c_rst = st.columns([3, 1.2])
        c_warn.caption("⚠️ **Demo Reset:** Deletes all audit runs and governance logs while keeping authorized users & settings.")
        if c_rst.button("🗑️ Clear Audit History", type="secondary", use_container_width=True):
            reset_audit_database()
            st.session_state["audit_results"] = None
            st.session_state["extracted_rules"] = None
            st.session_state["exception_states"] = {}
            st.success("Audit history & governance trail cleared!")
            st.rerun()
