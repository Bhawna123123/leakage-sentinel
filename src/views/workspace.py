import os
import json
import re
from datetime import datetime
import pandas as pd
import streamlit as st
from src.agents.extractor import read_contract_file, extract_contract_rules, draft_remediation_notice
from src.engine.auditor import run_reconciliation_audit
from src.engine.db import log_audit_run, log_exception_decision, update_audit_run_states, get_setting
from src.engine.notifier import send_it_ticket_email
from src.agents.extractor import ContractSchema, read_contract_file, extract_contract_rules, draft_remediation_notice
from src.engine.db import log_audit_run, log_exception_decision, update_audit_run_states, fetch_audit_history, load_audit_run_by_id

def esc(text: str) -> str:
    """Escapes $ signs so Streamlit never parses currency pairs as LaTeX math."""
    return str(text).replace("$", "\\$")

# def attach_evidence_to_exceptions(audit_results: dict, contract_text: str, df_roster: pd.DataFrame, df_invoice: pd.DataFrame):
#     """Attaches exact HR Roster and Invoice rows alongside the AI-extracted contract clause."""
#     df_r = df_roster.copy()
#     df_r.columns = df_r.columns.str.strip()
#     df_i = df_invoice.copy()
#     df_i.columns = df_i.columns.str.strip()

#     for exc in audit_results.get("exceptions", []):
#         id_match = re.search(r"\(([^)]+)\)", exc["resource"])
#         emp_id = id_match.group(1).strip() if id_match else ""

#         r_match = df_r[df_r["Employee_ID"].astype(str).str.strip() == emp_id] if emp_id and "Employee_ID" in df_r.columns else pd.DataFrame()
#         exc["roster_row"] = r_match.to_dict(orient="records")[0] if not r_match.empty else {"Status": "Not found in HR Roster (Unapproved Resource)"}

#         i_match = df_i[df_i["Employee_ID"].astype(str).str.strip() == emp_id] if emp_id and "Employee_ID" in df_i.columns else pd.DataFrame()
#         exc["invoice_row"] = i_match.to_dict(orient="records")[0] if not i_match.empty else {"Status": "No direct billing line item on invoice"}

def attach_evidence_to_exceptions(audit_results: dict, contract_text: str, df_roster: pd.DataFrame, df_invoice: pd.DataFrame):
    """Attaches exact HR Roster and Invoice rows (matched by Employee_ID and Source_Invoice) alongside the AI-extracted contract clause."""
    df_r = df_roster.copy()
    df_r.columns = df_r.columns.str.strip()
    df_i = df_invoice.copy()
    df_i.columns = df_i.columns.str.strip()

    for exc in audit_results.get("exceptions", []):
        id_match = re.search(r"\(([^)]+)\)", exc["resource"])
        emp_id = id_match.group(1).strip() if id_match else ""

        # Match exact HR Roster record
        r_match = df_r[df_r["Employee_ID"].astype(str).str.strip() == emp_id] if emp_id and "Employee_ID" in df_r.columns else pd.DataFrame()
        exc["roster_row"] = r_match.to_dict(orient="records")[0] if not r_match.empty else {"Status": "Not found in HR Roster (Unapproved Resource)"}

        # Match exact Invoice Ledger record (scoped to the specific Source_Invoice filename if present)
        inv_file_match = re.search(r"\[([^\]]+\.csv)\]", exc.get("details", ""))
        inv_filename = inv_file_match.group(1).strip() if inv_file_match else ""

        if emp_id and "Employee_ID" in df_i.columns:
            i_match = df_i[df_i["Employee_ID"].astype(str).str.strip() == emp_id]
            if inv_filename and "Source_Invoice" in i_match.columns:
                i_match = i_match[i_match["Source_Invoice"].astype(str).str.strip() == inv_filename]
        else:
            i_match = pd.DataFrame()

        exc["invoice_row"] = i_match.to_dict(orient="records")[0] if not i_match.empty else {"Status": "No direct billing line item on invoice"}


