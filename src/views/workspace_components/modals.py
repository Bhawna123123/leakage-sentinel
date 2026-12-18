import re
import pandas as pd
import streamlit as st
from src.agents.extractor import draft_remediation_notice
from src.engine.db import update_audit_run_states, log_exception_decision
from src.engine.notifier import send_it_ticket_email


def attach_evidence_to_exceptions(audit_results: dict, contract_text: str, df_roster: pd.DataFrame, df_invoice: pd.DataFrame):
    """Attaches exact HR Roster and Invoice rows (matched by Employee_ID and Source_Invoice)."""
    df_r = df_roster.copy()
    df_r.columns = df_r.columns.str.strip()
    df_i = df_invoice.copy()
    df_i.columns = df_i.columns.str.strip()

    for exc in audit_results.get("exceptions", []):
        id_match = re.search(r"\(([^)]+)\)", exc["resource"])
        emp_id = id_match.group(1).strip() if id_match else ""

        r_match = df_r[df_r["Employee_ID"].astype(str).str.strip() == emp_id] if emp_id and "Employee_ID" in df_r.columns else pd.DataFrame()
        exc["roster_row"] = r_match.to_dict(orient="records")[0] if not r_match.empty else {"Status": "Not found in HR Roster (Unapproved Resource)"}

        inv_file_match = re.search(r"\[([^\]]+\.csv)\]", exc.get("details", ""))
        inv_filename = inv_file_match.group(1).strip() if inv_file_match else ""

        if emp_id and "Employee_ID" in df_i.columns:
            i_match = df_i[df_i["Employee_ID"].astype(str).str.strip() == emp_id]
            if inv_filename and "Source_Invoice" in i_match.columns:
                i_match = i_match[i_match["Source_Invoice"].astype(str).str.strip() == inv_filename]
        else:
            i_match = pd.DataFrame()

        exc["invoice_row"] = i_match.to_dict(orient="records")[0] if not i_match.empty else {"Status": "No direct billing line item on invoice"}

