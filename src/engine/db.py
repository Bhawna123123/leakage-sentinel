import sqlite3
import os
import json
from datetime import datetime

DB_PATH = "data/audit_history.db"

ROLE_PRESETS = {
    "Admin": {
        "can_approve_disputes": 0,
        "can_waive_exceptions": 0,
        "can_remediate_it": 0,
        "can_manage_users": 1,
        "can_configure_ai": 1,
    },
    "Finance-Admin": {
        "can_approve_disputes": 1,
        "can_waive_exceptions": 1,
        "can_remediate_it": 1,
        "can_manage_users": 0,
        "can_configure_ai": 0,
    },
    "Finance-Analyst": {
        "can_approve_disputes": 0,
        "can_waive_exceptions": 0,
        "can_remediate_it": 0,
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

    # Bootstrap Env Seeding: seed ONLY the single initial Admin user if table is empty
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
                INSERT INTO users (email, role_name, can_approve_disputes, can_waive_exceptions, can_remediate_it, can_manage_users, can_configure_ai, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    email.strip().lower(),
                    role,
                    perms["can_approve_disputes"],
                    perms["can_waive_exceptions"],
                    perms["can_remediate_it"],
                    perms["can_manage_users"],
                    perms["can_configure_ai"],
                    now_str
                )
            )
    conn.commit()
    conn.close()
    # cur = conn.execute("SELECT COUNT(*) FROM users")
    # if cur.fetchone()[0] == 0:
    #     bootstrap_admin = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "admin@sentinel-demo.com").strip().lower()
    #     perms = ROLE_PRESETS["Admin"]
    #     conn.execute(
    #         """
    #         INSERT INTO users (email, role_name, can_approve_disputes, can_waive_exceptions, can_remediate_it, can_manage_users, can_configure_ai, created_at)
    #         VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    #         """,
    #         (
    #             bootstrap_admin, "Admin",
    #             perms["can_approve_disputes"], perms["can_waive_exceptions"],
    #             perms["can_remediate_it"], perms["can_manage_users"],
    #             perms["can_configure_ai"], datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    #         )
    #     )
    # conn.commit()
    # conn.close()

def get_user_permissions(email: str) -> dict | None:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        "SELECT email, role_name, can_approve_disputes, can_waive_exceptions, can_remediate_it, can_manage_users, can_configure_ai FROM users WHERE email = ?",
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
        "can_manage_users": bool(row[5]),
        "can_configure_ai": bool(row[6]),
    }

def fetch_all_users() -> list:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("SELECT email, role_name, can_approve_disputes, can_waive_exceptions, can_remediate_it, can_manage_users, can_configure_ai FROM users ORDER BY created_at ASC")
    rows = cur.fetchall()
    conn.close()
    return rows

def upsert_user(email: str, role_name: str):
    init_db()
    perms = ROLE_PRESETS.get(role_name, ROLE_PRESETS["Finance-Analyst"])
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        INSERT INTO users (email, role_name, can_approve_disputes, can_waive_exceptions, can_remediate_it, can_manage_users, can_configure_ai, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(email) DO UPDATE SET
            role_name=excluded.role_name,
            can_approve_disputes=excluded.can_approve_disputes,
            can_waive_exceptions=excluded.can_waive_exceptions,
            can_remediate_it=excluded.can_remediate_it,
            can_manage_users=excluded.can_manage_users,
            can_configure_ai=excluded.can_configure_ai
        """,
        (
            email.strip().lower(), role_name,
            perms["can_approve_disputes"], perms["can_waive_exceptions"],
            perms["can_remediate_it"], perms["can_manage_users"],
            perms["can_configure_ai"], datetime.now().strftime("%Y-%m-%d %H:%M:%S")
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

def log_audit_run(auditor_email: str, provider: str, rules_obj, results: dict) -> int:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        """
        INSERT INTO audit_runs 
        (timestamp, auditor_email, provider, client_name, project_name, total_leakage, total_penalty, total_mitigated, exceptions_count, rules_json, exceptions_json, states_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            auditor_email,
            provider,
            rules_obj.client_name,
            rules_obj.project_name,
            results["total_leakage"],
            results["total_penalty"],
            results["total_risk_mitigated"],
            len(results["exceptions"]),
            rules_obj.model_dump_json(),
            json.dumps(results["exceptions"]),
            json.dumps({})
        )
    )
    run_id = cur.lastrowid
    conn.commit()
    conn.close()
    return run_id

def update_audit_run_states(run_id: int, states_dict: dict):
    if not run_id:
        return
    init_db()
    # Convert integer keys to strings for clean JSON serialization
    serializable = {str(k): v for k, v in states_dict.items()}
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE audit_runs SET states_json = ? WHERE id = ?", (json.dumps(serializable), run_id))
    conn.commit()
    conn.close()

def load_audit_run_by_id(run_id: int) -> dict | None:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        "SELECT id, timestamp, auditor_email, provider, total_leakage, total_penalty, total_mitigated, rules_json, exceptions_json, states_json FROM audit_runs WHERE id = ?",
        (run_id,)
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    raw_states = json.loads(row[9] or "{}")
    # Restore integer keys for exception indexing
    restored_states = {int(k): v for k, v in raw_states.items()}
    return {
        "id": row[0],
        "timestamp": row[1],
        "auditor_email": row[2],
        "provider": row[3],
        "audit_results": {
            "total_leakage": row[4],
            "total_penalty": row[5],
            "total_risk_mitigated": row[6],
            "exceptions": json.loads(row[8] or "[]")
        },
        "rules_json": row[7],
        "exception_states": restored_states
    }

def log_exception_decision(run_id: int | None, reviewer_email: str, client_name: str, project_name: str, exc: dict, decision: str, justification: str = ""):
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
            reviewer_email, client_name, project_name,
            exc["resource"], exc["type"], exc["impact"],
            decision, justification
        )
    )
    conn.commit()
    conn.close()

def fetch_decision_history():
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("SELECT run_id, timestamp, reviewer_email, client_name, project_name, resource, exception_type, financial_impact, decision, justification FROM exception_decisions ORDER BY id DESC")
    rows = cur.fetchall()
    conn.close()
    return rows

def fetch_audit_history():
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("SELECT id, timestamp, auditor_email, provider, client_name, project_name, total_leakage, total_penalty, total_mitigated, exceptions_count FROM audit_runs ORDER BY id DESC")
    rows = cur.fetchall()
    conn.close()
    return rows

def get_setting(key: str, default: str = "") -> str:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("SELECT setting_value FROM system_settings WHERE setting_key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row and row[0] else default

def set_setting(key: str, value: str):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        INSERT INTO system_settings (setting_key, setting_value)
        VALUES (?, ?)
        ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value
        """,
        (key, value.strip())
    )
    conn.commit()
    conn.close()

def reset_audit_database():
    """Clears all audit runs and governance decisions while preserving seeded users and system settings."""
    init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM audit_runs")
    conn.execute("DELETE FROM exception_decisions")
    conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('audit_runs', 'exception_decisions')")
    conn.commit()
    conn.close()