def build_adjusted_invoice(df_invoice: pd.DataFrame, df_roster: pd.DataFrame, extracted_rules) -> pd.DataFrame:
    """Generates a corrected invoice ledger removing unapproved resources and capping overbilled rates."""
    df_adj = df_invoice.copy()
    df_adj.columns = df_adj.columns.str.strip()
    df_r = df_roster.copy()
    df_r.columns = df_r.columns.str.strip()

    role_rate_map = {
        r.standard_role_title.strip().lower(): r.contracted_hourly_rate
        for r in extracted_rules.billing_rules
    }
    default_rate = extracted_rules.billing_rules[0].contracted_hourly_rate if extracted_rules.billing_rules else 0.0

    approved_ids = set(df_r["Employee_ID"].astype(str).str.strip())
    df_adj = df_adj[df_adj["Employee_ID"].astype(str).str.strip().isin(approved_ids)].copy()

    for idx, row in df_adj.iterrows():
        emp_id = str(row["Employee_ID"]).strip()
        emp_role = str(df_r[df_r["Employee_ID"].astype(str).str.strip() == emp_id].iloc[0]["Role"]).strip()
        cap_rate = role_rate_map.get(emp_role.lower(), default_rate)
        if float(row["Billed_Hourly_Rate"]) > cap_rate:
            df_adj.at[idx, "Billed_Hourly_Rate"] = cap_rate
            df_adj.at[idx, "Total_Charged"] = round(float(row["Hours_Billed"]) * cap_rate, 2)

    return df_adj

@st.dialog("🔍 Audit Evidence & Source Records", width="large")
def show_evidence_modal(idx: int, exc: dict):
    st.markdown(f"**Exception #{idx:02d}:** `{exc['type']}` &nbsp;|&nbsp; **Resource:** {exc['resource']} &nbsp;|&nbsp; **Financial Impact:** `${exc['impact']:,.2f} USD`")
    st.caption(esc(exc["details"]))

    st.markdown("###### 📜 Exact Contract Clause")
    st.info(esc(exc.get("contract_clause", "Clause snippet unavailable.")))

    c_r, c_i = st.columns(2)
    with c_r:
        st.markdown("###### 👤 Exact HR Roster Record")
        st.dataframe(pd.DataFrame([exc.get("roster_row", {})]), use_container_width=True, hide_index=True)
    with c_i:
        st.markdown("###### 🧾 Exact Invoice Ledger Record")
        st.dataframe(pd.DataFrame([exc.get("invoice_row", {})]), use_container_width=True, hide_index=True)

    if st.button("Close", use_container_width=True):
        st.session_state["active_dialog"] = None
        st.rerun()

@st.dialog("⚖️ Waive Exception (Governance Override)")
def show_waive_modal(idx: int, exc: dict, user_email: str, extracted_rules):
    is_sla = "SLA" in exc["type"]
    st.markdown(f"**Resource:** {exc['resource']} &nbsp;|&nbsp; **Exposure:** `${exc['impact']:,.2f} USD`")
    st.caption(esc(exc["details"]))

    placeholder_hint = (
        "e.g., Approved 10-day handover access extension per Client CR #CR-408 & Security Exception #SEC-19"
        if is_sla
        else "e.g., Rate variance pre-approved by Account VP per SOW Amendment #2"
    )
    waive_reason = st.text_input("Mandatory Override Justification & Approval Reference", placeholder=placeholder_hint)
    c1, c2 = st.columns([2, 1])
    with c1:
        if st.button("Confirm Waiver & Close", type="primary", use_container_width=True):
            if not waive_reason.strip():
                st.error("Please enter a justification reason before waiving.")
            else:
                run_id = st.session_state.get("current_run_id")
                st.session_state["exception_states"][idx] = {
                    "stage": "WAIVED",
                    "label": "⚖️ Waived by Finance-Admin",
                    "note": waive_reason.strip(),
                    "by": user_email
                }
                update_audit_run_states(st.session_state.get("current_run_id"), st.session_state["exception_states"])
                log_exception_decision(run_id, user_email, extracted_rules.client_name, extracted_rules.project_name, exc, "WAIVED", waive_reason.strip())
                st.session_state["active_dialog"] = None
                st.rerun()
    with c2:
        if st.button("Cancel", use_container_width=True):
            st.session_state["active_dialog"] = None
            st.rerun()


