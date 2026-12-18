# import os
# import sys
# import time
# import uuid

# sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# from dotenv import load_dotenv
# from src.engine.db import get_user_permissions, get_setting
# from src.views.governance import render_governance_page
# from src.views.history import render_history_page
# from src.views.login import render_access_denied_screen, render_login_screen
# from src.views.settings import render_settings_page
# from src.views.users import render_users_page
# from src.views.workspace import render_workspace_page
# from src.views.database import render_database_page
# import streamlit as st
# import streamlit.components.v1 as components

# load_dotenv()

# st.set_page_config(
#     page_title="Leakage Sentinel",
#     page_icon="🛡️",
#     layout="wide",
#     initial_sidebar_state="expanded",
# )

# if os.path.exists(".streamlit/custom.css"):
#     with open(".streamlit/custom.css") as f:
#         st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)


# @st.cache_resource
# def get_active_sessions() -> dict:
#     """Server-side registry of active user sessions (wipes automatically on server restart)."""
#     return {}


# IDLE_TIMEOUT_SECONDS = 15 * 60  # 15 minutes of inactivity
# active_sessions = get_active_sessions()

# # --- 1. GOOGLE OIDC SSO GATE ---
# if not st.user.is_logged_in:
#     render_login_screen()
#     st.stop()

# user_email_check = (
#     getattr(st.user, "email", None)
#     or getattr(st.user, "preferred_username", None)
#     or ""
# ).strip().lower()
# token_exp = st.user.get("exp", 0)
# now = time.time()

# # --- 2. SERVER-RESTART & IDLE SESSION SECURITY GUARD ---
# # A) Force logout if ?force_logout=1 was triggered by the 15-min inactivity timer
# if st.query_params.get("force_logout") == "1":
#     active_sessions.pop(user_email_check, None)
#     st.query_params.clear()
#     st.session_state.clear()
#     st.logout()
#     st.stop()

# # B) Distinguish a fresh Google login from a stale pre-restart OIDC cookie
# session_record = active_sessions.get(user_email_check)

# if session_record is None:
#     # Google OIDC tokens are issued for 1 hour (iat = exp - 3600).
#     # If issued within the last 60 seconds, this is a brand-new login -> allow & register!
#     token_issued_at = token_exp - 3600 if token_exp else now
#     if (now - token_issued_at) <= 60:
#         active_sessions[user_email_check] = {"last_active": now, "token_exp": token_exp}
#     else:
#         # Stale OIDC cookie from before server restart -> force fresh sign-in
#         st.session_state.clear()
#         st.logout()
#         st.stop()
# else:
#     # C) Enforce 15-minute inactivity timeout across all tabs
#     if (now - session_record["last_active"]) > IDLE_TIMEOUT_SECONDS:
#         active_sessions.pop(user_email_check, None)
#         st.session_state.clear()
#         st.logout()
#         st.stop()
#     session_record["last_active"] = now

# # D) Client-side 15-minute inactivity auto-logout watcher
# components.html(
#     f"""
#     <script>
#     (function() {{
#         const TIMEOUT_MS = {IDLE_TIMEOUT_SECONDS * 1000};
#         let timer;
#         function triggerLogout() {{
#             try {{
#                 const url = new URL(window.top.location.href);
#                 url.searchParams.set("force_logout", "1");
#                 window.top.location.href = url.toString();
#             }} catch (e) {{
#                 window.top.location.search = "?force_logout=1";
#             }}
#         }}
#         function resetTimer() {{
#             clearTimeout(timer);
#             timer = setTimeout(triggerLogout, TIMEOUT_MS);
#         }}
#         try {{
#             ['mousemove', 'mousedown', 'keypress', 'scroll', 'touchstart'].forEach(evt => {{
#                 window.top.document.addEventListener(evt, resetTimer, true);
#             }});
#         }} catch (e) {{}}
#         resetTimer();
#     }})();
#     </script>
#     """,
#     height=0,
#     width=0,
# )

# # --- 3. FETCH USER ROLES & PERMISSIONS FROM DATABASE ---
# user_email = (
#     getattr(st.user, "email", None)
#     or getattr(st.user, "preferred_username", None)
#     or getattr(st.user, "upn", None)
#     or ""
# ).strip().lower()
# user_name = st.user.get("name", user_email)
# user_perms = get_user_permissions(user_email)

