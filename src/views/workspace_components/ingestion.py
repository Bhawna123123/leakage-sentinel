import os
import pandas as pd
import streamlit as st
import pdfplumber
from src.agents.extractor import extract_contract_rules, ContractSchema
from src.engine.auditor import run_reconciliation_audit
from src.engine.db import (
    fetch_audit_history,
    load_audit_run_by_id,
    log_audit_run,
    update_audit_run_states,
    log_exception_decision,
    get_setting,
    save_audit_invoice_lines
)
from src.engine.notifier import send_it_ticket_email
from src.views.workspace_components.modals import attach_evidence_to_exceptions
from src.engine.schema_mapper import normalize_dataframe_columns


def read_contract_file(file_obj) -> str:
    if isinstance(file_obj, str):
        with open(file_obj, "r", encoding="utf-8") as f:
            return f.read()
    if file_obj.name.lower().endswith(".pdf"):
        with pdfplumber.open(file_obj) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    return file_obj.getvalue().decode("utf-8", errors="ignore")


@st.cache_data(show_spinner=False)
def get_cached_rules(contract_text: str, provider: str, api_key: str) -> ContractSchema:
    return extract_contract_rules(contract_text, provider=provider, api_key=api_key)


def render_ingestion_panel(user_email: str, user_perms: dict):
    """Renders the New Reconciliation & Load Previous Audit Run panel."""
    is_finance_admin = user_perms.get("can_approve_exceptions", False)

    with st.container(border=True):
        tab_new, tab_load = st.tabs(["New Reconciliation", "Load Previous Run"])

        with tab_new:
            use_sample = st.toggle("Load Sample Demo Data", value=False)
            ready_to_run = False
            contract_source = None
            df_roster = None
            df_invoice = None

            if use_sample:
                contract_source = ["data/mock/contract.txt"]
                df_roster = pd.read_csv("data/mock/roster.csv")
                df_invoice = pd.read_csv("data/mock/invoice.csv")
                ready_to_run = True
                st.info("Sample dataset loaded: `contract.txt`, `roster.csv`, and `invoice.csv`.")
            else:
                u1, u2, u3 = st.columns(3, gap="medium")
                with u1:
                    uploaded_contracts = st.file_uploader(
                        "1. Client Contracts (PDF or TXT)", type=["pdf", "txt"], accept_multiple_files=True
                    )
                with u2:
                    uploaded_roster = st.file_uploader("2. Master HR Roster (CSV)", type=["csv"])
                with u3:
                    uploaded_invoices = st.file_uploader(
                        "3. Billing Invoices (CSV)", type=["csv"], accept_multiple_files=True
                    )

                if uploaded_contracts and uploaded_roster and uploaded_invoices:
                    contract_source = uploaded_contracts
                    df_roster = pd.read_csv(uploaded_roster)
                    inv_frames = []
                    for inv_file in uploaded_invoices:
                        part_df = pd.read_csv(inv_file)
                        part_df["Source_Invoice"] = inv_file.name
                        inv_frames.append(part_df)
                    df_invoice = pd.concat(inv_frames, ignore_index=True)
                    ready_to_run = True

            run_audit = st.button(
                "Run Reconciliation Audit",
                icon=":material/play_arrow:",
                type="primary",
                disabled=not ready_to_run,
            )

        with tab_load:
            history_rows = fetch_audit_history()
            if not history_rows:
                st.info("No saved audit runs found yet.")
            else:
                run_options = {
                    f"Run #{r[0]} — {r[4]} ({r[5]}) • {r[1]} [{r[9]} exceptions]": r[0]
                    for r in history_rows
                }
                c_sel, c_btn = st.columns([3.5, 1.2])
                selected_label = c_sel.selectbox("Select Saved Audit Run", options=list(run_options.keys()), label_visibility="collapsed")
                if c_btn.button("Load Run", icon=":material/folder_open:", type="primary", use_container_width=True):
                    loaded = load_audit_run_by_id(run_options[selected_label])
                    if loaded:
                        saved_inv_rows = loaded["audit_results"].get("invoice_records")
                        restored_df_inv = pd.DataFrame(saved_inv_rows) if saved_inv_rows else None
                        st.session_state.update({
                            "current_run_id": loaded["id"],
                            "audit_results": loaded["audit_results"],
                            "extracted_rules": ContractSchema.model_validate_json(loaded["rules_json"]),
                            "exception_states": loaded["exception_states"],
                            "df_roster": None,
                            "df_invoice": restored_df_inv,
                            "contract_text": f"[Loaded Historical Audit Run #{loaded['id']}.]",
                            "active_dialog": None,
                        })
                        st.rerun()
    if run_audit:
        provider = st.session_state["selected_provider"]
        api_key = st.session_state["custom_api_key"]
        if not api_key:
            st.error(f"Missing {provider} API Key. Configure it under **AI Engine Settings** or server secrets.")
        else:
            try:
                with st.spinner(f"Compiling contract rules via {provider} and reconciling ledgers..."):
                    sources_list = contract_source if isinstance(contract_source, list) else [contract_source]
                    combined_parts = []
                    for src in sources_list:
                        doc_label = src.name if hasattr(src, "name") else os.path.basename(str(src))
                        combined_parts.append(f"=== DOCUMENT: {doc_label} ===\n{read_contract_file(src)}")
                    contract_text = "\n\n".join(combined_parts)

                    # Normalize both dataFrames automatically
                    df_roster, roster_renames = normalize_dataframe_columns(df_roster, "roster", provider, api_key)
                    df_invoice, invoice_renames = normalize_dataframe_columns(df_invoice, "invoice", provider, api_key)

                    extracted_rules = get_cached_rules(contract_text, provider, api_key)
                    audit_results = run_reconciliation_audit(df_roster, df_invoice, extracted_rules)
                    audit_results["total_billed"] = float(df_invoice["Total_Charged"].astype(float).sum())
                    audit_results["invoice_line_count"] = int(len(df_invoice))
                    keep_cols = [c for c in ["Invoice_ID", "Employee_ID", "Name", "Role", "Hours_Billed", "Billed_Hourly_Rate", "Total_Charged", "Source_Invoice"] if c in df_invoice.columns]
                    audit_results["invoice_records"] = df_invoice[keep_cols].to_dict(orient="records")
                    attach_evidence_to_exceptions(audit_results, contract_text, df_roster, df_invoice)

                    auto_rate_limit = float(get_setting("auto_remediate_rate_cap", "0.0") or 0.0)
                    auto_sla_enabled = str(get_setting("auto_remediate_sla", "true")).strip().lower() == "true"
                    it_desk_email = st.session_state.get("it_helpdesk_email", "it-security-desk@company.com")

                    role_name = str(user_perms.get("role_name", "")).strip()
                    is_finance_admin = bool(user_perms.get("can_approve_disputes", False)) or role_name in ("Finance-Admin", "Admin")

                    initial_states = {}
                    for idx, exc in enumerate(audit_results.get("exceptions", []), start=1):
                        impact_val = float(exc.get("impact", 0.0))
                        exc_type = exc.get("type", "")

                        if exc_type == "Contractual Rate Variance" and auto_rate_limit > 0 and impact_val <= auto_rate_limit:
                            initial_states[idx] = {
                                "stage": "MITIGATED",
                                "label": "Auto-Remediated (Policy)",
                                "note": f"Auto-capped under policy (<= ${auto_rate_limit:,.2f})",
                            }
                        elif "SLA" in exc_type and auto_sla_enabled:
                            auto_subj = f"[URGENT SLA BREACH] Immediate Access Revocation — {exc['resource']} ({extracted_rules.project_name})"
                            auto_body = (
                                f"Team,\n\nAutomated Security Policy Trigger: Offboarded resource **{exc['resource']}** "
                                f"for **{extracted_rules.client_name} ({extracted_rules.project_name})** breached the revocation SLA.\n\n"
                                f"**Details:** {exc['details']}\n"
                                f"**Accrued Penalty Exposure:** ${impact_val:,.2f} USD\n\n"
                                f"Please revoke all SSO, VPN, and repository keys immediately and reply with the deactivation timestamp."
                            )
                            sent_ok, _ = send_it_ticket_email(it_desk_email, auto_subj, auto_body)
                            initial_states[idx] = {
                                "stage": "MITIGATED",
                                "label": "Auto-Remediated (IT Ticket Sent)",
                                "note": f"Auto-dispatched IT ticket to {it_desk_email} ({'Live SMTP' if sent_ok else 'Logged'})",
                            }
                        elif is_finance_admin:
                            initial_states[idx] = {
                                "stage": "PENDING_APPROVAL",
                                "label": "Pending Finance-Admin Approval",
                                "note": f"Generated directly by {user_email}",
                            }

                    run_id = log_audit_run(user_email, provider, extracted_rules, audit_results)
                    save_audit_invoice_lines(run_id, df_invoice)
                    if initial_states:
                        update_audit_run_states(run_id, initial_states)

                    for idx, exc in enumerate(audit_results.get("exceptions", []), start=1):
                        st_item = initial_states.get(idx, {})
                        if st_item.get("stage") == "MITIGATED":
                            ev_type, ev_note = "AUTO_MITIGATED_BY_POLICY", st_item.get("note", "Policy auto-remediated")
                        elif is_finance_admin:
                            ev_type, ev_note = "PENDING_APPROVAL", "Detected & queued for Finance-Admin review"
                        else:
                            ev_type, ev_note = "DETECTED", "Detected by reconciliation engine (awaiting Analyst submission)"

                        log_exception_decision(
                            run_id,
                            user_email,
                            extracted_rules.client_name,
                            extracted_rules.project_name,
                            exc,
                            ev_type,
                            ev_note,
                        )

                    st.session_state.update({
                        "current_run_id": run_id,
                        "contract_text": contract_text,
                        "extracted_rules": extracted_rules,
                        "audit_results": audit_results,
                        "df_roster": df_roster,
                        "df_invoice": df_invoice,
                        "exception_states": initial_states,
                        "active_dialog": None,
                    })
                    st.rerun()
            except Exception as e:
                st.error(f"Audit Execution Error: {e}")