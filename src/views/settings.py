import os
import sqlite3
import pandas as pd
import streamlit as st
from src.engine.db import DB_PATH, get_setting, set_setting

def render_settings_page(user_perms: dict):
    st.markdown("##### System & AI Engine Configuration")
    
    if not user_perms["can_configure_ai"]:
        st.warning("System & AI Engine configuration is restricted to **Admin** roles only.")
        return

    saved_provider = get_setting("default_provider", "Gemini")
    saved_it_email = get_setting("it_helpdesk_email", os.environ.get("IT_HELPDESK_EMAIL", "it-security-desk@company.com"))

    gemini_ready = bool(os.environ.get("GEMINI_API_KEY", "").strip())
    openai_ready = bool(os.environ.get("OPENAI_API_KEY", "").strip())
    smtp_ready = bool(os.environ.get("SMTP_HOST", "").strip() and os.environ.get("SMTP_USER", "").strip() and os.environ.get("SMTP_PASS", "").strip())

    with st.container(border=True):
        st.markdown("###### Default AI Engine")
        provider_options = ["AWS Bedrock (Open AI)", "Gemini"]
        saved_provider = get_setting("default_provider", "AWS Bedrock (Open AI)")
        default_idx = provider_options.index(saved_provider) if saved_provider in provider_options else 0
        provider_choice = st.radio(
            "Active Default AI Engine",
            options=provider_options,
            index=default_idx,
            horizontal=True,
        )

        if provider_choice == "AWS Bedrock":
            key_configured = bool(
                os.environ.get("AWS_BEARER_TOKEN_BEDROCK", "").strip()
                or (os.environ.get("AWS_ACCESS_KEY_ID", "").strip() and os.environ.get("AWS_SECRET_ACCESS_KEY", "").strip())
            )
            key_label = "AWS_BEARER_TOKEN_BEDROCK / AWS IAM Credentials"
        else:
            key_configured = bool(os.environ.get("GEMINI_API_KEY", "").strip())
            key_label = "GEMINI_API_KEY"

        st.caption(f"**AI Engine Access Credentials Configured in Environment (.env) File**")

        st.markdown("---")
        st.markdown("###### Enterprise Identity Provider (SSO)")
        saved_sso = get_setting("sso_provider_mode", "Microsoft")
        sso_choice = st.radio(
            "Active Login Provider(s)",
            options=["Microsoft", "Google", "All"],
            index=["Microsoft", "Google", "All"].index(saved_sso) if saved_sso in ["Microsoft", "Google", "All"] else 0,
            horizontal=True,
            help="Controls which OIDC provider button(s) appear on the sign-in screen."
        )

        st.markdown("---")
        st.markdown("###### IT Security Ticketing Endpoint (For SLA Breaches)")
        it_email_input = st.text_input(
            "IT Helpdesk / ServiceNow Intake Email",
            value=saved_it_email,
            help="Persisted in SQLite. SLA access revocation tickets are emailed directly to this address."
        )
        st.caption(f"**SMTP Mail Server Configured in Environment (.env) File**")

        st.markdown("---")
        st.markdown("###### Autonomous Remediation Guardrails")
        auto_sla_enabled = get_setting("auto_remediate_sla", "True") == "True"
        auto_rate_cap = float(get_setting("auto_remediate_rate_cap", "0.0") or 0.0)

        new_auto_sla = st.checkbox(
            "Auto-dispatch IT Security revocation tickets for offboarding SLA breaches",
            value=auto_sla_enabled,
            help="Automatically transitions SLA breaches to MITIGATED and logs an IT IAM revocation ticket upon audit completion.",
        )
        new_rate_cap = st.number_input(
            "Auto-remediate minor billing variances up to ($ USD)",
            min_value=0.0,
            step=250.0,
            value=auto_rate_cap,
            help="Set to $0.00 to require human approval for all billing variances.",
        )

        if st.button("Save Global Configuration", type="primary"):
            set_setting("default_provider", provider_choice)
            set_setting("sso_provider_mode", "Both")
            set_setting("it_helpdesk_email", it_email_input.strip())
            set_setting("auto_remediate_sla", "True" if new_auto_sla else "False")
            set_setting("auto_remediate_rate_cap", str(float(new_rate_cap)))
            st.session_state["selected_provider"] = provider_choice
            st.success(f"Saved! Global AI Engine: **{provider_choice}** | IT Ticketing Email: **{it_email_input.strip()}**")
            st.rerun()