@st.dialog("Reconciliation Exception Evidence", width="large")
def show_evidence_modal(exc: dict):
    exc_type = exc.get("type", "Audit Exception")
    resource_str = str(exc.get("resource", "Unknown"))
    impact = float(exc.get("impact", 0.0))
    is_sla = "SLA" in exc_type

    emp_id = resource_str.split("(")[-1].rstrip(")").strip() if "(" in resource_str else resource_str.strip()

    # Header Summary Banner
    badge_bg = "#FFFBEB" if is_sla else "#FEF2F2"
    badge_fg = "#B45309" if is_sla else "#B91C1C"
    badge_bd = "#FDE68A" if is_sla else "#FECACA"

    st.markdown(
        f"""
        <div style="background: {badge_bg}; border: 1px solid {badge_bd}; border-radius: 10px; padding: 12px 16px; margin-bottom: 14px; display: flex; justify-content: space-between; align-items: center;">
            <div>
                <div style="font-size: 0.75rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; color: {badge_fg};">{exc_type}</div>
                <div style="font-size: 1.05rem; font-weight: 700; color: #111827; margin-top: 2px;">{resource_str}</div>
            </div>
            <div style="text-align: right;">
                <div style="font-size: 0.72rem; color: #6B7280;">Flagged Exposure</div>
                <div style="font-size: 1.2rem; font-weight: 800; color: {badge_fg};">${impact:,.2f}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Locate matching Roster and Invoice rows from active session state or saved exception payload
    df_roster = st.session_state.get("df_roster")
    df_invoice = st.session_state.get("df_invoice")
    if (df_invoice is None or df_invoice.empty) and (st.session_state.get("audit_results") or {}).get("invoice_records"):
        df_invoice = pd.DataFrame(st.session_state["audit_results"]["invoice_records"])

    roster_record = exc.get("roster_row")
    if not roster_record and df_roster is not None and not df_roster.empty and "Employee_ID" in df_roster.columns:
        m_ros = df_roster[df_roster["Employee_ID"].astype(str).str.strip() == emp_id]
        if not m_ros.empty:
            roster_record = m_ros.iloc[0].to_dict()

    invoice_record = exc.get("invoice_row")
    if not invoice_record and df_invoice is not None and not df_invoice.empty and "Employee_ID" in df_invoice.columns:
        m_inv = df_invoice[df_invoice["Employee_ID"].astype(str).str.strip() == emp_id]
        if not m_inv.empty:
            invoice_record = m_inv.iloc[0].to_dict()

    # --- COLUMN 1 HTML: CONTRACT RULE ---
    raw_clause = str(exc.get("contract_clause") or exc.get("clause_excerpt") or "Verbatim rate/SLA schedule applied.").strip()
    highlighted_clause = re.sub(
        r"(\$[0-9,]+(?:\.[0-9]+)?|\b\d+\s*(?:hours?|hrs?|days?)\b)",
        r'<mark style="background: #FEF08A; color: #111827; padding: 1px 4px; border-radius: 4px; font-weight: 600;">\1</mark>',
        raw_clause,
        flags=re.IGNORECASE,
    )
    col1_body = f'<div style="font-size: 0.80rem; color: #374151; line-height: 1.55;">{highlighted_clause}</div>'

    # --- COLUMN 2 HTML: HR/ACCESS ROSTER ---
    if roster_record is not None:
        off_dt = str(roster_record.get("Offboard_Date", "")).strip()
        deact_dt = str(roster_record.get("Access_Deactivation_Date", roster_record.get("Access_Revoked_Date", ""))).strip()
        status_val = str(
            roster_record.get("Status", "Offboarded" if off_dt and off_dt.lower() not in ("nan", "none", "active", "") else "Active")
        ).strip()
        is_off = status_val.lower() in ("offboarded", "inactive", "terminated") or (
            off_dt and off_dt.lower() not in ("nan", "none", "active", "")
        )
        st_badge = (
            f'<span style="background:#FEE2E2; color:#B91C1C; padding:2px 6px; border-radius:4px; font-weight:600;">{status_val}</span>'
            if is_off
            else f'<span style="background:#DCFCE7; color:#15803D; padding:2px 6px; border-radius:4px; font-weight:600;">{status_val}</span>'
        )
        off_clean = off_dt if off_dt and off_dt.lower() != "nan" else "—"
        deact_clean = deact_dt if deact_dt and deact_dt.lower() != "nan" else "—"
        col2_body = (
            f'<div style="font-size: 0.80rem; color: #374151; line-height: 1.75;">'
            f'<div><strong>Employee ID:</strong> {emp_id}</div>'
            f'<div><strong>Approved Role:</strong> {roster_record.get("Role", "N/A")}</div>'
            f'<div><strong>Roster Status:</strong> {st_badge}</div>'
            f'<div><strong>Offboard Date:</strong> {off_clean}</div>'
            f'<div><strong>Access Revoked:</strong> {deact_clean}</div>'
            f'</div>'
        )
    else:
        col2_body = (
            f'<div style="font-size: 0.80rem; color: #B91C1C; line-height: 1.55;">'
            f'<strong>Not Found in HR Roster</strong><br/>'
            f'Employee ID <code>{emp_id}</code> has no active or historical authorization on this engagement.'
            f'</div>'
        )

    # --- COLUMN 3 HTML: VENDOR INVOICE LEDGER ---
    if invoice_record is not None:
        inv_id = invoice_record.get("Invoice_ID", invoice_record.get("Source_Invoice", "N/A"))
        b_rate = float(invoice_record.get("Billed_Hourly_Rate", 0.0))
        b_hrs = float(invoice_record.get("Hours_Billed", 0.0))
        b_tot = float(invoice_record.get("Total_Charged", 0.0))
        rate_html = (
            f'<span style="background:#FEE2E2; color:#B91C1C; padding:1px 6px; border-radius:4px; font-weight:700;">${b_rate:,.2f}/hr</span>'
            if "Rate" in exc_type
            else f"${b_rate:,.2f}/hr"
        )
        col3_body = (
            f'<div style="font-size: 0.80rem; color: #374151; line-height: 1.75;">'
            f'<div><strong>Invoice Ref:</strong> {inv_id}</div>'
            f'<div><strong>Billed Role:</strong> {invoice_record.get("Role", "N/A")}</div>'
            f'<div><strong>Hours Billed:</strong> {b_hrs:g} hrs</div>'
            f'<div><strong>Billed Rate:</strong> {rate_html}</div>'
            f'<div><strong>Total Charged:</strong> <strong>${b_tot:,.2f}</strong></div>'
            f'</div>'
        )
    else:
        col3_body = (
            '<div style="font-size: 0.80rem; color: #6B7280; line-height: 1.55;">'
            'No active invoice line item billed for this cycle (Security / IAM SLA finding only).'
            '</div>'
        )

    # --- UNIFIED EQUAL-HEIGHT 3-COLUMN CSS GRID ---
    xray_grid_html = (
        '<div style="display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; align-items: stretch; margin-bottom: 14px;">'
        '<div style="background: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 12px; padding: 14px 16px; display: flex; flex-direction: column;">'
        '<div style="font-size: 0.82rem; font-weight: 700; color: #1E3A8A; margin-bottom: 8px;">1. Contract Rule</div>'
        f'{col1_body}'
        '</div>'
        '<div style="background: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 12px; padding: 14px 16px; display: flex; flex-direction: column;">'
        '<div style="font-size: 0.82rem; font-weight: 700; color: #065F46; margin-bottom: 8px;">2. HR/Access Roster</div>'
        f'{col2_body}'
        '</div>'
        '<div style="background: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 12px; padding: 14px 16px; display: flex; flex-direction: column;">'
        '<div style="font-size: 0.82rem; font-weight: 700; color: #9A3412; margin-bottom: 8px;">3. Vendor Invoice Ledger</div>'
        f'{col3_body}'
        '</div>'
        '</div>'
    )
    st.markdown(xray_grid_html, unsafe_allow_html=True)

    safe_details = str(exc.get("details", "")).replace("$", r"\$")
    st.info(f"**Deterministic Finding:** {safe_details}")


@st.dialog("Execute Remediation & Action", width="large")
def show_remediation_modal(idx: int, exc: dict, user_email: str, extracted_rules, active_provider: str, active_api_key: str):
    is_sla = "SLA" in exc.get("type", "")
    safe_details = str(exc["details"]).replace("$", r"\$")
    st.markdown(f"**Resource:** {exc['resource']} &nbsp;|&nbsp; **Financial Exposure:** **\\${exc['impact']:,.2f}**")
    st.caption(safe_details)
    st.markdown("---")

    draft_key = f"rem_draft_{idx}"

    if is_sla:
        if draft_key not in st.session_state:
            with st.spinner("Drafting IT security revocation ticket..."):
                st.session_state[draft_key] = draft_remediation_notice(
                    exc,
                    extracted_rules.client_name,
                    extracted_rules.project_name,
                    provider=active_provider,
                    api_key=active_api_key,
                )

        it_email = st.session_state.get("it_helpdesk_email", "it-security-desk@company.com")
        recipient = st.text_input("IT Security Helpdesk Recipient", value=it_email)
        subject = st.text_input(
            "Ticket Subject",
            value=f"[URGENT SLA BREACH] Immediate Access Revocation — {exc['resource']} ({extracted_rules.project_name})"
        )
        body = st.text_area("Escalation Ticket Body", value=st.session_state[draft_key], height=220)

        if st.button("Send IT Revocation Ticket & Close", type="primary", use_container_width=True):
            ok, status_msg = send_it_ticket_email(recipient.strip(), subject.strip(), body)
            note = f"IT ticket dispatched to {recipient.strip()} ({'Live SMTP' if ok else 'Logged'})"
            st.session_state["exception_states"][idx] = {
                "stage": "MITIGATED",
                "label": "Remediated & Closed",
                "note": note,
            }
            run_id = st.session_state.get("current_run_id")
            if run_id:
                update_audit_run_states(run_id, st.session_state["exception_states"])
                log_exception_decision(run_id, user_email, extracted_rules.client_name, extracted_rules.project_name, exc, "MITIGATED", note)
            st.rerun()
    else:
        action_method = st.selectbox(
            "Recovery Mechanism",
            options=[
                "Accounts Payable Invoice Deduction",
                "Vendor Credit Memo Issuance",
                "Internal Cross-Charge Adjustment",
            ],
        )

        # Draft & show external commercial notice ONLY when Vendor Credit Memo Issuance is selected
        if action_method == "Vendor Credit Memo Issuance":
            if draft_key not in st.session_state:
                with st.spinner("Drafting commercial credit memo notice..."):
                    st.session_state[draft_key] = draft_remediation_notice(
                        exc,
                        extracted_rules.client_name,
                        extracted_rules.project_name,
                        provider=active_provider,
                        api_key=active_api_key,
                    )
            notice_body = st.text_area(
                "Formal Commercial Notice / Credit Memo Request",
                value=st.session_state[draft_key],
                height=190,
            )

        ref_id = st.text_input("ERP / Credit Memo Reference ID", placeholder="e.g., CM-2026-8841")

        if st.button("Confirm Recovery & Close Exception", type="primary", use_container_width=True):
            ref_tag = f" [Ref: {ref_id.strip()}]" if ref_id.strip() else ""
            note = f"Closed via {action_method}{ref_tag} by {user_email}"
            st.session_state["exception_states"][idx] = {
                "stage": "MITIGATED",
                "label": "Remediated & Closed",
                "note": note,
            }
            run_id = st.session_state.get("current_run_id")
            if run_id:
                update_audit_run_states(run_id, st.session_state["exception_states"])
                log_exception_decision(run_id, user_email, extracted_rules.client_name, extracted_rules.project_name, exc, "MITIGATED", note)
            st.rerun()

@st.dialog("Authorize Commercial / Security Waiver")
def show_waive_modal(idx: int, exc: dict, user_email: str, extracted_rules):
    st.markdown(f"**Waiving Exception:** {exc['resource']} (`${exc['impact']:,.2f}`)")
    st.caption(exc["details"])
    justification = st.text_area(
        "Mandatory Audit Justification",
        placeholder="Provide written approval reference (e.g., Signed Change Request #CR-14, Executive Rate Exception)..."
    )

    if st.button("Confirm Waiver", type="primary", use_container_width=True):
        if not justification.strip():
            st.error("Written justification is required to issue a waiver.")
            return
        note = f"Waived by {user_email}: {justification.strip()}"
        st.session_state["exception_states"][idx] = {
            "stage": "WAIVED",
            "label": "Waived by Finance-Admin",
            "note": note
        }
        run_id = st.session_state.get("current_run_id")
        if run_id:
            update_audit_run_states(run_id, st.session_state["exception_states"])
            log_exception_decision(run_id, user_email, extracted_rules.client_name, extracted_rules.project_name, exc, "WAIVED", justification.strip())
        st.rerun()


@st.dialog("Override Autonomous Remediation Policy")
def show_policy_override_modal(idx: int, exc: dict, user_email: str, extracted_rules):
    st.warning(f"Automatically remediated by system policy: **{exc['resource']}** (`${exc['impact']:,.2f}`)")
    st.caption(exc["details"])

    override_action = st.radio(
        "Select Human Override Action",
        options=[
            "Waive Exception (Approve Commercial / Security Override)",
            "Re-Open for Manual Governed Review"
        ]
    )
    reason = st.text_area(
        "Mandatory Override Justification",
        placeholder="e.g., Pre-approved rush rate per SOW email addendum / Delayed HR offboard entry..."
    )

    if st.button("Confirm Human Override", type="primary", use_container_width=True):
        if not reason.strip():
            st.error("Please provide a written justification before overriding an automated policy.")
            return

        run_id = st.session_state.get("current_run_id")
        if override_action.startswith("Waive"):
            new_state = {
                "stage": "WAIVED",
                "label": "Waived (Policy Overridden)",
                "note": f"Policy overridden & waived by {user_email}: {reason.strip()}"
            }
            audit_event = "POLICY_OVERRIDDEN_TO_WAIVED"
        else:
            new_state = {
                "stage": "PENDING_APPROVAL",
                "label": "Re-Opened for Manual Review",
                "note": f"Auto-remediation ruled out by {user_email}: {reason.strip()}"
            }
            audit_event = "POLICY_OVERRIDDEN_TO_MANUAL"

        st.session_state["exception_states"][idx] = new_state
        if run_id:
            update_audit_run_states(run_id, st.session_state["exception_states"])
            log_exception_decision(run_id, user_email, extracted_rules.client_name, extracted_rules.project_name, exc, audit_event, reason.strip())
        st.rerun()