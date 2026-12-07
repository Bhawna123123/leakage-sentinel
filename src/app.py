import os
import sys
import time
import uuid

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from dotenv import load_dotenv
from src.engine.db import get_user_permissions, get_setting
from src.views.governance import render_governance_page
from src.views.history import render_history_page
from src.views.login import render_access_denied_screen, render_login_screen
from src.views.settings import render_settings_page
from src.views.users import render_users_page
from src.views.workspace import render_workspace_page
import streamlit as st
import streamlit.components.v1 as components

load_dotenv()

st.set_page_config(
    page_title="Leakage Sentinel | Revenue Assurance",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

if os.path.exists(".streamlit/custom.css"):
    with open(".streamlit/custom.css") as f:
        st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)


@st.cache_resource
def get_active_sessions() -> dict:
    """Server-side registry of active user sessions (wipes automatically on server restart)."""
    return {}


IDLE_TIMEOUT_SECONDS = 15 * 60  # 15 minutes of inactivity
active_sessions = get_active_sessions()

# --- 1. GOOGLE OIDC SSO GATE ---
if not st.user.is_logged_in:
    render_login_screen()
    st.stop()

user_email_check = st.user.get("email", "").strip().lower()
token_exp = st.user.get("exp", 0)
now = time.time()

# --- 2. SERVER-RESTART & IDLE SESSION SECURITY GUARD ---
# A) Force logout if ?force_logout=1 was triggered by the 15-min inactivity timer
if st.query_params.get("force_logout") == "1":
    active_sessions.pop(user_email_check, None)
    st.query_params.clear()
    st.session_state.clear()
    st.logout()
    st.stop()

# B) Distinguish a fresh Google login from a stale pre-restart OIDC cookie
session_record = active_sessions.get(user_email_check)

if session_record is None:
    # Google OIDC tokens are issued for 1 hour (iat = exp - 3600).
    # If issued within the last 60 seconds, this is a brand-new login -> allow & register!
    token_issued_at = token_exp - 3600 if token_exp else now
    if (now - token_issued_at) <= 60:
        active_sessions[user_email_check] = {"last_active": now, "token_exp": token_exp}
    else:
        # Stale OIDC cookie from before server restart -> force fresh sign-in
        st.session_state.clear()
        st.logout()
        st.stop()
else:
    # C) Enforce 15-minute inactivity timeout across all tabs
    if (now - session_record["last_active"]) > IDLE_TIMEOUT_SECONDS:
        active_sessions.pop(user_email_check, None)
        st.session_state.clear()
        st.logout()
        st.stop()
    session_record["last_active"] = now

# D) Client-side 15-minute inactivity auto-logout watcher
components.html(
    f"""
    <script>
    (function() {{
        const TIMEOUT_MS = {IDLE_TIMEOUT_SECONDS * 1000};
        let timer;
        function triggerLogout() {{
            try {{
                const url = new URL(window.top.location.href);
                url.searchParams.set("force_logout", "1");
                window.top.location.href = url.toString();
            }} catch (e) {{
                window.top.location.search = "?force_logout=1";
            }}
        }}
        function resetTimer() {{
            clearTimeout(timer);
            timer = setTimeout(triggerLogout, TIMEOUT_MS);
        }}
        try {{
            ['mousemove', 'mousedown', 'keypress', 'scroll', 'touchstart'].forEach(evt => {{
                window.top.document.addEventListener(evt, resetTimer, true);
            }});
        }} catch (e) {{}}
        resetTimer();
    }})();
    </script>
    """,
    height=0,
    width=0,
)

# --- 3. FETCH USER ROLES & PERMISSIONS FROM DATABASE ---
user_email = st.user.get("email", "").strip().lower()
user_name = st.user.get("name", user_email)
user_perms = get_user_permissions(user_email)

if user_perms is None:
    render_access_denied_screen(user_email)
    st.stop()

current_role = user_perms["role_name"]

active_provider = get_setting("default_provider", "Gemini")
active_api_key = (
    os.environ.get("GEMINI_API_KEY", "")
    if active_provider == "Gemini"
    else os.environ.get("OPENAI_API_KEY", "")
)

st.session_state["selected_provider"] = active_provider
st.session_state["custom_api_key"] = active_api_key
st.session_state["it_helpdesk_email"] = get_setting(
    "it_helpdesk_email", os.environ.get("IT_HELPDESK_EMAIL", "it-security-desk@company.com")
)

