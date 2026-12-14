import streamlit as st
from src.engine.db import get_setting

def render_login_screen():
    sso_mode = get_setting("sso_provider_mode", "All")

    st.markdown("<div style='height: 36px;'></div>", unsafe_allow_html=True)
    _, shell_col, _ = st.columns([0.15, 3.7, 0.15])

    with shell_col:
        left_col, right_col = st.columns([1.0, 1.1], gap="large")

        # --- LEFT PANE: BRAND & SSO SIGN-IN ---
        with left_col:
            st.markdown(
                """
                <div class="auth-unified-anchor auth-left-pane">
                    <div class="auth-brand-row">
                        <span style="font-size: 2rem; font-weight: 700;">🛡️</span> <span style="font-size: 2rem; font-weight: 700; color: #F8FAFC;">Leakage Sentinel</span>
                    </div>
                    <div class="auth-title">Welcome!</div>
                    <div class="auth-sub">
                        Sign in with your corporate identity provider to access the contract to roster to invoice reconciliation agent.
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            _, btn_area, _ = st.columns([0.07, 0.85, 0.08])
            with btn_area:
                if sso_mode == "Microsoft":
                    if st.button("Continue with Microsoft", icon=":material/login:", type="primary", use_container_width=True):
                        st.login("microsoft")
                elif sso_mode == "Google":
                    if st.button("Continue with Google", icon=":material/login:", type="secondary", use_container_width=True):
                        st.login("google")
                else:
                    if st.button("Continue with Microsoft", icon=":material/login:", type="primary", use_container_width=True):
                        st.login("microsoft")
                    st.markdown("<div style='height: 8px;'></div>", unsafe_allow_html=True)
                    if st.button("Continue with Google", icon=":material/login:", type="secondary", use_container_width=True):
                        st.login("google")

        # --- RIGHT PANE: INTEGRATED ORBIT SHOWCASE ---
        with right_col:
            st.markdown(
                """
                <div class="auth-right-stage">
                    <div class="phero-orb" aria-hidden="true">
                        <span class="orb-ring orb-r1"><i></i></span>
                        <span class="orb-ring orb-r2"><i></i></span>
                        <span class="orb-ring orb-r3"><i></i></span>
                        <span class="orb-core">
                            <svg class="ico orb-i" viewBox="0 0 24 24" width="40" height="40" stroke-width="0.85" stroke-linecap="round" stroke-linejoin="round">
                                <path class="shield" d="M12 2.5 L20 5.5 V11.5 C20 16.5 16.5 20 12 22 C7.5 20 4 16.5 4 11.5 V5.5 Z"/>
                                <path class="dollar" d="M15 9.5 C14.3 8.5 13.2 8 12 8 C10.5 8 9.5 8.9 9.5 10 C9.5 12.5 14.5 11.5 14.5 14 C14.5 15.3 13.4 16.2 12 16.2 C10.8 16.2 9.7 15.7 9 14.7 M12 6.5 V18"/>
                            </svg>
                        </span>
                    </div>
                    <div class="stage-caption">
                        <div class="stage-caption-title">AI Powered Contract-Roster-Invoice Reconciliation Agent</div>
                        <div class="stage-caption-sub">
                            Detect rate variances, identify shadow resource billing, and prevent access revocation SLA penalties.
                        </div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

def render_access_denied_screen(user_email: str):
    st.markdown("<div style='height: 48px;'></div>", unsafe_allow_html=True)
    _, col_center, _ = st.columns([1.15, 1.7, 1.15])

    with col_center:
        st.markdown(
            f"""
            <div class="auth-unified-anchor" style="
                background: rgba(15, 23, 42, 0.85);
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-top: 3px solid #EF4444;
                border-radius: 18px;
                padding: 32px 34px 24px 34px;
                box-shadow: 0 24px 60px rgba(0, 0, 0, 0.40);
                text-align: center;
            ">
                <div style="font-size: 1.55rem; font-weight: 700; color: #F8FAFC; letter-spacing: -0.02em; margin-bottom: 10px;">
                    Access Restricted
                </div>
                <p style="font-size: 0.90rem; color: #94A3B8; line-height: 1.6; margin-bottom: 18px;">
                    The account <strong style="color: #F1F5F9;">{user_email}</strong> is not currently provisioned in the Leakage Sentinel role directory.
                </p>
                <div style="
                    background: rgba(255, 255, 255, 0.04);
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-radius: 10px;
                    padding: 12px 16px;
                    font-size: 0.80rem;
                    color: #CBD5E1;
                    line-height: 1.55;
                    margin-bottom: 8px;
                ">
                    Contact your System Administrator to assign an active role (<strong style="color: #93C5FD;">Finance-Analyst</strong>, <strong style="color: #93C5FD;">Finance-Admin</strong>, or <strong style="color: #93C5FD;">Admin</strong>).
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)
        _, btn_col, _ = st.columns([0.15, 0.70, 0.15])
        with btn_col:
            if st.button("Sign Out & Switch Account", icon=":material/logout:", type="primary", use_container_width=True):
                st.logout()
