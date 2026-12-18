import sqlite3
import os
import json
from datetime import datetime

DB_PATH = "data/audit_history.db"

ROLE_PRESETS = {
    "Admin": {
        "can_approve_disputes": 1,
        "can_waive_exceptions": 1,
        "can_remediate_it": 1,
        "can_override_policy": 1,
        "can_manage_users": 1,
        "can_configure_ai": 1,
    },
    "Finance-Admin": {
        "can_approve_disputes": 1,
        "can_waive_exceptions": 1,
        "can_remediate_it": 1,
        "can_override_policy": 1,
        "can_manage_users": 0,
        "can_configure_ai": 0,
    },
    "Finance-Analyst": {
        "can_approve_disputes": 0,
        "can_waive_exceptions": 0,
        "can_remediate_it": 1,
        "can_override_policy": 0,
        "can_manage_users": 0,
        "can_configure_ai": 0,
    }
}

def init_db():
    os.makedirs("data", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            email TEXT PRIMARY KEY,
            role_name TEXT NOT NULL,
            can_approve_disputes INTEGER DEFAULT 0,
            can_waive_exceptions INTEGER DEFAULT 0,
            can_remediate_it INTEGER DEFAULT 0,
            can_override_policy INTEGER DEFAULT 0,
            can_manage_users INTEGER DEFAULT 0,
            can_configure_ai INTEGER DEFAULT 0,
            created_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            auditor_email TEXT,
            provider TEXT,
            client_name TEXT,
            project_name TEXT,
            billing_period TEXT,
            total_invoice_value REAL,
            total_leakage REAL,
            total_penalty REAL,
            total_mitigated REAL,
            exceptions_count INTEGER,
            rules_json TEXT,
            exceptions_json TEXT,
            states_json TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_invoice_lines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            invoice_id TEXT,
            project_name TEXT,
            employee_id TEXT,
            name TEXT,
            role TEXT,
            hours_billed REAL,
            billed_hourly_rate REAL,
            total_charged REAL,
            source_invoice TEXT,
            FOREIGN KEY (run_id) REFERENCES audit_runs(id) ON DELETE CASCADE
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS exception_decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER,
            timestamp TEXT,
            reviewer_email TEXT,
            client_name TEXT,
            project_name TEXT,
            resource TEXT,
            exception_type TEXT,
            financial_impact REAL,
            decision TEXT,
            justification TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS system_settings (
            setting_key TEXT PRIMARY KEY,
            setting_value TEXT
        )
    """)

    # Seed default users if table is empty
    cur = conn.execute("SELECT COUNT(*) FROM users")
    if cur.fetchone()[0] == 0:
        bootstrap_admin = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "admin@sentinel-demo.com").strip().lower()
        seed_users = [
            (bootstrap_admin, "Admin"),
            ("bhawnanov17@gmail.com", "Finance-Admin"),
            ("lg3877482@gmail.com", "Finance-Analyst"),
        ]
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for email, role in seed_users:
            perms = ROLE_PRESETS[role]
            conn.execute(
                """
                INSERT INTO users (
                    email, role_name, can_approve_disputes, can_waive_exceptions,
                    can_remediate_it, can_override_policy, can_manage_users, can_configure_ai, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    email.strip().lower(),
                    role,
                    perms["can_approve_disputes"],
                    perms["can_waive_exceptions"],
                    perms["can_remediate_it"],
                    perms["can_override_policy"],
                    perms["can_manage_users"],
                    perms["can_configure_ai"],
                    now_str
                )
            )

    # Seed default settings if absent
    default_settings = {
        "default_provider": "AWS Bedrock",
        "sso_provider_mode": "Both",
        "it_helpdesk_email": os.environ.get("IT_HELPDESK_EMAIL", "it-security-desk@company.com"),
        "auto_remediate_sla": "True",
        "auto_remediate_rate_cap": "0.0",
    }
    for k, v in default_settings.items():
        conn.execute(
            "INSERT OR IGNORE INTO system_settings (setting_key, setting_value) VALUES (?, ?)",
            (k, str(v)),
        )

    conn.commit()
    conn.close()

def get_user_permissions(email: str) -> dict | None:
    if not email:
        return None
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        """
        SELECT email, role_name, can_approve_disputes, can_waive_exceptions,
               can_remediate_it, can_override_policy, can_manage_users, can_configure_ai
        FROM users WHERE email = ?
        """,
        (email.strip().lower(),)
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    return {
        "email": row[0],
        "role_name": row[1],
        "can_approve_disputes": bool(row[2]),
        "can_waive_exceptions": bool(row[3]),
        "can_remediate_it": bool(row[4]),
        "can_override_policy": bool(row[5]),
        "can_manage_users": bool(row[6]),
        "can_configure_ai": bool(row[7]),
    }