defaults = {
    "audit_results": None,
    "extracted_rules": None,
    "contract_text": None,
    "df_roster": None,
    "df_invoice": None,
}
# defaults = {
#     "audit_results": None,
#     "extracted_rules": None,
#     "contract_text": None,
#     "df_roster": None,
#     "df_invoice": None,
#     "selected_provider": "Gemini",
#     "custom_api_key": os.environ.get("GEMINI_API_KEY", ""),
#     "it_helpdesk_email": os.environ.get(
#         "IT_HELPDESK_EMAIL", "it-security-desk@company.com"
#     ),
# }
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v

# --- 4. DYNAMIC ROLE-BASED MENU OPTIONS ---
menu_options = [
    "🚨 Reconciliation Workspace",
    "📜 Historical Audit Runs",
    "⚖️ Governance & Audit Trail",
]
if user_perms["can_manage_users"]:
    menu_options.append("👥 Users & Permissions")
if user_perms["can_configure_ai"]:
    menu_options.append("⚙️ AI Engine Settings")

if (
    "nav_page" not in st.session_state
    or st.session_state["nav_page"] not in menu_options
):
    st.session_state["nav_page"] = menu_options[0]

# --- 5. LEFT SAAS NAVIGATION RAIL (Top Menu + Bottom-Pinned User Card) ---
initials = "".join([part[0].upper() for part in user_name.split()[:2]]) or "U"

with st.sidebar:
    # Top Container: Brand + Navigation Buttons
    with st.container():
        st.markdown(
            """
        <div style="padding: 4px 4px 10px 4px;">
            <div style="font-size: 1.18rem; font-weight: 700; color: #FFFFFF; letter-spacing: -0.01em;">🛡️ Leakage Sentinel</div>
            <div style="font-size: 0.74rem; color: #94A3B8; margin-top: 3px; line-height: 1.35;">
                AI-Automated Contract-to-Roster-to-Invoice Reconciliation
            </div>
        </div>
        """,
            unsafe_allow_html=True,
        )
        st.markdown(
            "<hr style='border-color: #1E293B; margin: 6px 0 14px 0;'>",
            unsafe_allow_html=True,
        )
        st.markdown(
            "<div style='font-size:0.7rem; font-weight:600; color:#64748B; text-transform:uppercase; letter-spacing:0.06em; margin: 0 0 8px 6px;'>Platform Menu</div>",
            unsafe_allow_html=True,
        )

        for idx, page_label in enumerate(menu_options):
            is_active = st.session_state["nav_page"] == page_label
            if st.button(
                page_label,
                key=f"nav_btn_{idx}",
                type="primary" if is_active else "secondary",
                use_container_width=True,
            ):
                st.session_state["nav_page"] = page_label
                st.rerun()

    # Bottom Container: Pinned User Profile Card + Sign Out Button
    with st.container():
        st.markdown(
            "<hr style='border-color: #1E293B; margin: 12px 0;'>",
            unsafe_allow_html=True,
        )
        st.markdown(
            f"""
        <div class="user-profile-card">
            <div class="user-avatar">{initials}</div>
            <div class="user-info">
                <div class="user-name" title="{user_email}">{user_name}</div>
                <div class="user-role-pill">{current_role}</div>
            </div>
        </div>
        """,
            unsafe_allow_html=True,
        )

        if st.button("🚪 Sign Out", key="sidebar_signout", use_container_width=True):
            active_sessions.pop(user_email, None)
            st.logout()

        st.markdown(
            "<div style='font-size: 0.7rem; color: #64748B; margin-top: 10px; line-height: 1.4;'>🔒 Transient RAM processing • Zero PII retained on disk.</div>",
            unsafe_allow_html=True,
        )

# --- 6. TOP SAAS NAVBAR ---
active_page = st.session_state["nav_page"]
project_badge = (
    f"{st.session_state['extracted_rules'].client_name} • {st.session_state['extracted_rules'].project_name}"
    if st.session_state["extracted_rules"]
    else "No Active Engagement Selected"
)
st.markdown(
    f"<div class='saas-topbar'><div><span class='saas-title'>{active_page}</span><span class='saas-breadcrumb'>{project_badge}</span></div><span class='saas-status-pill'>● {st.session_state['selected_provider']} Engine Active</span></div>",
    unsafe_allow_html=True,
)

# --- 7. ROUTE TO SELECTED PAGE ---
if active_page == "🚨 Reconciliation Workspace":
    render_workspace_page(user_perms)
elif active_page == "📜 Historical Audit Runs":
    render_history_page()
elif active_page == "⚖️ Governance & Audit Trail":
    render_governance_page()
elif active_page == "👥 Users & Permissions":
    render_users_page(user_perms)
elif active_page == "⚙️ AI Engine Settings":
    render_settings_page(user_perms)