@st.dialog("🛠️ Analyst Remediation & Resolution", width="large")
def show_remediation_modal(idx: int, exc: dict, user_email: str, extracted_rules, email_text: str):
    run_id = st.session_state.get("current_run_id")
    is_sla = "SLA" in exc["type"]
    st.markdown(f"**Exception #{idx:02d}:** `{exc['type']}` &nbsp;|&nbsp; **Resource:** {exc['resource']} &nbsp;|&nbsp; **Impact:** `${exc['impact']:,.2f} USD`")
    st.caption(esc(exc["details"]))
    st.markdown("---")

    if is_sla:
        st.markdown("###### 🔒 Automated IT Security Ticketing (Access Revocation)")
        target_it_email = get_setting("it_helpdesk_email", os.environ.get("IT_HELPDESK_EMAIL", "it-security-desk@company.com"))
        to_addr = st.text_input("Recipient IT Helpdesk / Ticketing Email", value=target_it_email)
        ticket_subject = st.text_input(
            "Ticket Subject",
            value=f"[P1 SLA BREACH] Immediate Access Revocation Required - {exc['resource']} ({extracted_rules.project_name})"
        )
        ticket_body = st.text_area("Escalation Ticket Body", value=email_text, height=180)

        c_send, c_close = st.columns([2, 1])
        with c_send:
            if st.button("📧 Send IT Ticket Email & Close Exception", type="primary", use_container_width=True):
                ok, status_msg = send_it_ticket_email(to_addr.strip(), ticket_subject.strip(), ticket_body)
                if ok:
                    note_str = f"IT Ticket emailed to {to_addr.strip()} by {user_email}"
                    st.session_state["exception_states"][idx] = {
                        "stage": "MITIGATED",
                        "label": "🏁 IT Ticket Sent & Closed",
                        "note": note_str
                    }
                    update_audit_run_states(st.session_state.get("current_run_id"), st.session_state["exception_states"])
                    log_exception_decision(run_id, user_email, extracted_rules.client_name, extracted_rules.project_name, exc, "IT_TICKET_EMAILED", note_str)
                    st.session_state["active_dialog"] = None
                    st.rerun()
                else:
                    st.error(status_msg)
        with c_close:
            if st.button("Cancel", use_container_width=True):
                st.session_state["active_dialog"] = None
                st.rerun()

    else:
        st.markdown("###### 💼 Finance & Payroll Remediation Log")
        remedy_type = st.selectbox(
            "Select Remediation Action Taken",
            options=[
                "Deducted excess billing from next payroll / vendor payout cycle",
                "Updated invoice in ERP & issued revised billing statement",
                "Removed unapproved resource & raised vendor credit memo",
                "Adjusted rate card master in ERP billing system"
            ]
        )
        remedy_notes = st.text_area(
            "Remediation Notes & Reference ID (Invoice #, Credit Memo #, or Payroll Batch)",
            placeholder="e.g., Updated INV-9901 in SAP and scheduled $4,000 deduction in Dec 2026 payroll/vendor settlement batch #PR-12."
        )

        with st.expander("✉️ View / Copy Advisory Dispute Notice for Vendor or Client"):
            st.code(email_text, language=None)

        c_save, c_close = st.columns([2, 1])
        with c_save:
            if st.button("✅ Record Remediation & Close Exception", type="primary", use_container_width=True):
                if not remedy_notes.strip():
                    st.error("Please enter a reference ID or remediation note before closing.")
                else:
                    full_note = f"{remedy_type} — {remedy_notes.strip()} (by {user_email})"
                    st.session_state["exception_states"][idx] = {
                        "stage": "MITIGATED",
                        "label": "🏁 Remediated & Closed",
                        "note": full_note
                    }
                    update_audit_run_states(st.session_state.get("current_run_id"), st.session_state["exception_states"])
                    log_exception_decision(run_id, user_email, extracted_rules.client_name, extracted_rules.project_name, exc, "BILLING_REMEDIATED", full_note)
                    st.session_state["active_dialog"] = None
                    st.rerun()
        with c_close:
            if st.button("Cancel", use_container_width=True):
                st.session_state["active_dialog"] = None
                st.rerun()

@st.cache_data(show_spinner=False)
def get_cached_rules(contract_text: str, provider: str, api_key: str):
    return extract_contract_rules(contract_text, provider=provider, api_key=api_key)

@st.cache_data(show_spinner=False)
def get_cached_notice(client_name: str, project_name: str, exc_json: str, provider: str, api_key: str):
    return draft_remediation_notice(client_name, project_name, json.loads(exc_json), provider=provider, api_key=api_key)