def fetch_all_users() -> list:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        """
        SELECT email, role_name, can_approve_disputes, can_waive_exceptions,
               can_remediate_it, can_override_policy, can_manage_users, can_configure_ai
        FROM users ORDER BY created_at ASC
        """
    )
    rows = cur.fetchall()
    conn.close()
    return rows

def upsert_user(email: str, role_name: str):
    init_db()
    perms = ROLE_PRESETS.get(role_name, ROLE_PRESETS["Finance-Analyst"])
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        INSERT INTO users (
            email, role_name, can_approve_disputes, can_waive_exceptions,
            can_remediate_it, can_override_policy, can_manage_users, can_configure_ai, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(email) DO UPDATE SET
            role_name=excluded.role_name,
            can_approve_disputes=excluded.can_approve_disputes,
            can_waive_exceptions=excluded.can_waive_exceptions,
            can_remediate_it=excluded.can_remediate_it,
            can_override_policy=excluded.can_override_policy,
            can_manage_users=excluded.can_manage_users,
            can_configure_ai=excluded.can_configure_ai
        """,
        (
            email.strip().lower(), role_name,
            perms["can_approve_disputes"], perms["can_waive_exceptions"],
            perms["can_remediate_it"], perms["can_override_policy"],
            perms["can_manage_users"], perms["can_configure_ai"],
            datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        )
    )
    conn.commit()
    conn.close()

def delete_user(email: str):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM users WHERE email = ?", (email.strip().lower(),))
    conn.commit()
    conn.close()

def get_setting(key: str, default: str = "") -> str:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("SELECT setting_value FROM system_settings WHERE setting_key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row and row[0] is not None else default

def set_setting(key: str, value: str):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        INSERT INTO system_settings (setting_key, setting_value)
        VALUES (?, ?)
        ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value
        """,
        (key, str(value))
    )
    conn.commit()
    conn.close()
def log_audit_run(auditor_email: str, provider: str, rules_obj, results: dict, billing_period: str = "Current Cycle") -> int:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    exceptions = results.get("exceptions", [])
    initial_states = {}
    for idx, exc in enumerate(exceptions, start=1):
        if "auto_state" in exc and isinstance(exc["auto_state"], dict):
            initial_states[str(idx)] = exc["auto_state"]
        else:
            initial_states[str(idx)] = {
                "stage": "NEW",
                "label": "Detected",
                "note": "Awaiting analyst review",
            }

    cur = conn.execute(
        """
        INSERT INTO audit_runs 
        (timestamp, auditor_email, provider, client_name, project_name, billing_period, total_invoice_value, total_leakage, total_penalty, total_mitigated, exceptions_count, rules_json, exceptions_json, states_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            auditor_email,
            provider,
            rules_obj.client_name,
            rules_obj.project_name,
            billing_period,
            float(results.get("total_billed", 0.0)),
            float(results.get("total_leakage", 0.0)),
            float(results.get("total_penalty", 0.0)),
            float(results.get("total_risk_mitigated", 0.0)),
            len(exceptions),
            rules_obj.model_dump_json(),
            json.dumps(exceptions),
            json.dumps(initial_states),
        )
    )
    run_id = cur.lastrowid
    conn.commit()
    conn.close()
    return run_id

def save_audit_invoice_lines(run_id: int, df_invoice):
    if df_invoice is None or df_invoice.empty:
        return
    init_db()
    conn = sqlite3.connect(DB_PATH)
    rows = []
    for idx, (_, row) in enumerate(df_invoice.iterrows(), start=1):
        rows.append((
            run_id,
            str(row.get("Invoice_ID", row.get("Invoice_Number", f"INV-{idx:03d}"))).strip(),
            str(row.get("Project", "General / MSA")).strip() or "General / MSA",
            str(row.get("Employee_ID", "")).strip(),
            str(row.get("Name", "")).strip(),
            str(row.get("Role", "")).strip(),
            float(row.get("Hours_Billed", 0.0)),
            float(row.get("Billed_Hourly_Rate", 0.0)),
            float(row.get("Total_Charged", 0.0)),
            str(row.get("Source_Invoice", "invoice.csv")).strip(),
        ))
    conn.executemany(
        """
        INSERT INTO audit_invoice_lines
        (run_id, invoice_id, project_name, employee_id, name, role, hours_billed, billed_hourly_rate, total_charged, source_invoice)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows
    )
    conn.commit()
    conn.close()

