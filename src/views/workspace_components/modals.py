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


@st.dialog("Contract & Ledger Evidence", width="large")
def show_evidence_modal(exc: dict):
    safe_details = str(exc["details"]).replace("$", r"\$")
    st.markdown(f"**{exc['resource']}** — `{exc['type']}` (**\\${exc['impact']:,.2f}**)")
    st.caption(safe_details)
    st.markdown("---")

    st.markdown("**1. Verbatim Governing Contract Clause**")
    st.info(exc.get("contract_clause") or "Clause reference extracted from active engagement schedule.")

    c1, c2 = st.columns(2, gap="medium")
    with c1:
        st.markdown("**2. HR & Access Roster Record**")
        roster_data = exc.get("roster_row", {"Status": "Historical run — raw PII purged"})
        df_roster_kv = pd.DataFrame(
            [{"Field": k.replace("_", " "), "Value": str(v)} for k, v in roster_data.items()]
        )
        st.dataframe(df_roster_kv, use_container_width=True, hide_index=True)

    with c2:
        st.markdown("**3. Billing Invoice Line Item**")
        invoice_data = exc.get("invoice_row", {"Status": "Historical run — raw PII purged"})
        df_invoice_kv = pd.DataFrame(
            [{"Field": k.replace("_", " "), "Value": str(v)} for k, v in invoice_data.items()]
        )
        st.dataframe(df_invoice_kv, use_container_width=True, hide_index=True)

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