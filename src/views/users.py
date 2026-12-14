import pandas as pd
import streamlit as st
from src.engine.db import fetch_all_users, upsert_user, delete_user, ROLE_PRESETS

def render_users_page(user_perms: dict):
    st.markdown("##### Role-Based Access Control (RBAC) Directory")
    st.caption("Permissions are loaded dynamically from the database upon Google OIDC SSO sign-in.")

    rows = fetch_all_users()
    df_users = pd.DataFrame(
        rows,
        columns=["Email", "Role", "Approve Disputes", "Waive Exceptions", "Trigger IT Webhooks", "Override Policy", "Manage Users", "Configure AI"]
    )
    for col in ["Approve Disputes", "Waive Exceptions", "Trigger IT Webhooks", "Override Policy", "Manage Users", "Configure AI"]:
        df_users[col] = df_users[col].apply(lambda x: "✅" if x else "—")

    st.dataframe(df_users, use_container_width=True, hide_index=True)

    if not user_perms["can_manage_users"]:
        st.info("User and role provisioning is restricted to **Admin** accounts only.")
        return

    col_add, col_del = st.columns(2)

    with col_add:
        with st.container(border=True):
            st.markdown("###### Add or Update User Role")
            new_email = st.text_input("Google Workspace / Gmail Address", placeholder="colleague@company.com")
            new_role = st.selectbox("Assign Role", list(ROLE_PRESETS.keys()))
            if st.button("Save User & Permissions", type="primary", use_container_width=True):
                if new_email.strip():
                    upsert_user(new_email, new_role)
                    st.success(f"Saved **{new_email.strip().lower()}** as **{new_role}**.")
                    st.rerun()
                else:
                    st.error("Please enter a valid email address.")

    with col_del:
        with st.container(border=True):
            st.markdown("###### Revoke Workspace Access")
            removable_emails = [r[0] for r in rows if r[0] != user_perms["email"]]
            if not removable_emails:
                st.caption("No other users available to remove.")
            else:
                target_email = st.selectbox("Select User to Revoke", removable_emails)
                if st.button("Revoke Access", type="secondary", use_container_width=True):
                    delete_user(target_email)
                    st.warning(f"Revoked access for **{target_email}**.")
                    st.rerun()
