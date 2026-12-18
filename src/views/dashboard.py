import altair as alt
import pandas as pd
import streamlit as st
import json
from src.agents.advisor import generate_portfolio_briefing
from src.agents.extractor import ContractSchema
from src.engine.db import fetch_audit_history, load_audit_run_by_id
from src.views.workspace_components.ingestion import show_ingestion_modal
from src.engine.db import (
    fetch_audit_history,
    load_audit_run_by_id,
    update_audit_run_states,
    log_exception_decision,
)
from src.views.workspace_components.modals import show_evidence_modal, show_waive_modal

@st.cache_data(show_spinner=False)
def _get_cached_briefing(payload_json: str, provider: str, api_key: str) -> dict:
    return generate_portfolio_briefing(payload_json, provider=provider, api_key=api_key)

def render_dashboard_page(user_email: str, user_perms: dict):
    """Renders the cross-run Executive Portfolio Command Center with normalized Leakage Rate (%) drill-down."""
    hdr_l, hdr_ai, hdr_r = st.columns([2.4, 1.15, 1.25], vertical_alignment="bottom")
    with hdr_l:
        st.markdown("##### Executive Portfolio Command Center")
        st.caption(
            "Enterprise-wide visibility across all audited clients, billing cycles, SOWs, and open governed approvals."
        )

    history_rows = fetch_audit_history()
    if not history_rows:
        with st.container(border=True):
            st.info(
                "No audit runs recorded yet. Launch your first client audit to populate the Executive Command Center."
            )
            if st.button("Start / Load Audit", icon=":material/add_circle:", type="primary"):
                show_ingestion_modal(user_email, user_perms)
        return

    all_clients = sorted({str(r[4] or "Unknown Client") for r in history_rows})
    with hdr_r:
        selected_client = st.selectbox(
            "Filter by Client",
            options=["All Clients"] + all_clients,
            index=0,
            key="portfolio_client_filter",
        )
    
    with hdr_ai:
        trigger_briefing = st.button(
            "AI Executive Briefing",
            icon=":material/auto_awesome:",
            type="secondary",
            use_container_width=True,
            key="btn_gen_ai_briefing",
        )

    filtered_rows = (
        history_rows
        if selected_client == "All Clients"
        else [r for r in history_rows if str(r[4] or "Unknown Client") == selected_client]
    )

    total_spend_audited = 0.0
    total_identified = 0.0
    total_prevented = 0.0
    total_waived = 0.0
    total_pending_val = 0.0

    client_summary = {}
    project_rate_summary = {}
    employee_summary = {}
    category_summary = {}
    pending_items = []

    for r in filtered_rows:
        run_id = int(r[0])
        client_name = str(r[4] or "Unknown Client")
        billing_period = str(r[6] or "Current Cycle")
        loaded = load_audit_run_by_id(run_id)
        if not loaded:
            continue

        res = loaded.get("audit_results", {})
        states = loaded.get("exception_states", {})
        excs = res.get("exceptions", [])
        inv_lines = res.get("invoice_records", [])

        run_billed = float(res.get("total_billed", 0.0))
        run_identified = float(res.get("total_leakage", 0.0) + res.get("total_penalty", 0.0))
        total_spend_audited += run_billed
        total_identified += run_identified

        c_bucket = client_summary.setdefault(
            client_name,
            {"Client": client_name, "Audited Spend": 0.0, "Identified": 0.0, "Prevented": 0.0},
        )
        c_bucket["Audited Spend"] += run_billed
        c_bucket["Identified"] += run_identified

        rules_obj = ContractSchema.model_validate_json(loaded["rules_json"])

        # Track per-project billed spend from invoice lines for normalized Leakage %
        for line in inv_lines:
            p_key = str(line.get("Project") or r[5] or "General / MSA").strip()
            p_b = project_rate_summary.setdefault(p_key, {"Entity": p_key, "Spend": 0.0, "Exposure": 0.0})
            p_b["Spend"] += float(line.get("Total_Charged", 0.0))
        
        if selected_client != "All Clients":
            for line in inv_lines:
                emp_id = str(line.get("Employee_ID", "")).strip()
                emp_name = str(line.get("Name", "Unknown")).strip()
                base_emp = f"{emp_name} ({emp_id})" if emp_id else emp_name
                line_proj = str(line.get("Project") or r[5] or "General / MSA").strip()

                e_b = employee_summary.setdefault(
                    base_emp,
                    {
                        "BaseName": base_emp,
                        "Projects": set(),
                        "Total Billed": 0.0,
                        "Exception Exposure": 0.0,
                        "Exception Count": 0,
                        "ExceptionTypes": [],
                    },
                )
                e_b["Projects"].add(line_proj)
                e_b["Total Billed"] += float(line.get("Total_Charged", 0.0))

        for idx, exc in enumerate(excs, start=1):
            st_obj = states.get(idx) or states.get(str(idx)) or {}
            stage = st_obj.get("stage", "NEW") if isinstance(st_obj, dict) else "NEW"
            impact = float(exc.get("impact", 0.0))
            exc_type = exc.get("type", "Other")
            is_sla = "SLA" in exc_type
            proj_name = str(exc.get("project") or r[5] or "General / MSA").strip()

            category_summary[exc_type] = category_summary.get(exc_type, 0.0) + impact
            p_b = project_rate_summary.setdefault(proj_name, {"Entity": proj_name, "Spend": 0.0, "Exposure": 0.0})
            p_b["Exposure"] += impact

            if selected_client != "All Clients":
                res_label = str(exc.get("resource", "Unknown")).strip()
                e_b = employee_summary.setdefault(
                    res_label,
                    {
                        "BaseName": res_label,
                        "Projects": set(),
                        "Total Billed": 0.0,
                        "Exception Exposure": 0.0,
                        "Exception Count": 0,
                        "ExceptionTypes": [],
                    },
                )
                e_b["Projects"].add(proj_name)
                e_b["Exception Exposure"] += impact
                e_b["Exception Count"] += 1
                if exc_type not in e_b["ExceptionTypes"]:
                    e_b["ExceptionTypes"].append(exc_type)

            if stage == "MITIGATED":
                if not is_sla:
                    total_prevented += impact
                    c_bucket["Prevented"] += impact
            elif stage == "WAIVED":
                total_waived += impact
                total_prevented += impact
                c_bucket["Prevented"] += impact
            else:
                if stage == "PENDING_APPROVAL":
                    total_pending_val += impact
                    pending_items.append({
                        "run_id": run_id,
                        "exc_idx": idx,
                        "client": client_name,
                        "project": proj_name,
                        "cycle": billing_period,
                        "exc": exc,
                        "states": states,
                        "rules_obj": rules_obj,
                    })

    recovery_rate = (total_prevented / total_identified * 100.0) if total_identified > 0 else 100.0

    k1, k2, k3, k4 = st.columns(4, gap="medium")
    k1.metric(
        "Total Client Spend Audited",
        f"${total_spend_audited:,.2f}",
        delta=f"{len(filtered_rows)} Audit Cycle(s)",
        delta_color="off",
        border=True,
    )
    k2.metric(
        "Cumulative Leakage Identified",
        f"${total_identified:,.2f}",
        delta=f"{(total_identified / total_spend_audited * 100.0):.1f}% of spend" if total_spend_audited > 0 else "0.0%",
        delta_color="inverse",
        border=True,
    )
    k3.metric(
        "Hard-Dollar Leakage Prevented",
        f"${total_prevented:,.2f}",
        delta=f"{recovery_rate:.0f}% Recovery Rate",
        delta_color="normal",
        border=True,
    )
    with k4:
        role_name = str(user_perms.get("role_name", "")).strip()
        is_finance_admin = bool(user_perms.get("can_approve_disputes", False)) or role_name in ("Finance-Admin", "Admin")
        if is_finance_admin:
            st.markdown(
                f"""
                <a href="#pending-escalations-section" style="text-decoration: none; color: inherit; display: block;">
                    <div style="
                        background-color: #FFFFFF;
                        border: 1px solid #E5E7EB;
                        border-radius: 14px;
                        padding: 15px 18px;
                        box-shadow: 0 2px 8px rgba(17, 24, 39, 0.03);
                        transition: border-color 0.15s ease, box-shadow 0.15s ease;
                        cursor: pointer;
                    " onmouseover="this.style.borderColor='#477DC4'; this.style.boxShadow='0 4px 12px rgba(71,125,196,0.12)';"
                       onmouseout="this.style.borderColor='#E5E7EB'; this.style.boxShadow='0 2px 8px rgba(17,24,39,0.03)';">
                        <div style="font-size: 0.875rem; color: #31333F; margin-bottom: 4px; display: flex; justify-content: space-between; align-items: center;">
                            <span>Awaiting Admin Sign-Off</span>
                            <span style="font-size: 0.72rem; color: #477DC4; font-weight: 600;">Jump &darr;</span>
                        </div>
                        <div style="font-size: 1.75rem; font-weight: 600; color: #111827; line-height: 1.25; margin-bottom: 6px;">
                            ${total_pending_val:,.2f}
                        </div>
                        <div style="display: inline-block; background: rgba(151, 166, 195, 0.15); color: #31333F; font-size: 0.78rem; padding: 2px 8px; border-radius: 999px;">
                            {len(pending_items)} Pending Item(s)
                        </div>
                    </div>
                </a>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.metric(
                "Awaiting Admin Sign-Off",
                f"${total_pending_val:,.2f}",
                delta=f"{len(pending_items)} Pending Item(s)",
                delta_color="off",
                border=True,
            )

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    briefing_state_key = f"ai_briefing_{selected_client}"
    if trigger_briefing:
        active_provider = st.session_state.get("selected_provider", "AWS Bedrock")
        active_api_key = st.session_state.get("custom_api_key", "")
        zero_pii_payload = json.dumps(
            {
                "scope": selected_client,
                "audit_cycles_count": len(filtered_rows),
                "total_spend_audited_usd": round(total_spend_audited, 2),
                "cumulative_leakage_identified_usd": round(total_identified, 2),
                "leakage_rate_pct": round((total_identified / total_spend_audited * 100.0), 2) if total_spend_audited > 0 else 0.0,
                "hard_dollar_leakage_prevented_usd": round(total_prevented, 2),
                "recovery_rate_pct": round(recovery_rate, 1),
                "pending_admin_approval_usd": round(total_pending_val, 2),
                "category_breakdown_usd": {k: round(v, 2) for k, v in category_summary.items()},
                "project_breakdown": {
                    k: {"spend_usd": round(v["Spend"], 2), "exposure_usd": round(v["Exposure"], 2)}
                    for k, v in project_rate_summary.items()
                },
            },
            sort_keys=True,
        )
        with st.spinner(f"Synthesizing zero-PII executive briefing via {active_provider}..."):
            st.session_state[briefing_state_key] = _get_cached_briefing(
                zero_pii_payload, active_provider, active_api_key
            )

    if briefing_state_key in st.session_state:
        brief = st.session_state[briefing_state_key]
        with st.container(border=True):
            b_hdr_l, b_hdr_r = st.columns([3.8, 0.55], vertical_alignment="center")
            with b_hdr_l:
                st.markdown(
                    f"""
                    <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap;">
                        <span style="background: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; padding: 3px 10px; border-radius: 999px; font-size: 0.72rem; font-weight: 700; letter-spacing: 0.03em;">
                            AI EXECUTIVE BRIEFING &bull; {selected_client.upper()}
                        </span>
                        <span style="font-size: 0.78rem; color: #6B7280;">
                            Grounded in deterministic metrics &bull; Zero PII transmitted
                        </span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with b_hdr_r:
                if st.button("Close", icon=":material/close:", key=f"close_brief_{selected_client}", use_container_width=True):
                    st.session_state.pop(briefing_state_key, None)
                    st.rerun()

            # Clean summary callout banner (no escaped backslashes inside HTML)
            clean_summary = str(brief.get("cfo_summary", "")).replace(r"\$", "$")
            st.markdown(
                f"""
                <div style="
                    background: #F8FAFC;
                    border-left: 4px solid #477DC4;
                    border-radius: 8px;
                    padding: 12px 16px;
                    margin: 10px 0 16px 0;
                    font-size: 0.90rem;
                    color: #111827;
                    line-height: 1.6;
                ">
                    {clean_summary}
                </div>
                """,
                unsafe_allow_html=True,
            )

            # Format Root-Cause bullets onto separate clean lines
            raw_diag = str(brief.get("root_cause_diagnosis", "")).replace(r"\$", "$").strip()
            diag_parts = [p.strip("•- \n") for p in raw_diag.split("•") if p.strip("•- \n")]
            diag_html = "".join(
                f'<li style="margin-bottom: 8px; line-height: 1.55;">{part}</li>'
                for part in diag_parts
            )

            # Format Top 3 Actions as numbered badges (compact single-line HTML so Markdown never treats it as code)
            actions_list = brief.get("priority_actions", [])[:3]
            actions_html = "".join(
                f'<div style="display: flex; gap: 9px; align-items: flex-start; margin-bottom: 10px; line-height: 1.55;">'
                f'<span style="background: #EFF6FF; color: #1D4ED8; font-weight: 700; font-size: 0.72rem; min-width: 20px; height: 20px; border-radius: 999px; display: inline-flex; align-items: center; justify-content: center; margin-top: 2px; flex-shrink: 0;">{i}</span>'
                f'<span>{str(act).replace(r"\$", "$")}</span>'
                f'</div>'
                for i, act in enumerate(actions_list, start=1)
            )

            clean_leverage = str(brief.get("negotiation_leverage", "")).replace(r"\$", "$")

            # Single CSS Grid ensures all 3 cards match height identically across every screen width
            grid_html = (
                '<div style="display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; align-items: stretch;">'
                '<div style="background: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 10px; padding: 16px 18px; display: flex; flex-direction: column;">'
                '<div style="font-size: 0.85rem; font-weight: 700; color: #B45309; margin-bottom: 10px;">Root-Cause Diagnosis</div>'
                f'<ul style="margin: 0; padding-left: 16px; font-size: 0.82rem; color: #374151;">{diag_html}</ul>'
                '</div>'
                '<div style="background: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 10px; padding: 16px 18px; display: flex; flex-direction: column;">'
                '<div style="font-size: 0.85rem; font-weight: 700; color: #1D4ED8; margin-bottom: 10px;">Top 3 Recommended Actions</div>'
                f'<div style="font-size: 0.82rem; color: #374151;">{actions_html}</div>'
                '</div>'
                '<div style="background: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 10px; padding: 16px 18px; display: flex; flex-direction: column;">'
                '<div style="font-size: 0.85rem; font-weight: 700; color: #15803D; margin-bottom: 10px;">SOW Renewal &amp; QBR Leverage</div>'
                f'<div style="font-size: 0.82rem; color: #374151; line-height: 1.55;">{clean_leverage}</div>'
                '</div>'
                '</div>'
            )
            st.markdown(grid_html, unsafe_allow_html=True)
            st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

        st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    # --- MIDDLE ROW: FULL-WIDTH CLIENT LEAKAGE IDENTIFIED VS. PREVENTED ---
    with st.container(border=True):
        st.markdown("**Client Leakage Identified vs. Prevented ($ USD)**")
        st.caption("Total leakage & SLA exposure identified vs. hard-dollar leakage prevented by client")
        df_clients = pd.DataFrame(list(client_summary.values())).rename(
            columns={"Identified": "Leakage Identified", "Prevented": "Leakage Prevented"}
        )
        melted = df_clients.melt(
            id_vars=["Client"],
            value_vars=["Leakage Identified", "Leakage Prevented"],
            var_name="Metric",
            value_name="Amount",
        )
        dynamic_height = max(245, len(df_clients) * 58 + 70)
        client_chart = (
            alt.Chart(melted)
            .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, size=16)
            .encode(
                y=alt.Y("Client:N", sort="-x", title=None, axis=alt.Axis(labelLimit=240, labelPadding=10)),
                x=alt.X("Amount:Q", title="Amount ($ USD)", axis=alt.Axis(titlePadding=10)),
                yOffset="Metric:N",
                color=alt.Color(
                    "Metric:N",
                    scale=alt.Scale(
                        domain=["Leakage Identified", "Leakage Prevented"],
                        range=["#477DC4", "#76A779"],
                    ),
                    legend=alt.Legend(orient="top", title=None, padding=8),
                ),
                tooltip=[
                    alt.Tooltip("Client:N"),
                    alt.Tooltip("Metric:N"),
                    alt.Tooltip("Amount:Q", format="$,.2f"),
                ],
            )
            .properties(
                height=dynamic_height,
                padding={"left": 14, "right": 28, "top": 8, "bottom": 12},
            )
        )
        st.altair_chart(client_chart, use_container_width=True)

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    # --- LOWER ROW: CATEGORY DONUT + NORMALIZED LEAKAGE RATE (%) SCORECARD ---
    cat_col, rate_col = st.columns([1.35, 1.1], gap="large")

    with cat_col:
        with st.container(border=True):
            st.markdown("**Portfolio Leakage by Category**")
            st.caption("Distribution of all detected overcharges & SLA fines")
            df_cat = pd.DataFrame(
                [{"Category": k, "Impact": v, "Label": f"${v:,.0f}"} for k, v in category_summary.items() if v > 0]
            )
            if not df_cat.empty:
                base = alt.Chart(df_cat).encode(
                    theta=alt.Theta("Impact:Q", stack=True),
                    order=alt.Order("Category:N"),
                    color=alt.Color(
                        "Category:N",
                        scale=alt.Scale(range=["#477DC4", "#D97706", "#DC2626", "#76A779", "#6366F1"]),
                        legend=alt.Legend(orient="right", title=None, labelLimit=230, padding=10),
                    ),
                    tooltip=[
                        alt.Tooltip("Category:N", title="Exception Type"),
                        alt.Tooltip("Impact:Q", title="Exposure ($)", format="$,.2f"),
                    ],
                )
                arc = base.mark_arc(innerRadius=44, outerRadius=76, padAngle=0.03)
                txt = base.mark_text(radius=95, size=11, fontWeight="bold").encode(
                    text="Label:N",
                    color=alt.value("#111827"),
                )
                donut_chart = (arc + txt).properties(
                    height=245,
                    padding={"left": 18, "right": 18, "top": 12, "bottom": 12},
                )
                st.altair_chart(donut_chart, use_container_width=True)

    with rate_col:
        with st.container(border=True):
            is_all_clients = selected_client == "All Clients"
            chart_title = "Leakage Intensity by Client (% of Spend)" if is_all_clients else f"Leakage Intensity by Project — {selected_client}"
            chart_sub = "Normalized exposure ÷ billed spend (client comparison)" if is_all_clients else "Normalized exposure ÷ billed spend per SOW/project"
            st.markdown(f"**{chart_title}**")
            st.caption(chart_sub)

            rate_rows = []
            if is_all_clients:
                for c_name, c_data in client_summary.items():
                    spend = float(c_data["Audited Spend"])
                    exp = float(c_data["Identified"])
                    pct = (exp / spend * 100.0) if spend > 0 else 0.0
                    rate_rows.append({
                        "Entity": c_name,
                        "LeakagePct": round(pct, 1),
                        "Spend": spend,
                        "Exposure": exp,
                        "Label": f"{pct:.1f}%",
                    })
            else:
                for p_name, p_data in project_rate_summary.items():
                    spend = float(p_data["Spend"])
                    exp = float(p_data["Exposure"])
                    pct = (exp / spend * 100.0) if spend > 0 else 0.0
                    rate_rows.append({
                        "Entity": p_name,
                        "LeakagePct": round(pct, 1),
                        "Spend": spend,
                        "Exposure": exp,
                        "Label": f"{pct:.1f}%",
                    })

            df_rate = pd.DataFrame(rate_rows).sort_values("LeakagePct", ascending=False).head(6) if rate_rows else pd.DataFrame()
            if not df_rate.empty:
                r_bars = (
                    alt.Chart(df_rate)
                    .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, color="#D97706", size=22)
                    .encode(
                        y=alt.Y("Entity:N", sort="-x", title=None, axis=alt.Axis(labelLimit=150, labelPadding=8)),
                        x=alt.X("LeakagePct:Q", title="Leakage Rate (% of Billed Spend)", axis=alt.Axis(titlePadding=8)),
                        tooltip=[
                            alt.Tooltip("Entity:N", title="Client" if is_all_clients else "Project / SOW"),
                            alt.Tooltip("LeakagePct:Q", title="Leakage Rate (%)", format=".1f"),
                            alt.Tooltip("Exposure:Q", title="Total Exposure ($)", format="$,.2f"),
                            alt.Tooltip("Spend:Q", title="Billed Spend ($)", format="$,.2f"),
                        ],
                    )
                )
                r_labels = (
                    alt.Chart(df_rate)
                    .mark_text(align="left", dx=6, size=11, fontWeight="bold", color="#111827")
                    .encode(
                        y=alt.Y("Entity:N", sort="-x"),
                        x=alt.X("LeakagePct:Q"),
                        text="Label:N",
                    )
                )
                rate_chart = (r_bars + r_labels).properties(
                    height=245,
                    padding={"left": 10, "right": 44, "top": 12, "bottom": 12},
                )
                st.altair_chart(rate_chart, use_container_width=True)
            else:
                st.info("No spend or exposure records found for this selection.")

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    # --- CLIENT DRILL-DOWN: ALL EMPLOYEES BILLED SPEND VS. EXCEPTION EXPOSURE (WITH PROJECT) ---
    if selected_client != "All Clients" and employee_summary:
        with st.container(border=True):
            emp_rows = []
            all_emp_projects = set()
            for emp_data in employee_summary.values():
                projs_sorted = sorted(emp_data["Projects"]) if emp_data["Projects"] else ["General / MSA"]
                all_emp_projects.update(projs_sorted)
                proj_str = ", ".join(projs_sorted)
                exc_list_str = ", ".join(emp_data["ExceptionTypes"]) if emp_data["ExceptionTypes"] else "None (Compliant)"
                emp_rows.append({
                    "Employee": f"{emp_data['BaseName']}  •  {proj_str}",
                    "Resource": emp_data["BaseName"],
                    "Project": proj_str,
                    "ProjectsSet": emp_data["Projects"],
                    "Total Billed": emp_data["Total Billed"],
                    "Exception Exposure": emp_data["Exception Exposure"],
                    "Exception Count": emp_data["Exception Count"],
                    "ExceptionTypes": exc_list_str,
                })

            eh_l, eh_r = st.columns([3.0, 1.2], vertical_alignment="bottom")
            with eh_l:
                st.markdown(f"**Employee-Level Billed Spend vs. Exception Exposure — {selected_client}**")
                st.caption("All billed & flagged resources with assigned Project / SOW (sorted by exception exposure)")
            with eh_r:
                sel_emp_proj = st.selectbox(
                    "Filter by Project",
                    options=["All Projects"] + sorted(all_emp_projects),
                    index=0,
                    key=f"emp_proj_filter_{selected_client}",
                )

            if sel_emp_proj != "All Projects":
                emp_rows = [row for row in emp_rows if sel_emp_proj in row["ProjectsSet"]]

            df_emp = (
                pd.DataFrame(emp_rows)
                .drop(columns=["ProjectsSet"])
                .sort_values(by=["Exception Exposure", "Total Billed"], ascending=[False, False])
            )

            if not df_emp.empty:
                stacked_rows = []
                for _, er in df_emp.iterrows():
                    tot_b = float(er["Total Billed"])
                    exc_v = float(er["Exception Exposure"])
                    compliant_v = max(0.0, tot_b - exc_v)

                    if compliant_v > 0:
                        stacked_rows.append({
                            "Employee": er["Employee"],
                            "Resource": er["Resource"],
                            "Project": er["Project"],
                            "Segment": "Compliant / Valid Spend",
                            "Amount": compliant_v,
                            "TotalBilled": tot_b,
                            "TotalExposure": exc_v,
                            "ExceptionCount": er["Exception Count"],
                            "ExceptionTypes": er["ExceptionTypes"],
                            "Order": 1,
                        })
                    if exc_v > 0:
                        stacked_rows.append({
                            "Employee": er["Employee"],
                            "Resource": er["Resource"],
                            "Project": er["Project"],
                            "Segment": "Exception / Disputed Exposure",
                            "Amount": exc_v,
                            "TotalBilled": tot_b,
                            "TotalExposure": exc_v,
                            "ExceptionCount": er["Exception Count"],
                            "ExceptionTypes": er["ExceptionTypes"],
                            "Order": 2,
                        })

                df_stacked = pd.DataFrame(stacked_rows)
                emp_height = max(245, len(df_emp) * 32 + 65)

                emp_chart = (
                    alt.Chart(df_stacked)
                    .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, size=18)
                    .encode(
                        y=alt.Y(
                            "Employee:N",
                            sort=df_emp["Employee"].tolist(),
                            title=None,
                            axis=alt.Axis(labelLimit=280, labelPadding=10),
                        ),
                        x=alt.X("Amount:Q", stack="zero", title="Total Exposure & Spend ($ USD)", axis=alt.Axis(titlePadding=8)),
                        order=alt.Order("Order:Q", sort="ascending"),
                        color=alt.Color(
                            "Segment:N",
                            scale=alt.Scale(
                                domain=["Compliant / Valid Spend", "Exception / Disputed Exposure"],
                                range=["#76A779", "#DC2626"],
                            ),
                            legend=alt.Legend(orient="top", title=None, padding=8),
                        ),
                        tooltip=[
                            alt.Tooltip("Resource:N", title="Employee"),
                            alt.Tooltip("Project:N", title="Project / SOW"),
                            alt.Tooltip("ExceptionTypes:N", title="Findings"),
                            alt.Tooltip("Segment:N", title="Status"),
                            alt.Tooltip("Amount:Q", title="Segment Amount ($)", format="$,.2f"),
                            alt.Tooltip("TotalBilled:Q", title="Total Billed ($)", format="$,.2f"),
                            alt.Tooltip("TotalExposure:Q", title="Total Exception Exposure ($)", format="$,.2f"),
                            alt.Tooltip("ExceptionCount:Q", title="Flagged Exceptions"),
                        ],
                    )
                    .properties(
                        height=emp_height,
                        padding={"left": 14, "right": 26, "top": 8, "bottom": 12},
                    )
                )
                st.altair_chart(emp_chart, use_container_width=True)

        st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    # --- BOTTOM ROW: ACTIONABLE MAKER-CHECKER ESCALATIONS ---
    role_name = str(user_perms.get("role_name", "")).strip()
    is_finance_admin = bool(user_perms.get("can_approve_disputes", False)) or role_name in ("Finance-Admin", "Admin")
    can_waive = bool(user_perms.get("can_waive_exceptions", False)) or role_name in ("Finance-Admin", "Admin")

    if is_finance_admin:
        st.markdown('<div id="pending-escalations-section" style="scroll-margin-top: 24px;"></div>', unsafe_allow_html=True)
        with st.container(border=True):
            hdr_l, hdr_r = st.columns([3.2, 1.2], vertical_alignment="center")
            with hdr_l:
                st.markdown("**Exceptions Pending Finance-Admin Sign-Off**")
                st.caption("Inspect forensic evidence, authorize remediation, or waive exceptions directly from the command center.")
            with hdr_r:
                if st.button("New / Load Audit", icon=":material/add_circle:", type="primary", use_container_width=True):
                    show_ingestion_modal(user_email, user_perms)

            st.markdown("<hr style='border: none; border-top: 1px solid #E5E7EB; margin: 12px 0 16px 0;'>", unsafe_allow_html=True)

            if not pending_items:
                st.success("All escalated exceptions for this selection have been reviewed and dispositioned.")
            else:
                for item in pending_items:
                    r_id = item["run_id"]
                    e_idx = item["exc_idx"]
                    exc = item["exc"]
                    run_states = item["states"]
                    r_obj = item["rules_obj"]
                    is_sla = "SLA" in exc.get("type", "")

                    type_bg = "#FFFBEB" if is_sla else "#FEF2F2"
                    type_fg = "#B45309" if is_sla else "#B91C1C"
                    type_bd = "#FDE68A" if is_sla else "#FECACA"

                    with st.container(border=True):
                        st.markdown(
                            f"""
                            <div>
                                <div style="display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 6px;">
                                    <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                                        <span style="background: #F3F4F6; color: #374151; border: 1px solid #D1D5DB; padding: 2px 8px; border-radius: 6px; font-size: 0.71rem; font-weight: 700;">
                                            Run #{r_id} &bull; {item['client']}
                                        </span>
                                        <span style="font-size: 0.95rem; font-weight: 700; color: #111827;">{exc['resource']}</span>
                                        <span style="background: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; padding: 2px 9px; border-radius: 999px; font-size: 0.71rem; font-weight: 600;">
                                            {item['project']}
                                        </span>
                                        <span style="background: {type_bg}; color: {type_fg}; border: 1px solid {type_bd}; padding: 2px 10px; border-radius: 999px; font-size: 0.72rem; font-weight: 600;">
                                            {exc['type']}
                                        </span>
                                    </div>
                                    <div style="font-size: 1.02rem; font-weight: 700; color: #111827;">${float(exc['impact']):,.2f}</div>
                                </div>
                                <div style="font-size: 0.84rem; color: #4B5563; line-height: 1.5; margin-bottom: 8px;">
                                    {exc['details']}
                                </div>
                                <div style="font-size: 0.74rem; color: #6B7280; margin-bottom: 10px;">
                                    Billing Cycle: <strong>{item['cycle']}</strong>
                                </div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

                        b1, b2, b3, b4 = st.columns([1.05, 1.35, 1.15, 1.15])
                        if b1.button("View Evidence", icon=":material/visibility:", key=f"dash_ev_{r_id}_{e_idx}", use_container_width=True):
                            show_evidence_modal(exc)

                        if is_finance_admin:
                            if b2.button("Authorize Remediation", icon=":material/check_circle:", key=f"dash_app_{r_id}_{e_idx}", type="primary", use_container_width=True):
                                run_states[e_idx] = {
                                    "stage": "APPROVED",
                                    "label": "Authorized for Action",
                                    "note": f"Approved by {user_email}",
                                }
                                update_audit_run_states(r_id, run_states)
                                log_exception_decision(
                                    r_id,
                                    user_email,
                                    item["client"],
                                    item["project"],
                                    exc,
                                    "APPROVED",
                                    f"Authorized by {user_email} (Command Center)",
                                )
                                if st.session_state.get("current_run_id") == r_id:
                                    st.session_state["exception_states"] = run_states
                                st.rerun()

                            if can_waive and b3.button("Waive Exception", icon=":material/gavel:", key=f"dash_waive_{r_id}_{e_idx}", use_container_width=True):
                                st.session_state["current_run_id"] = r_id
                                st.session_state["exception_states"] = run_states
                                show_waive_modal(e_idx, exc, user_email, r_obj)

                    st.markdown("<div style='height: 6px;'></div>", unsafe_allow_html=True)