# if user_perms is None:
#     render_access_denied_screen(user_email)
#     st.stop()

# current_role = user_perms["role_name"]

# active_provider = get_setting("default_provider", "AWS Bedrock (Open AI)")
# if active_provider == "Gemini":
#     active_api_key = os.environ.get("GEMINI_API_KEY", "")
# else:
#     active_api_key = (
#         os.environ.get("AWS_BEARER_TOKEN_BEDROCK", "")
#         or os.environ.get("AWS_ACCESS_KEY_ID", "")
#     )

# st.session_state["selected_provider"] = active_provider
# st.session_state["custom_api_key"] = active_api_key
# st.session_state["it_helpdesk_email"] = get_setting(
#     "it_helpdesk_email", os.environ.get("IT_HELPDESK_EMAIL", "it-security-desk@company.com")
# )

# defaults = {
#     "audit_results": None,
#     "extracted_rules": None,
#     "contract_text": None,
#     "df_roster": None,
#     "df_invoice": None,
#     "exception_states": {},
# }

# for k, v in defaults.items():
#     if k not in st.session_state:
#         st.session_state[k] = v

# # --- LUCIDE OUTLINE SVG ICONS ---
# LUCIDE_SHIELD = '<svg xmlns="http://w3.org" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#477DC4" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/></svg>'
# LUCIDE_LOCK = '<svg xmlns="http://w3.org" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#76A779" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>'
# LUCIDE_CPU = '<svg xmlns="http://w3.org" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#477DC4" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="16" height="16" x="4" y="4" rx="2"/><rect width="6" height="6" x="9" y="9" rx="1"/><path d="M15 2v2"/><path d="M15 20v2"/><path d="M2 15h2"/><path d="M2 9h2"/><path d="M20 15h2"/><path d="M20 9h2"/><path d="M9 2v2"/><path d="M9 20v2"/></svg>'

# # --- 4. DYNAMIC ROLE-BASED MENU OPTIONS (Clean, No Emojis) ---
# menu_options = [
#     "Reconciliation Workspace",
#     "Historical Audit Runs",
#     "Governance & Audit Trail",
# ]
# if user_perms["can_manage_users"]:
#     menu_options.append("Users & Permissions")
# if user_perms["can_configure_ai"]:
#     menu_options.append("AI Engine Settings")
#     menu_options.append("Database Explorer")

# # Map legacy emoji session keys safely if active
# clean_nav_map = {
#     "🚨 Reconciliation Workspace": "Reconciliation Workspace",
#     "📜 Historical Audit Runs": "Historical Audit Runs",
#     "⚖️ Governance & Audit Trail": "Governance & Audit Trail",
#     "👥 Users & Permissions": "Users & Permissions",
#     "⚙️ AI Engine Settings": "AI Engine Settings",
#     "🗄️ Database Explorer": "Database Explorer",
# }
# if st.session_state.get("nav_page") in clean_nav_map:
#     st.session_state["nav_page"] = clean_nav_map[st.session_state["nav_page"]]

# if "nav_page" not in st.session_state or st.session_state["nav_page"] not in menu_options:
#     st.session_state["nav_page"] = menu_options[0]

# # --- 5. VERTICAL SIDEBAR NAVIGATION ---
# initials = "".join([part[0].upper() for part in user_name.split()[:2]]) or "U"

# with st.sidebar:
#     st.markdown(
#         f"""
#         <div style="display: flex; align-items: center; gap: 10px; padding: 4px 4px 12px 4px;">
#             <div style="width: 40px; height: 40px; border-radius: 10px; background: rgba(71, 125, 196, 0.12); font-size: 1.12rem; display: flex; align-items: center; justify-content: center; flex-shrink: 0;">
#                 🛡️
#             </div>
#             <div class="brand-text">
#                 <div style="font-size: 1.02rem; font-weight: 700; color: #FFFFFF; letter-spacing: -0.01em;">Leakage Sentinel</div>
#                 <div style="font-size: 0.72rem; color: #6B7280;">Contract-Roster-Invoice Reconciliation Agent</div>
#             </div>
#         </div>
#         <hr style="border: none; border-top: 1px solid #E5E7EB; margin: 4px 0 14px 0;">
#         <div class="nav-section-label" style="font-size: 0.68rem; font-weight: 600; color: #9CA3AF; text-transform: uppercase; letter-spacing: 0.06em; margin: 0 0 8px 8px;">
#             Navigation Menu
#         </div>
#         """,
#         unsafe_allow_html=True,
#     )

