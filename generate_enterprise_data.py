import os
import pandas as pd

os.makedirs("data/enterprise", exist_ok=True)

# 1. Enterprise Multi-Section Contract & Rate Card
contract_text = """MASTER SERVICES AGREEMENT & STATEMENT OF WORK (SOW-2026-09)
Client: GlobalFinTech Solutions Corp.
Project: Project Titan-II (Core Cloud Banking Migration)
Effective Date: October 1, 2026

1. SCOPE OF SERVICES & AUTHORIZED PERSONNEL
1.1 Engagement Overview. Provider shall deliver cloud engineering, data architecture, cybersecurity, and QA assurance services for GlobalFinTech Solutions Corp. under Project Titan-II.
1.2 Authorized Roster Requirement. Only personnel explicitly listed and approved on the Client-countersigned Master HR & Access Roster are authorized to bill hours under this SOW. Any unapproved or shadow resources billed without prior written authorization shall be rejected in full (100% non-payable).

2. COMMERCIAL RATE CARD SCHEDULE
Under the approved Rate Card Schedule for Project Titan-II, resources shall be billed strictly up to the following maximum hourly caps (in USD):
- Principal Architect: $175.00 USD per hour
- Solutions Architect: $155.00 USD per hour
- Tech Lead: $140.00 USD per hour
- Senior DevOps Engineer: $130.00 USD per hour
- Senior Developer: $105.00 USD per hour
- Data Engineer: $100.00 USD per hour
- QA Automation Engineer: $85.00 USD per hour
- Junior Developer: $75.00 USD per hour

3. INVOICING & RATE COMPLIANCE
3.1 Monthly Billing. Provider shall submit itemized monthly invoices detailing Employee_ID, Name, Role, Hours_Billed, Billed_Hourly_Rate, and Total_Charged.
3.2 Rate Cap Enforcement. Any hourly rate exceeding the contracted ceiling for the employee's designated roster role constitutes an overcharge subject to immediate credit memo recovery.

4. INFORMATION SECURITY & OFFBOARDING SLA
4.1 Access Revocation Window. Upon termination, resignation, or roll-off of any Provider personnel from Project Titan-II, Provider must revoke all SSO credentials, VPN certificates, cloud IAM keys, and repository access within 24 hours of the recorded Offboard_Date.
4.2 Liquidated Damages for SLA Breach. Failure to deactivate system access within the 24-hour grace window shall incur a strict non-compliance penalty of $1,000.00 USD per calendar day for each day access remains active beyond the allowed grace period.
"""

with open("data/enterprise/enterprise_contract_sow.txt", "w", encoding="utf-8") as f:
    f.write(contract_text)

# 2. Master HR & Access Roster (55 Employees)
roles_catalog = [
    ("Principal Architect", 175.0),
    ("Solutions Architect", 155.0),
    ("Tech Lead", 140.0),
    ("Senior DevOps Engineer", 130.0),
    ("Senior Developer", 105.0),
    ("Data Engineer", 100.0),
    ("QA Automation Engineer", 85.0),
    ("Junior Developer", 75.0),
]

first_names = [
    "Aarav", "Sophia", "Liam", "Priya", "Noah", "Ananya", "Ethan", "Maya", "Lucas", "Diya",
    "Mason", "Neha", "Logan", "Rohan", "Olivia", "Ishaan", "Emma", "Kabir", "Ava", "Arjun",
    "Isabella", "Vikram", "Mia", "Aditya", "Charlotte", "Siddharth", "Amelia", "Karan", "Harper", "Dev",
    "Evelyn", "Nikhil", "Abigail", "Varun", "Emily", "Rahul", "Elizabeth", "Sanjay", "Sofia", "Manish",
    "Avery", "Deepak", "Ella", "Suresh", "Scarlett", "Pranav", "Grace", "Tarun", "Chloe", "Amit",
    "Victoria", "Rajesh", "Riley", "Gaurav", "Aria"
]
last_names = [
    "Sharma", "Chen", "Patel", "Williams", "Mehta", "Rodriguez", "Nair", "Kim", "Verma", "Johnson",
    "Iyer", "Davis", "Gupta", "Martinez", "Reddy", "Hernandez", "Joshi", "Lopez", "Malhotra", "Gonzalez",
    "Kapoor", "Wilson", "Menon", "Anderson", "Bose", "Thomas", "Kulkarni", "Taylor", "Rao", "Moore",
    "Desai", "Jackson", "Pillai", "Martin", "Sinha", "Lee", "Chatterjee", "Perez", "Bhat", "Thompson",
    "Shetty", "White", "Banerjee", "Harris", "Mishra", "Sanchez", "Das", "Clark", "Saxena", "Ramirez",
    "Tiwari", "Lewis", "Jain", "Robinson", "Agarwal"
]