def fetch_audit_invoice_lines(run_id: int) -> list[dict]:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        """
        SELECT invoice_id, project_name, employee_id, name, role, hours_billed, billed_hourly_rate, total_charged, source_invoice
        FROM audit_invoice_lines
        WHERE run_id = ?
        ORDER BY id ASC
        """,
        (run_id,)
    )
    rows = cur.fetchall()
    conn.close()
    return [
        {
            "Invoice_ID": r[0] or f"INV-{idx:03d}",
            "Project": r[1] or "General / MSA",
            "Employee_ID": r[2],
            "Name": r[3],
            "Role": r[4],
            "Hours_Billed": r[5],
            "Billed_Hourly_Rate": r[6],
            "Total_Charged": r[7],
            "Source_Invoice": r[8],
        }
        for idx, r in enumerate(rows, start=1)
    ]

def fetch_audit_history() -> list:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        """
        SELECT id, timestamp, auditor_email, provider, client_name, project_name,
               billing_period, total_invoice_value, total_leakage, total_penalty, total_mitigated, exceptions_count
        FROM audit_runs
        ORDER BY id DESC
        """
    )
    rows = cur.fetchall()
    conn.close()
    return rows

def load_audit_run_by_id(run_id: int) -> dict | None:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        """
        SELECT id, timestamp, auditor_email, provider, billing_period, total_invoice_value,
               total_leakage, total_penalty, total_mitigated, rules_json, exceptions_json, states_json
        FROM audit_runs WHERE id = ?
        """,
        (run_id,)
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    raw_states = json.loads(row[11] or "{}")
    restored_states = {int(k): v for k, v in raw_states.items()}

    invoice_lines = fetch_audit_invoice_lines(run_id)
    total_billed = float(row[5]) if row[5] else sum(float(item.get("Total_Charged", 0.0)) for item in invoice_lines)

    return {
        "id": row[0],
        "timestamp": row[1],
        "auditor_email": row[2],
        "provider": row[3],
        "billing_period": row[4] or "Current Cycle",
        "audit_results": {
            "total_billed": total_billed,
            "total_leakage": row[6],
            "total_penalty": row[7],
            "total_risk_mitigated": row[8],
            "invoice_line_count": len(invoice_lines),
            "invoice_records": invoice_lines,
            "exceptions": json.loads(row[10] or "[]")
        },
        "rules_json": row[9],
        "exception_states": restored_states
    }

def update_audit_run_states(run_id: int, exception_states: dict, total_mitigated: float = None):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    serializable_states = {str(k): v for k, v in exception_states.items()}
    if total_mitigated is not None:
        conn.execute(
            "UPDATE audit_runs SET states_json = ?, total_mitigated = ? WHERE id = ?",
            (json.dumps(serializable_states), float(total_mitigated), run_id)
        )
    else:
        conn.execute(
            "UPDATE audit_runs SET states_json = ? WHERE id = ?",
            (json.dumps(serializable_states), run_id)
        )
    conn.commit()
    conn.close()

def log_exception_decision(run_id: int, reviewer_email: str, client_name: str, project_name: str, exc: dict, decision: str, justification: str):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        INSERT INTO exception_decisions
        (run_id, timestamp, reviewer_email, client_name, project_name, resource, exception_type, financial_impact, decision, justification)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            reviewer_email,
            client_name,
            exc.get("project") or project_name,
            exc.get("resource", ""),
            exc.get("type", ""),
            float(exc.get("impact", 0.0)),
            decision,
            justification,
        )
    )
    conn.commit()
    conn.close()

def fetch_decision_history() -> list:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        """
        SELECT id, run_id, timestamp, reviewer_email, client_name, project_name,
               resource, exception_type, financial_impact, decision, justification
        FROM exception_decisions
        ORDER BY id DESC
        """
    )
    rows = cur.fetchall()
    conn.close()
    return rows

def clear_audit_history():
    init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM audit_invoice_lines")
    conn.execute("DELETE FROM exception_decisions")
    conn.execute("DELETE FROM audit_runs")
    conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('audit_runs', 'audit_invoice_lines', 'exception_decisions')")
    conn.commit()
    conn.close()

def fetch_run_states(run_id: int) -> dict | None:
    """Fetches the latest Maker-Checker exception_states from SQLite for real-time multi-user sync."""
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("SELECT states_json FROM audit_runs WHERE id = ?", (run_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    raw_states = json.loads(row[0] or "{}")
    return {int(k): v for k, v in raw_states.items()}