#     nav_icons = {
#         "Reconciliation Workspace": ":material/fact_check:",
#         "Historical Audit Runs": ":material/history:",
#         "Governance & Audit Trail": ":material/gavel:",
#         "Users & Permissions": ":material/group:",
#         "AI Engine Settings": ":material/tune:",
#         "Database Explorer": ":material/database:",
#     }

#     for idx, page_label in enumerate(menu_options):
#         is_active = st.session_state["nav_page"] == page_label
#         if st.button(
#             page_label,
#             key=f"nav_btn_{idx}",
#             icon=nav_icons.get(page_label),
#             type="primary" if is_active else "secondary",
#             use_container_width=True,
#         ):
#             st.session_state["nav_page"] = page_label
#             st.rerun()

#     st.markdown("<hr class='sidebar-footer-divider' style='border: none; border-top: 1px solid #E5E7EB; margin: 18px 0 14px 0;'>", unsafe_allow_html=True)

#     # Unified User Card with Inline Sign-Out Icon Button
#     u_info_col, u_out_col = st.columns([3.4, 1.0])
#     with u_info_col:
#         st.markdown(
#             f"""
#             <div class="user-inline-card" style="display: flex; align-items: center; gap: 10px;">
#                 <div class="user-avatar">{initials}</div>
#                 <div class="user-info">
#                     <div class="user-name" title="{user_email}">{user_name}</div>
#                     <div class="user-role-pill">{current_role}</div>
#                 </div>
#             </div>
#             """,
#             unsafe_allow_html=True,
#         )
#     with u_out_col:
#         if st.button("", icon=":material/logout:", key="sidebar_signout", help="Sign Out", use_container_width=True):
#             active_sessions.pop(user_email, None)
#             st.logout()

#     st.markdown(
#         f"""
#         <div style="display: flex; align-items: center; gap: 6px; font-size: 0.70rem; color: #6B7280; margin-top: 4px; padding: 0 4px;">
#             <span style="flex-shrink: 0;">{LUCIDE_LOCK}</span>
#             <span class="privacy-note-text">Transient RAM processing | Zero PII Leakage</span>
#         </div>
#         """,
#         unsafe_allow_html=True,
#     )

# # --- 6. COMPACT HORIZONTAL HEADER ---
# active_page = st.session_state["nav_page"]
# project_badge = (
#     f"{st.session_state['extracted_rules'].client_name}  •  {st.session_state['extracted_rules'].project_name}"
#     if st.session_state["extracted_rules"]
#     else "No Active Engagement Selected"
# )

# st.markdown(
#     f"""
#     <div style="
#         display: flex;
#         justify-content: space-between;
#         align-items: center;
#         background: #FFFFFF;
#         border: 1px solid #E5E7EB;
#         border-radius: 16px;
#         padding: 14px 22px;
#         margin-bottom: 22px;
#         box-shadow: 0 2px 10px rgba(17, 24, 39, 0.04);
#     ">
#         <div style="display: flex; align-items: center; gap: 14px;">
#             <div style="font-size: 1.05rem; font-weight: 700; color: #111827; letter-spacing: -0.01em;">{active_page}</div>
#             <span style="color: #D1D5DB;">|</span>
#             <div style="font-size: 0.82rem; color: #4B5563;">{project_badge}</div>
#         </div>
#     </div>
#     """,
#     unsafe_allow_html=True,
# )

# # --- 7. ROUTE TO ACTIVE VIEW ---
# if active_page == "Reconciliation Workspace":
#     render_workspace_page(user_email, user_perms)
# elif active_page == "Historical Audit Runs":
#     render_history_page()
# elif active_page == "Governance & Audit Trail":
#     render_governance_page()
# elif active_page == "Users & Permissions":
#     render_users_page(user_perms)
# elif active_page == "AI Engine Settings":
#     render_settings_page(user_perms)
# elif active_page == "Database Explorer":
#     render_database_page(user_perms)

