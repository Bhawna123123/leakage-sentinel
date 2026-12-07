import streamlit as st

def render_login_screen():
    """Renders a unified, balanced enterprise SSO login card."""
    st.markdown("<br><br>", unsafe_allow_html=True)
    _, col_center, _ = st.columns([0.5, 2.4, 0.5])

    with col_center:
        with st.container(border=True):
            left_pane, right_pane = st.columns([1.25, 1], gap="large")

            # Left Half: Brand & Core Capabilities
            with left_pane:
                st.markdown("""
                <div style="padding: 20px 12px 20px 16px; border-right: 1px solid #E2E8F0; height: 100%;">
                    <h2 style="font-size: 1.75rem; font-weight: 800; color: #0F172A; line-height: 1.22; margin: 0 0 12px 0; letter-spacing: -0.02em;">
                        Stop Revenue Leakage Before Invoices Go Out.
                    </h2>
                    <p style="font-size: 0.9rem; color: #475569; line-height: 1.55; margin-bottom: 20px;">
                        Automated Contract-to-Roster-to-Invoice reconciliation powered by schema-enforced AI and deterministic financial controls.
                    </p>
                    <div style="display: flex; flex-direction: column; gap: 11px;">
                        <div style="display: flex; align-items: flex-start; gap: 10px;">
                            <span style="color: #059669; font-weight: 700; font-size: 0.95rem;">✓</span>
                            <div style="font-size: 0.84rem; color: #334155;"><b>Multi-Role Rate & Roster Auditing</b> : Flags unapproved billing and rate-card overcharges automatically.</div>
                        </div>
                        <div style="display: flex; align-items: flex-start; gap: 10px;">
                            <span style="color: #059669; font-weight: 700; font-size: 0.95rem;">✓</span>
                            <div style="font-size: 0.84rem; color: #334155;"><b>Exception Remidiation Governance</b> : Role-enforced sign-off with full audit trail.</div>
                        </div>
                        <div style="display: flex; align-items: flex-start; gap: 10px;">
                            <span style="color: #059669; font-weight: 700; font-size: 0.95rem;">✓</span>
                            <div style="font-size: 0.84rem; color: #334155;"><b>Zero-PII Transient Processing</b> : Raw contracts & HR CSVs are processed in RAM and never saved to disk.</div>
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)

            # Right Half: Clean Sign-In Action
            with right_pane:
                st.markdown("""
                <div style="text-align: center; padding: 28px 14px 12px 6px;">
                    <div style="width: 48px; height: 48px; margin: 0 auto 12px auto; background: #0F172A; border-radius: 12px; display: flex; align-items: center; justify-content: center; font-size: 1.45rem;">
                        🛡️
                    </div>
                    <h3 style="margin: 0; font-weight: 700; color: #0F172A; font-size: 1.3rem;">Leakage Sentinel</h3>
                    <p style="color: #64748B; font-size: 0.84rem; margin: 6px 0 20px 0; line-height: 1.45;">
                        Sign in with your authorized Google Workspace account to continue.
                    </p>
                </div>
                """, unsafe_allow_html=True)

                if st.button("🔐 Continue with Google SSO", type="primary", use_container_width=True):
                    st.login()

                st.markdown("""
                <div style="text-align: center; padding-top: 16px; border-top: 1px solid #F1F5F9; margin-top: 18px;">
                    <div style="font-size: 0.73rem; color: #94A3B8; line-height: 1.5;">
                        OIDC Single Sign-On • Database RBAC<br>
                        15-minute idle session timeout enforced
                    </div>
                </div>
                """, unsafe_allow_html=True)


def render_access_denied_screen(user_email: str):
    """Renders a clean enterprise access-denied card for unapproved accounts."""
    st.markdown("<br><br><br>", unsafe_allow_html=True)
    _, col_denied, _ = st.columns([1.1, 1.2, 1.1])
    with col_denied:
        with st.container(border=True):
            st.markdown(f"""
            <div style="text-align: center; padding: 18px 12px;">
                <div style="width: 48px; height: 48px; margin: 0 auto 12px auto; background: #FEF2F2; border: 1px solid #FECACA; border-radius: 12px; display: flex; align-items: center; justify-content: center; font-size: 1.45rem;">
                    🚫
                </div>
                <h3 style="color: #DC2626; margin: 0 0 8px 0; font-weight: 700;">Workspace Access Restricted</h3>
                <p style="color: #1E293B; font-size: 0.92rem; margin-bottom: 8px;">
                    The account <b>{user_email or 'Unknown Account'}</b> is not registered in the Leakage Sentinel RBAC directory.
                </p>
                <p style="color: #64748B; font-size: 0.82rem; margin-bottom: 18px; line-height: 1.5;">
                    Please ask your <b>System Admin</b> to provision your email under <i>Users &amp; Permissions</i>, or sign in with an authorized account.
                </p>
            </div>
            """, unsafe_allow_html=True)
            if st.button("Switch Account", type="primary", use_container_width=True):
                st.logout()