def render_workspace_page(user_perms: dict):
    user_email = user_perms["email"]
    role_name = user_perms["role_name"]
    is_finance_admin = (role_name == "Finance-Admin")
    is_analyst = (role_name == "Finance-Analyst")

    if "exception_states" not in st.session_state:
        st.session_state["exception_states"] = {}
    if "active_dialog" not in st.session_state:
        st.session_state["active_dialog"] = None

    with st.expander("📁 Reconciliation Source", expanded=(st.session_state["audit_results"] is None)):
        tab_new, tab_prev = st.tabs([
            "🆕 New Audit",
            "📂 Load Previous Results"
        ])

        run_audit = False
        contract_source, df_roster, df_invoice = None, None, None

        with tab_new:
            use_sample = st.toggle("Load Sample Demo Data", value=False)
            ready_to_run = False

            if use_sample:
                contract_source = ["data/mock/contract.txt"]
                df_roster = pd.read_csv("data/mock/roster.csv")
                df_invoice = pd.read_csv("data/mock/invoice.csv")
                ready_to_run = True
                st.info("✅ Pre-loaded sample files ready: `contract.txt`, `roster.csv`, and `invoice.csv`.")
            else:
                u1, u2, u3 = st.columns(3)
                with u1:
                    uploaded_contracts = st.file_uploader(
                        "1. Client Contracts (PDF or TXT)", type=["pdf", "txt"], accept_multiple_files=True
                    )
                with u2:
                    uploaded_roster = st.file_uploader("2. Master HR & Access Roster (CSV)", type=["csv"])
                with u3:
                    uploaded_invoices = st.file_uploader(
                        "3. Billing Invoice Ledgers (CSV)", type=["csv"], accept_multiple_files=True
                    )

                if uploaded_contracts and uploaded_roster and uploaded_invoices:
                    contract_source = uploaded_contracts
                    df_roster = pd.read_csv(uploaded_roster)
                    # Tag each invoice row with its source filename before combining
                    inv_frames = []
                    for inv_file in uploaded_invoices:
                        part_df = pd.read_csv(inv_file)
                        part_df["Source_Invoice"] = inv_file.name
                        inv_frames.append(part_df)
                    df_invoice = pd.concat(inv_frames, ignore_index=True)
                    ready_to_run = True
            # else:
            #     u1, u2, u3 = st.columns(3)
            #     with u1:
            #         uploaded_contract = st.file_uploader("1. Client Contract (PDF or TXT)", type=["pdf", "txt"])
            #     with u2:
            #         uploaded_roster = st.file_uploader("2. HR & Access Roster (CSV)", type=["csv"])
            #     with u3:
            #         uploaded_invoice = st.file_uploader("3. Billing Invoice Ledger (CSV)", type=["csv"])

            #     if uploaded_contract and uploaded_roster and uploaded_invoice:
            #         contract_source = uploaded_contract
            #         df_roster = pd.read_csv(uploaded_roster)
            #         df_invoice = pd.read_csv(uploaded_invoice)
            #         ready_to_run = True

            run_audit = st.button("⚡ Run Reconciliation Audit", type="primary", disabled=not ready_to_run)

        with tab_prev:
            past_runs = fetch_audit_history()
            if not past_runs:
                st.info("No previous reconciliation results available yet. Run an audit in the **New Reconciliation** tab first.")
            else:
                run_map = {
                    f"Run #{r[0]} — {r[4]} ({r[5]}) | {r[1]} | Submitted by {r[2]}": r[0]
                    for r in past_runs
                }
                c_sel, c_ld = st.columns([3.5, 1])
                with c_sel:
                    chosen_run = st.selectbox("Select Previous Reconciliation Run", list(run_map.keys()), label_visibility="collapsed")
                with c_ld:
                    if st.button("📂 Load Results", type="primary", use_container_width=True):
                        loaded = load_audit_run_by_id(run_map[chosen_run])
                        if loaded:
                            st.session_state.update({
                                "current_run_id": loaded["id"],
                                "audit_results": loaded["audit_results"],
                                "extracted_rules": ContractSchema.model_validate_json(loaded["rules_json"]),
                                "exception_states": loaded["exception_states"],
                                "df_roster": None,
                                "df_invoice": None,
                                "contract_text": f"[Loaded Historical Audit Run #{loaded['id']} • Submitted by {loaded['auditor_email']} on {loaded['timestamp']}. Raw PII source files purged per retention policy.]",
                                "active_dialog": None
                            })
                            st.rerun()

    if run_audit:
        provider = st.session_state["selected_provider"]
        api_key = st.session_state["custom_api_key"]
        if not api_key:
            st.error(f"Missing {provider} API Key. Configure it under **⚙️ AI Engine Settings** or in `.env`.")
        else:
            try:
                with st.spinner(f"Compiling contract rules via {provider} and reconciling ledgers..."):
                    # Supports both a single contract or a list of multiple contracts
                    sources_list = contract_source if isinstance(contract_source, list) else [contract_source]
                    combined_parts = []
                    for src in sources_list:
                        doc_label = src.name if hasattr(src, "name") else os.path.basename(str(src))
                        combined_parts.append(f"=== DOCUMENT: {doc_label} ===\n{read_contract_file(src)}")
                    contract_text = "\n\n".join(combined_parts)

                    extracted_rules = get_cached_rules(contract_text, provider, api_key)
                    audit_results = run_reconciliation_audit(df_roster, df_invoice, extracted_rules)

                    attach_evidence_to_exceptions(audit_results, contract_text, df_roster, df_invoice)

                    initial_states = (
                        {
                            idx: {
                                "stage": "PENDING_APPROVAL",
                                "label": "⏳ Ready for Finance-Admin Decision",
                                "note": f"Generated directly by {user_email}"
                            }
                            for idx in range(1, len(audit_results["exceptions"]) + 1)
                        }
                        if is_finance_admin
                        else {}
                    )

                    run_id = log_audit_run(user_email, provider, extracted_rules, audit_results)
                    if initial_states:
                        update_audit_run_states(run_id, initial_states)

                    # Immediately record every detected exception in Governance & Audit Trail with its Run ID
                    initial_event = "PENDING_APPROVAL" if is_finance_admin else "DETECTED"
                    initial_note = (
                        "Detected & queued for Finance-Admin review"
                        if is_finance_admin
                        else "Detected by reconciliation engine (awaiting Analyst submission)"
                    )
                    for exc in audit_results.get("exceptions", []):
                        log_exception_decision(
                            run_id,
                            user_email,
                            extracted_rules.client_name,
                            extracted_rules.project_name,
                            exc,
                            initial_event,
                            initial_note
                        )

                    st.session_state.update({
                        "current_run_id": run_id,
                        "contract_text": contract_text,
                        "extracted_rules": extracted_rules,
                        "audit_results": audit_results,
                        "df_roster": df_roster,
                        "df_invoice": df_invoice,
                        "exception_states": initial_states,
                        "active_dialog": None
                    })
                    st.rerun()
            except Exception as e:
                st.error(f"Audit Execution Error: {e}")

    if st.session_state["audit_results"] is not None:
        audit_results = st.session_state["audit_results"]
        extracted_rules = st.session_state["extracted_rules"]
        active_provider = st.session_state["selected_provider"]
        active_api_key = st.session_state["custom_api_key"]

        exceptions_list = audit_results.get("exceptions", [])
        exc_states = st.session_state.get("exception_states", {})
        daily_sla_fine = float(extracted_rules.offboarding_slas.daily_non_compliance_penalty_amount)

        total_identified = float(audit_results["total_leakage"] + audit_results["total_penalty"])
        leakage_prevented = 0.0
        cost_avoidance = 0.0
        waived_amount = 0.0
        open_exposure = 0.0

        for idx, exc in enumerate(exceptions_list, start=1):
            state_obj = exc_states.get(idx) or exc_states.get(str(idx)) or {}
            stage = state_obj.get("stage", "NEW") if isinstance(state_obj, dict) else "NEW"
            impact = float(exc.get("impact", 0.0))
            is_sla = "SLA" in exc.get("type", "")

            if stage == "MITIGATED":
                if is_sla:
                    # Net future 30-day cycle penalty halted (30-day exposure minus already incurred SLA fine)
                    cost_avoidance += max(0.0, (30 * daily_sla_fine) - impact)
                else:
                    # Hard-dollar billing overcharge recovered via credit memo / payroll deduction
                    leakage_prevented += impact
            elif stage == "WAIVED":
                waived_amount += impact
            else:
                open_exposure += impact

        k1, k2, k3, k4 = st.columns(4)
        k1.markdown(f"<div class='metric-card'><div class='metric-label'>Financial Leakage Identified</div><div class='metric-number'>${total_identified:,.2f}</div><div class='metric-sub'>Remaining open exposure: ${open_exposure:,.2f}</div></div>", unsafe_allow_html=True)
        k2.markdown(f"<div class='metric-card-highlight'><div class='metric-label'>Financial Leakage Prevented</div><div class='metric-number-green'>${leakage_prevented:,.2f}</div><div class='metric-sub'>Hard-dollar overcharges recovered</div></div>", unsafe_allow_html=True)
        k3.markdown(f"<div class='metric-card-highlight'><div class='metric-label'>Future Cost Avoidance</div><div class='metric-number-green'>${cost_avoidance:,.2f}</div><div class='metric-sub'>30-day SLA fine accrual halted</div></div>", unsafe_allow_html=True)
        k4.markdown(f"<div class='metric-card'><div class='metric-label'>Authorized Waivers</div><div class='metric-number'>${waived_amount:,.2f}</div><div class='metric-sub'>Approved commercial & SLA overrides</div></div>", unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)

        tab1, tab2, tab3, tab4 = st.tabs([
            "🚨 Exception Queue",
            "📊 Financial Analytics",
            "📋 Contract Rate Card & Rules",
            "🗂️ Source Ledgers & Contract"
        ])

        # with tab1:
        #     col_hdr, col_exp = st.columns([4, 1])
        #     # col_hdr.markdown("##### Maker-Checker Remediation Lifecycle (Analyst ➔ Finance-Admin ➔ Analyst Execution)")
        #     if audit_results["exceptions"]:
        #         export_rows = []
        #         for idx, exc in enumerate(audit_results["exceptions"], 1):
        #             raw_state = st.session_state["exception_states"].get(idx)
        #             stage_label = raw_state.get("label", "🆕 Detected") if isinstance(raw_state, dict) else "🆕 Detected"
        #             note_val = raw_state.get("note", "") if isinstance(raw_state, dict) else ""
        #             export_rows.append({
        #                 "Type": exc["type"],
        #                 "Resource": exc["resource"],
        #                 "Impact_USD": exc["impact"],
        #                 "Details": exc["details"],
        #                 "Workflow_Stage": stage_label,
        #                 "Governance_Note": note_val
        #             })
        #         df_export = pd.DataFrame(export_rows)
        #         col_exp.download_button("📥 Export CSV", df_export.to_csv(index=False).encode("utf-8"), "leakage_sentinel_governed_audit.csv", "text/csv", use_container_width=True)

        with tab1:
            col_hdr, col_exp = st.columns([4, 1])
            if audit_results["exceptions"]:
                export_rows = []
                for idx, exc in enumerate(audit_results["exceptions"], 1):
                    raw_state = st.session_state["exception_states"].get(idx) or st.session_state["exception_states"].get(str(idx))
                    stage_label = raw_state.get("label", "🆕 Detected") if isinstance(raw_state, dict) else "🆕 Detected"
                    clean_stage_label = re.sub(r"[^\x20-\x7E]+", "", stage_label).strip()
                    note_val = raw_state.get("note", "") if isinstance(raw_state, dict) else ""
                    export_rows.append({
                        "Type": exc["type"],
                        "Resource": exc["resource"],
                        "Impact_USD": exc["impact"],
                        "Details": exc["details"],
                        "Workflow_Stage": clean_stage_label,
                        "Governance_Note": note_val
                    })
                df_export = pd.DataFrame(export_rows)
                col_exp.download_button(
                    "📥 Export CSV",
                    df_export.to_csv(index=False).encode("utf-8-sig"),
                    "leakage_sentinel_governed_audit.csv",
                    "text/csv",
                    use_container_width=True
                )

            if not audit_results["exceptions"]:
                st.success("Zero discrepancies detected across billing and SLA logs.")
            else:
                for idx, exc in enumerate(audit_results["exceptions"], 1):
                    is_sla = "SLA" in exc["type"]
                    badge_class = "badge-amber" if is_sla else "badge-red"
                    raw_state = st.session_state["exception_states"].get(idx)
                    state = raw_state if isinstance(raw_state, dict) else {"stage": "NEW", "label": "🆕 Detected (Ready to Raise)", "note": ""}
                    stage = state.get("stage", "NEW")
                    display_label = state.get("label", "🆕 Detected")
                    note_html = f"<div style='font-size:0.78rem; color:#059669; margin-top:4px;'><b>Audit Trail:</b> {state['note']}</div>" if state.get("note") else ""

                    col_card, col_act = st.columns([3.5, 1.5])
                    with col_card:
                        st.markdown(f"""
                        <div class='alert-row'>
                            <div class='alert-top'>
                                <div>
                                    <span class='{badge_class}'>{exc['type']}</span>
                                    <span style='font-size:0.75rem; font-weight:600; color:#475569; margin-left:8px;'>{display_label}</span>
                                </div>
                                <span class='impact-tag'>${exc['impact']:,.2f} USD</span>
                            </div>
                            <div class='alert-resource'>{exc['resource']}</div>
                            <div class='alert-detail'>{exc['details']}</div>
                            {note_html}
                        </div>
                        """, unsafe_allow_html=True)

                    with col_act:
                        st.markdown("<div style='height:4px;'></div>", unsafe_allow_html=True)

                        # ALWAYS AVAILABLE TO ANY ROLE AT ANY STAGE: View Evidence
                        if st.button("🔍 View Evidence", key=f"ev_{idx}", use_container_width=True):
                            st.session_state["active_dialog"] = {"mode": "evidence", "idx": idx}
                            st.rerun()

                        # STAGE 1: NEW -> Strictly Finance-Analyst (Maker) raises alert
                        if stage == "NEW":
                            if is_analyst:
                                if st.button("📤 Raise for Approval", key=f"raise_{idx}", type="primary", use_container_width=True):
                                    run_id = st.session_state.get("current_run_id")
                                    st.session_state["exception_states"][idx] = {
                                        "stage": "PENDING_APPROVAL",
                                        "label": "⏳ Pending Finance-Admin Approval",
                                        "note": f"Raised by {user_email}"
                                    }
                                    update_audit_run_states(run_id, st.session_state["exception_states"])
                                    log_exception_decision(run_id, user_email, extracted_rules.client_name, extracted_rules.project_name, exc, "RAISED_FOR_APPROVAL", "Submitted by Analyst for Finance-Admin review")
                                    st.rerun()
                            else:
                                st.markdown("<div style='background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; padding:8px 10px; text-align:center; font-size:0.78rem; color:#475569; font-weight:500; margin-top:4px;'>🆕 Awaiting <b>Finance-Analyst</b> Action</div>", unsafe_allow_html=True)

                        # STAGE 2: PENDING_APPROVAL -> Separate Authorize & Waive buttons ONLY for Finance-Admin
                        elif stage == "PENDING_APPROVAL":
                            if is_finance_admin:
                                b_auth, b_wav = st.columns(2)
                                with b_auth:
                                    if st.button("✅ Authorize", key=f"auth_{idx}", type="primary", use_container_width=True):
                                        run_id = st.session_state.get("current_run_id")
                                        st.session_state["exception_states"][idx] = {
                                            "stage": "APPROVED",
                                            "label": "✅ Authorized (Ready for Analyst Action)",
                                            "note": f"Authorized by {user_email}"
                                        }
                                        update_audit_run_states(run_id, st.session_state["exception_states"])
                                        log_exception_decision(run_id, user_email, extracted_rules.client_name, extracted_rules.project_name, exc, "AUTHORIZED", "Authorized for Analyst mitigation")
                                        st.rerun()
                                with b_wav:
                                    if st.button("⚖️ Waive", key=f"wav_{idx}", use_container_width=True):
                                        st.session_state["active_dialog"] = {"mode": "waive", "idx": idx}
                                        st.rerun()
                            else:
                                st.markdown("<div style='background:#FFFBEB; border:1px solid #FDE68A; border-radius:8px; padding:8px 10px; text-align:center; font-size:0.78rem; color:#B45309; font-weight:500; margin-top:4px;'>⏳ Awaiting <b>Finance-Admin</b> Action</div>", unsafe_allow_html=True)

                        # STAGE 3: APPROVED -> Strictly Finance-Analyst (Maker) executes remediation
                        elif stage == "APPROVED":
                            if is_analyst:
                                exec_label = "🔒 Send IT Ticket" if is_sla else "🛠️ Mitigate"
                                if st.button(exec_label, key=f"exec_{idx}", type="primary", use_container_width=True):
                                    st.session_state["active_dialog"] = {"mode": "remediate", "idx": idx}
                                    st.rerun()
                            else:
                                st.markdown("<div style='background:#ECFDF5; border:1px solid #A7F3D0; border-radius:8px; padding:8px 10px; text-align:center; font-size:0.78rem; color:#047857; font-weight:500; margin-top:4px;'>✅ Authorized • Awaiting <b>Analyst</b> Action</div>", unsafe_allow_html=True)

                        # STAGE 4: MITIGATED or WAIVED -> Closed
                        elif stage == "MITIGATED":
                            st.markdown("<div style='background:#F0FDF4; border:1px solid #BBF7D0; border-radius:8px; padding:8px 10px; text-align:center; font-size:0.78rem; color:#15803D; font-weight:600; margin-top:4px;'>🏁 Closed (Remediated)</div>", unsafe_allow_html=True)
                        elif stage == "WAIVED":
                            st.markdown("<div style='background:#F1F5F9; border:1px solid #CBD5E1; border-radius:8px; padding:8px 10px; text-align:center; font-size:0.78rem; color:#475569; font-weight:600; margin-top:4px;'>⚖️ Closed (Waived)</div>", unsafe_allow_html=True)

        with tab2:
            if audit_results["exceptions"]:
                df_exc = pd.DataFrame(audit_results["exceptions"])
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        st.markdown("**Financial Impact by Exception Type (USD)**")
                        st.bar_chart(df_exc.groupby("type")["impact"].sum(), color="#10B981", height=260)
                with c2:
                    with st.container(border=True):
                        st.markdown("**Financial Impact by Resource (USD)**")
                        st.bar_chart(df_exc.groupby("resource")["impact"].sum(), color="#EF4444", height=260)
            else:
                st.info("No exceptions to visualize.")

        with tab3:
            st.markdown("##### Compiled Multi-Role Rate Card")
            rate_card_df = pd.DataFrame([r.model_dump() for r in extracted_rules.billing_rules])
            rate_card_df.columns = ["Contracted Role Title", "Max Hourly Rate (USD)", "Source Contract Clause"]
            st.dataframe(rate_card_df, use_container_width=True, hide_index=True)

            s1, s2 = st.columns(2)
            s1.metric("Access Revocation Grace Window", f"{extracted_rules.offboarding_slas.system_access_revocation_window_hours} Hours")
            s2.metric("Daily Non-Compliance Penalty", f"${extracted_rules.offboarding_slas.daily_non_compliance_penalty_amount:,.2f} / day")

            with st.expander("View Raw Validated JSON Schema"):
                st.json(json.loads(extracted_rules.model_dump_json()))

        with tab4:
            if st.session_state["df_roster"] is not None and st.session_state["df_invoice"] is not None:
                col_r, col_i = st.columns(2)
                col_r.markdown("##### HR & Access Roster")
                col_r.dataframe(st.session_state["df_roster"], use_container_width=True, hide_index=True)
                col_i.markdown("##### Billing Invoice Ledger")
                col_i.dataframe(st.session_state["df_invoice"], use_container_width=True, hide_index=True)
            else:
                st.info("🔒 Raw HR Roster and Invoice CSVs were purged after the initial audit per data-retention policy.")
            st.markdown("##### Parsed Contract Text / Audit Metadata")
            st.text_area("Extracted Document Content", st.session_state["contract_text"] or "", height=200, label_visibility="collapsed")

        # --- SINGLE DIALOG DISPATCHER ---
        dialog_req = st.session_state.get("active_dialog")
        if isinstance(dialog_req, dict):
            d_idx = dialog_req.get("idx")
            if d_idx and 1 <= d_idx <= len(audit_results["exceptions"]):
                target_exc = audit_results["exceptions"][d_idx - 1]
                mode = dialog_req.get("mode")
                if mode == "evidence":
                    show_evidence_modal(d_idx, target_exc)
                elif mode == "waive":
                    show_waive_modal(d_idx, target_exc, user_email, extracted_rules)
                elif mode == "remediate":
                    clean_exc_payload = {k: v for k, v in target_exc.items() if k in ["type", "resource", "role", "impact", "details"]}
                    notice_draft = get_cached_notice(extracted_rules.client_name, extracted_rules.project_name, json.dumps(clean_exc_payload), active_provider, active_api_key)
                    show_remediation_modal(d_idx, target_exc, user_email, extracted_rules, notice_draft)