import os
import sys
import time

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from dotenv import load_dotenv
from src.engine.db import get_user_permissions, get_setting
from src.views.dashboard import render_dashboard_page
from src.views.governance import render_governance_page
from src.views.history import render_history_page
from src.views.login import render_access_denied_screen, render_login_screen
from src.views.settings import render_settings_page
from src.views.users import render_users_page
from src.views.workspace import render_workspace_page
from src.views.database import render_database_page
import streamlit as st
import streamlit.components.v1 as components

load_dotenv()

st.set_page_config(
    page_title="Leakage Sentinel",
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

# --- 1. OIDC SSO GATE (GOOGLE & MICROSOFT ENTRA ID) ---
if not st.user.is_logged_in:
    render_login_screen()
    st.stop()

user_email_check = (
    getattr(st.user, "email", None)
    or getattr(st.user, "preferred_username", None)
    or getattr(st.user, "upn", None)
    or ""
).strip().lower()
token_exp = st.user.get("exp", 0)
now = time.time()

# --- 2. SERVER-RESTART & IDLE SESSION SECURITY GUARD ---
if st.query_params.get("force_logout") == "1":
    active_sessions.pop(user_email_check, None)
    st.query_params.clear()
    st.session_state.clear()
    st.logout()
    st.stop()

session_record = active_sessions.get(user_email_check)

if session_record is None:
    token_issued_at = token_exp - 3600 if token_exp else now
    if (now - token_issued_at) <= 60:
        active_sessions[user_email_check] = {"last_active": now, "token_exp": token_exp}
    else:
        st.session_state.clear()
        st.logout()
        st.stop()
else:
    if (now - session_record["last_active"]) > IDLE_TIMEOUT_SECONDS:
        active_sessions.pop(user_email_check, None)
        st.session_state.clear()
        st.logout()
        st.stop()
    session_record["last_active"] = now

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
user_email = user_email_check
user_name = st.user.get("name", user_email)
user_perms = get_user_permissions(user_email)

if user_perms is None:
    render_access_denied_screen(user_email)
    st.stop()

current_role = user_perms["role_name"]

active_provider = get_setting("default_provider", "AWS Bedrock (Open AI)")
if active_provider == "Gemini":
    active_api_key = os.environ.get("GEMINI_API_KEY", "")
else:
    active_api_key = (
        os.environ.get("AWS_BEARER_TOKEN_BEDROCK", "")
        or os.environ.get("AWS_ACCESS_KEY_ID", "")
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
    "exception_states": {},
}

for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v

LUCIDE_LOCK = '<svg xmlns="http://w3.org" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#76A779" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>'
# --- 4. DYNAMIC ROLE-BASED MENU OPTIONS ---
menu_options = [
    "Portfolio Overview",
    "Reconciliation Workspace",
    "Historical Audit Runs",
    "Governance & Audit Trail",
]
if user_perms["can_manage_users"]:
    menu_options.append("Users & Permissions")
if user_perms["can_configure_ai"]:
    menu_options.append("AI Engine Settings")
    menu_options.append("Database Explorer")

clean_nav_map = {
    "🚨 Reconciliation Workspace": "Reconciliation Workspace",
    "📜 Historical Audit Runs": "Historical Audit Runs",
    "⚖️ Governance & Audit Trail": "Governance & Audit Trail",
    "👥 Users & Permissions": "Users & Permissions",
    "⚙️ AI Engine Settings": "AI Engine Settings",
    "🗄️ Database Explorer": "Database Explorer",
}
if st.session_state.get("nav_page") in clean_nav_map:
    st.session_state["nav_page"] = clean_nav_map[st.session_state["nav_page"]]

if "nav_page" not in st.session_state or st.session_state["nav_page"] not in menu_options:
    st.session_state["nav_page"] = menu_options[0]

# --- 5. VERTICAL SIDEBAR NAVIGATION ---
initials = "".join([part[0].upper() for part in user_name.split()[:2]]) or "U"

with st.sidebar:
    st.markdown(
        """
        <div style="display: flex; align-items: center; gap: 10px; padding: 4px 4px 12px 4px;">
            <div style="width: 40px; height: 40px; border-radius: 10px; background: rgba(71, 125, 196, 0.12); font-size: 1.12rem; display: flex; align-items: center; justify-content: center; flex-shrink: 0;">
                🛡️
            </div>
            <div class="brand-text">
                <div style="font-size: 1.02rem; font-weight: 700; color: #FFFFFF; letter-spacing: -0.01em;">Leakage Sentinel</div>
                <div style="font-size: 0.72rem; color: #6B7280;">Contract-Roster-Invoice Reconciliation Agent</div>
            </div>
        </div>
        <hr style="border: none; border-top: 1px solid #E5E7EB; margin: 4px 0 14px 0;">
        <div class="nav-section-label" style="font-size: 0.68rem; font-weight: 600; color: #9CA3AF; text-transform: uppercase; letter-spacing: 0.06em; margin: 0 0 8px 8px;">
            Navigation Menu
        </div>
        """,
        unsafe_allow_html=True,
    )

    nav_icons = {
        "Portfolio Overview": ":material/dashboard:",
        "Reconciliation Workspace": ":material/fact_check:",
        "Historical Audit Runs": ":material/history:",
        "Governance & Audit Trail": ":material/gavel:",
        "Users & Permissions": ":material/group:",
        "AI Engine Settings": ":material/tune:",
        "Database Explorer": ":material/database:",
    }

    for idx, page_label in enumerate(menu_options):
        is_active = st.session_state["nav_page"] == page_label
        if st.button(
            page_label,
            key=f"nav_btn_{idx}",
            icon=nav_icons.get(page_label),
            type="primary" if is_active else "secondary",
            use_container_width=True,
        ):
            st.session_state["nav_page"] = page_label
            st.rerun()

    st.markdown("<hr class='sidebar-footer-divider' style='border: none; border-top: 1px solid #E5E7EB; margin: 18px 0 14px 0;'>", unsafe_allow_html=True)

    u_info_col, u_out_col = st.columns([3.4, 1.0])
    with u_info_col:
        st.markdown(
            f"""
            <div class="user-inline-card" style="display: flex; align-items: center; gap: 10px;">
                <div class="user-avatar">{initials}</div>
                <div class="user-info">
                    <div class="user-name" title="{user_email}">{user_name}</div>
                    <div class="user-role-pill">{current_role}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with u_out_col:
        if st.button("", icon=":material/logout:", key="sidebar_signout", help="Sign Out", use_container_width=True):
            active_sessions.pop(user_email, None)
            st.logout()

    st.markdown(
        f"""
        <div style="display: flex; align-items: center; gap: 6px; font-size: 0.70rem; color: #6B7280; margin-top: 4px; padding: 0 4px;">
            <span style="flex-shrink: 0;">{LUCIDE_LOCK}</span>
            <span class="privacy-note-text">Transient RAM processing | Zero PII Leakage</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

# --- 6. COMPACT HORIZONTAL HEADER ---
active_page = st.session_state["nav_page"]
if active_page == "Portfolio Overview":
    context_badge = "Enterprise-Wide Control Tower"
elif st.session_state["extracted_rules"]:
    cycle_str = st.session_state.get("billing_period", "Current Cycle")
    context_badge = f"{st.session_state['extracted_rules'].client_name}  •  {cycle_str}"
else:
    context_badge = "No Active Engagement Selected"

st.markdown(
    f"""
    <div style="
        display: flex;
        justify-content: space-between;
        align-items: center;
        background: #FFFFFF;
        border: 1px solid #E5E7EB;
        border-radius: 16px;
        padding: 14px 22px;
        margin-bottom: 22px;
        box-shadow: 0 2px 10px rgba(17, 24, 39, 0.04);
    ">
        <div style="display: flex; align-items: center; gap: 14px;">
            <div style="font-size: 1.05rem; font-weight: 700; color: #111827; letter-spacing: -0.01em;">{active_page}</div>
            <span style="color: #D1D5DB;">|</span>
            <div style="font-size: 0.82rem; color: #4B5563;">{context_badge}</div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# --- 7. ROUTE TO ACTIVE VIEW ---
if active_page == "Portfolio Overview":
    render_dashboard_page(user_email, user_perms)
elif active_page == "Reconciliation Workspace":
    render_workspace_page(user_email, user_perms)
elif active_page == "Historical Audit Runs":
    render_history_page()
elif active_page == "Governance & Audit Trail":
    render_governance_page()
elif active_page == "Users & Permissions":
    render_users_page(user_perms)
elif active_page == "AI Engine Settings":
    render_settings_page(user_perms)
elif active_page == "Database Explorer":
    render_database_page(user_perms)