roster_rows = []
for i in range(1, 56):
    emp_id = f"E{i:03d}"
    full_name = f"{first_names[i-1]} {last_names[i-1]}"
    role_title, _ = roles_catalog[(i - 1) % len(roles_catalog)]
    offboard_date = "Active"
    deact_date = "Active"

    # Compliant offboardings (revoked same day / within 24 hours)
    if i in [4, 14, 27]:
        offboard_date = "2026-11-10"
        deact_date = "2026-11-11"

    # 3 Security SLA Access Breaches ($1,000/day past 24-hr grace period)
    if i == 8:     # 5 days active -> 4 penalty days = $4,000
        offboard_date = "2026-11-05"
        deact_date = "2026-11-10"
    elif i == 19:  # 7 days active -> 6 penalty days = $6,000
        offboard_date = "2026-11-12"
        deact_date = "2026-11-19"
    elif i == 34:  # 4 days active -> 3 penalty days = $3,000
        offboard_date = "2026-11-20"
        deact_date = "2026-11-24"

    roster_rows.append({
        "Employee_ID": emp_id,
        "Name": full_name,
        "Role": role_title,
        "Offboard_Date": offboard_date,
        "Access_Deactivation_Date": deact_date,
    })

df_roster = pd.DataFrame(roster_rows)
df_roster.to_csv("data/enterprise/master_hr_roster.csv", index=False)

# 3. Invoice 1: November 2026 (52 Approved + 1 Unapproved Shadow Resource)
nov_rows = []
for idx, r in df_roster.iterrows():
    emp_id = r["Employee_ID"]
    role_title = r["Role"]
    cap_rate = dict(roles_catalog)[role_title]
    hours = 80.0 if r["Offboard_Date"] != "Active" else 160.0
    billed_rate = cap_rate

    # Inject 3 Rate Variances in November
    if emp_id == "E003":    # Tech Lead billed $165 instead of $140 (+$25 * 160 = $4,000)
        billed_rate = 165.0
    elif emp_id == "E015":  # QA Automation billed $110 instead of $85 (+$25 * 160 = $4,000)
        billed_rate = 110.0
    elif emp_id == "E028":  # Senior DevOps billed $155 instead of $130 (+$25 * 160 = $4,000)
        billed_rate = 155.0

    nov_rows.append({
        "Employee_ID": emp_id,
        "Name": r["Name"],
        "Role": role_title,
        "Hours_Billed": hours,
        "Billed_Hourly_Rate": billed_rate,
        "Total_Charged": round(hours * billed_rate, 2),
    })

# Unapproved Shadow Resource #1 ($14,000)
nov_rows.append({
    "Employee_ID": "E091",
    "Name": "Marcus Vance",
    "Role": "Tech Lead",
    "Hours_Billed": 100.0,
    "Billed_Hourly_Rate": 140.0,
    "Total_Charged": 14000.0,
})
pd.DataFrame(nov_rows).to_csv("data/enterprise/invoice_nov_2026.csv", index=False)

# 4. Invoice 2: December 2026 (Active roster + 1 Unapproved Shadow Resource)
dec_rows = []
for idx, r in df_roster.iterrows():
    if r["Offboard_Date"] != "Active":
        continue  # Offboarded in Nov
    emp_id = r["Employee_ID"]
    role_title = r["Role"]
    cap_rate = dict(roles_catalog)[role_title]
    hours = 160.0
    billed_rate = cap_rate

    # Inject 2 Rate Variances in December
    if emp_id == "E002":    # Solutions Architect billed $180 instead of $155 (+$25 * 160 = $4,000)
        billed_rate = 180.0
    elif emp_id == "E041":  # Principal Architect billed $195 instead of $175 (+$20 * 160 = $3,200)
        billed_rate = 195.0

    dec_rows.append({
        "Employee_ID": emp_id,
        "Name": r["Name"],
        "Role": role_title,
        "Hours_Billed": hours,
        "Billed_Hourly_Rate": billed_rate,
        "Total_Charged": round(hours * billed_rate, 2),
    })

# Unapproved Shadow Resource #2 ($6,800)
dec_rows.append({
    "Employee_ID": "E092",
    "Name": "Derek Sterling",
    "Role": "QA Automation Engineer",
    "Hours_Billed": 80.0,
    "Billed_Hourly_Rate": 85.0,
    "Total_Charged": 6800.0,
})
pd.DataFrame(dec_rows).to_csv("data/enterprise/invoice_dec_2026.csv", index=False)

print("Generated all 4 enterprise files inside data/enterprise/!")
