import os
import pandas as pd

os.makedirs("data/demo_clients/client1_apex", exist_ok=True)
os.makedirs("data/demo_clients/client2_meridian", exist_ok=True)

# ==============================================================================
# CLIENT 1: APEX GLOBAL BANKING CORP (20 Employees | 2 SOWs | Nov & Dec 2026)
# ==============================================================================
with open("data/demo_clients/client1_apex/apex_sow1_core_banking.txt", "w", encoding="utf-8") as f:
    f.write("""MASTER SERVICES AGREEMENT & STATEMENT OF WORK #1
Client Name: Apex Global Banking Corp
Project Name: Core Banking Modernization

1. COMMERCIAL BILLING RATES (CORE BANKING MODERNIZATION)
Vendor shall invoice monthly in arrears strictly within the authorized billing cycle using the following capped hourly rates:
- Principal Architect: $165.00 per hour
- Tech Lead: $145.00 per hour
- Senior Java Developer: $115.00 per hour
- QA Automation Engineer: $85.00 per hour

2. OFFBOARDING & IAM ACCESS REVOCATION SLA
Upon resource offboarding or roll-off from Core Banking Modernization, Vendor must revoke all corporate SSO, VPN, and repository keys within 24 hours. Delays beyond 24 hours incur a daily non-compliance SLA penalty of $1,000.00 USD per day until access is terminated.
""")

with open("data/demo_clients/client1_apex/apex_sow2_wealth_portal.txt", "w", encoding="utf-8") as f:
    f.write("""STATEMENT OF WORK #2 & COMMERCIAL ADDENDUM
Client Name: Apex Global Banking Corp
Project Name: Digital Wealth Portal

1. COMMERCIAL BILLING RATES (DIGITAL WEALTH PORTAL)
For frontend, cloud, and data engineering services under Digital Wealth Portal, the following capped hourly rates apply:
- Cloud Solutions Architect: $160.00 per hour
- Senior React Developer: $110.00 per hour
- Data Engineer: $120.00 per hour
- Business Analyst: $95.00 per hour

2. OFFBOARDING & IAM ACCESS REVOCATION SLA (DIGITAL WEALTH PORTAL)
All credentials for offboarded Digital Wealth Portal personnel must be deactivated within 48 hours of offboarding. Non-compliance triggers a contractual service-credit fine of $500.00 USD per day.
""")

apex_roster = [
    ("APX-101", "Aarav Sharma", "Core Banking Modernization", "Principal Architect", "Active", "", ""),
    ("APX-102", "Neha Kulkarni", "Core Banking Modernization", "Tech Lead", "Active", "", ""),
    ("APX-103", "Rohan Deshmukh", "Core Banking Modernization", "Senior Java Developer", "Active", "", ""),
    ("APX-104", "Priya Nair", "Core Banking Modernization", "Senior Java Developer", "Active", "", ""),
    ("APX-105", "Vikram Malhotra", "Core Banking Modernization", "Senior Java Developer", "Active", "", ""),
    ("APX-106", "Sneha Iyer", "Core Banking Modernization", "Senior Java Developer", "Offboarded", "2026-12-08", "2026-12-13"),
    ("APX-107", "Karthik Subramanian", "Core Banking Modernization", "QA Automation Engineer", "Active", "", ""),
    ("APX-108", "Divya Menon", "Core Banking Modernization", "QA Automation Engineer", "Active", "", ""),
    ("APX-109", "Siddharth Verma", "Core Banking Modernization", "Tech Lead", "Active", "", ""),
    ("APX-110", "Ananya Chatterjee", "Core Banking Modernization", "QA Automation Engineer", "Active", "", ""),
    ("APX-201", "Rajeshwari Pillai", "Digital Wealth Portal", "Cloud Solutions Architect", "Active", "", ""),
    ("APX-202", "Manish Tiwari", "Digital Wealth Portal", "Senior React Developer", "Active", "", ""),
    ("APX-203", "Pooja Hegde", "Digital Wealth Portal", "Senior React Developer", "Active", "", ""),
    ("APX-204", "Arjun Reddy", "Digital Wealth Portal", "Senior React Developer", "Active", "", ""),
    ("APX-205", "Meera Krishnan", "Digital Wealth Portal", "Data Engineer", "Active", "", ""),
    ("APX-206", "Nikhil Joshi", "Digital Wealth Portal", "Data Engineer", "Offboarded", "2026-12-15", "2026-12-16"),
    ("APX-207", "Kavita Bansal", "Digital Wealth Portal", "Business Analyst", "Active", "", ""),
    ("APX-208", "Suresh Nambiar", "Digital Wealth Portal", "Business Analyst", "Active", "", ""),
    ("APX-209", "Tanvi Gokhale", "Digital Wealth Portal", "Senior React Developer", "Active", "", ""),
    ("APX-210", "Deepak Choudhary", "Digital Wealth Portal", "Data Engineer", "Active", "", ""),
]
pd.DataFrame(
    apex_roster,
    columns=["Employee_ID", "Name", "Project", "Role", "Status", "Offboard_Date", "Access_Revoked_Date"],
).to_csv("data/demo_clients/client1_apex/apex_roster.csv", index=False)

rate_map_c1 = {
    "Principal Architect": 165.0,
    "Tech Lead": 145.0,
    "Senior Java Developer": 115.0,
    "QA Automation Engineer": 85.0,
    "Cloud Solutions Architect": 160.0,
    "Senior React Developer": 110.0,
    "Data Engineer": 120.0,
    "Business Analyst": 95.0,
}

# November 2026 Invoice (20 rows — 1 Rate Variance exception = 5%)
apex_nov = []
for i, (eid, name, proj, role, _, _, _) in enumerate(apex_roster, start=1):
    rate = rate_map_c1[role]
    hrs = 160
    if eid == "APX-103":
        rate = 130.0
    apex_nov.append((f"APX-NOV-{i:03d}", proj, eid, name, role, "2026-11-01", "2026-11-30", hrs, rate, round(hrs * rate, 2)))

pd.DataFrame(
    apex_nov,
    columns=["Invoice_ID", "Project", "Employee_ID", "Name", "Role", "Billing_Start_Date", "Billing_End_Date", "Hours_Billed", "Billed_Hourly_Rate", "Total_Charged"],
).to_csv("data/demo_clients/client1_apex/apex_invoice_nov_2026.csv", index=False)

# December 2026 Invoice (20 rows — 2 Billing Exceptions + 1 Roster SLA Breach = 3 exceptions in Dec; 4 across 40 lines = 10%)
apex_dec = []
for i, (eid, name, proj, role, _, _, _) in enumerate(apex_roster, start=1):
    rate = rate_map_c1[role]
    hrs = 160
    b_start, b_end = "2026-12-01", "2026-12-31"
    if eid == "APX-106":
        hrs = 48
        b_end = "2026-12-08"
    elif eid == "APX-206":
        hrs = 160
    elif eid == "APX-202":
        rate = 125.0
    apex_dec.append((f"APX-DEC-{i:03d}", proj, eid, name, role, b_start, b_end, hrs, rate, round(hrs * rate, 2)))

pd.DataFrame(
    apex_dec,
    columns=["Invoice_ID", "Project", "Employee_ID", "Name", "Role", "Billing_Start_Date", "Billing_End_Date", "Hours_Billed", "Billed_Hourly_Rate", "Total_Charged"],
).to_csv("data/demo_clients/client1_apex/apex_invoice_dec_2026.csv", index=False)

# ==============================================================================
# CLIENT 2: MERIDIAN HEALTH SYSTEMS (20 Employees | 2 SOWs | Nov & Dec 2026)
# ==============================================================================
with open("data/demo_clients/client2_meridian/meridian_sow1_ehr_cloud.txt", "w", encoding="utf-8") as f:
    f.write("""MASTER SERVICES AGREEMENT & STATEMENT OF WORK #1
Client Name: Meridian Health Systems
Project Name: EHR Cloud Migration

1. COMMERCIAL BILLING RATES (EHR CLOUD MIGRATION)
Vendor shall invoice monthly in arrears based on the following maximum contracted hourly rates:
- Lead Cloud Architect: $170.00 per hour
- DevOps Engineer: $130.00 per hour
- Full Stack Engineer: $115.00 per hour
- Clinical Data Analyst: $95.00 per hour

2. HIPAA & IAM OFFBOARDING SLA
Upon resource offboarding from EHR Cloud Migration, Vendor must revoke all HIPAA-scoped system and VPN credentials within 24 hours. Delays beyond 24 hours incur a daily penalty of $1,000.00 USD per day.
""")

with open("data/demo_clients/client2_meridian/meridian_sow2_patient_app.txt", "w", encoding="utf-8") as f:
    f.write("""STATEMENT OF WORK #2 & COMMERCIAL SCHEDULE
Client Name: Meridian Health Systems
Project Name: Patient Telehealth App

1. COMMERCIAL BILLING RATES (PATIENT TELEHEALTH APP)
For mobile and backend engineering under Patient Telehealth App, the following capped hourly rates apply:
- Mobile Tech Lead: $140.00 per hour
- iOS / Android Developer: $110.00 per hour
- Security QA Engineer: $90.00 per hour

2. OFFBOARDING & IAM ACCESS SLA (PATIENT TELEHEALTH APP)
All credentials for offboarded Patient Telehealth App personnel must be deactivated within 48 hours of offboarding. Delays beyond 48 hours incur a contractual fine of $500.00 USD per day.
""")

meridian_roster = [
    ("MRD-101", "Vikramaditya Sen", "EHR Cloud Migration", "Lead Cloud Architect", "Active", "", ""),
    ("MRD-102", "Anjali Deshpande", "EHR Cloud Migration", "DevOps Engineer", "Active", "", ""),
    ("MRD-103", "Harishankar Menon", "EHR Cloud Migration", "DevOps Engineer", "Active", "", ""),
    ("MRD-104", "Swati Kulkarni", "EHR Cloud Migration", "Full Stack Engineer", "Active", "", ""),
    ("MRD-105", "Pranav Nanda", "EHR Cloud Migration", "Full Stack Engineer", "Active", "", ""),
    ("MRD-106", "Deepthi Rao", "EHR Cloud Migration", "Full Stack Engineer", "Active", "", ""),
    ("MRD-107", "Gautam Singhania", "EHR Cloud Migration", "Clinical Data Analyst", "Active", "", ""),
    ("MRD-108", "Shruti Mahajan", "EHR Cloud Migration", "Clinical Data Analyst", "Active", "", ""),
    ("MRD-109", "Tarun Bhatia", "EHR Cloud Migration", "DevOps Engineer", "Active", "", ""),
    ("MRD-110", "Nandini Krishnan", "EHR Cloud Migration", "Full Stack Engineer", "Active", "", ""),
    ("MRD-201", "Abhishek Chatterjee", "Patient Telehealth App", "Mobile Tech Lead", "Active", "", ""),
    ("MRD-202", "Ritika Malhotra", "Patient Telehealth App", "iOS / Android Developer", "Active", "", ""),
    ("MRD-203", "Sandeep Hegde", "Patient Telehealth App", "iOS / Android Developer", "Active", "", ""),
    ("MRD-204", "Meghana Shetty", "Patient Telehealth App", "iOS / Android Developer", "Active", "", ""),
    ("MRD-205", "Varun Kapoor", "Patient Telehealth App", "iOS / Android Developer", "Active", "", ""),
    ("MRD-206", "Pallavi Joshi", "Patient Telehealth App", "Security QA Engineer", "Active", "", ""),
    ("MRD-207", "Kiranmayi Das", "Patient Telehealth App", "Security QA Engineer", "Active", "", ""),
    ("MRD-208", "Rohit Saxena", "Patient Telehealth App", "iOS / Android Developer", "Active", "", ""),
    ("MRD-209", "Bhavya Nair", "Patient Telehealth App", "Security QA Engineer", "Active", "", ""),
    ("MRD-210", "Aditya Kulkarni", "Patient Telehealth App", "Mobile Tech Lead", "Active", "", ""),
]
pd.DataFrame(
    meridian_roster,
    columns=["Employee_ID", "Name", "Project", "Role", "Status", "Offboard_Date", "Access_Revoked_Date"],
).to_csv("data/demo_clients/client2_meridian/meridian_roster.csv", index=False)

rate_map_c2 = {
    "Lead Cloud Architect": 170.0,
    "DevOps Engineer": 130.0,
    "Full Stack Engineer": 115.0,
    "Clinical Data Analyst": 95.0,
    "Mobile Tech Lead": 140.0,
    "iOS / Android Developer": 110.0,
    "Security QA Engineer": 90.0,
}

# November 2026 Invoice (20 rows — 1 Cross-Project Misbilling exception = 5%)
meridian_nov = []
for i, (eid, name, proj, role, _, _, _) in enumerate(meridian_roster, start=1):
    rate = rate_map_c2[role]
    hrs = 160
    inv_proj = proj
    if eid == "MRD-102":
        inv_proj = "Patient Telehealth App"
        hrs = 40
    meridian_nov.append((f"MRD-NOV-{i:03d}", inv_proj, eid, name, role, "2026-11-01", "2026-11-30", hrs, rate, round(hrs * rate, 2)))

pd.DataFrame(
    meridian_nov,
    columns=["Invoice_ID", "Project", "Employee_ID", "Name", "Role", "Billing_Start_Date", "Billing_End_Date", "Hours_Billed", "Billed_Hourly_Rate", "Total_Charged"],
).to_csv("data/demo_clients/client2_meridian/meridian_invoice_nov_2026.csv", index=False)

# December 2026 Invoice (20 rows + 1 shadow contractor = 3 exceptions in Dec; 4 across 41 lines = ~9.8%)
meridian_dec = []
for i, (eid, name, proj, role, _, _, _) in enumerate(meridian_roster, start=1):
    rate = rate_map_c2[role]
    hrs = 160
    b_start, b_end = "2026-12-01", "2026-12-31"
    if eid == "MRD-104":
        rate = 130.0
    elif eid == "MRD-203":
        b_start, b_end = "2026-10-01", "2026-10-31"
    meridian_dec.append((f"MRD-DEC-{i:03d}", proj, eid, name, role, b_start, b_end, hrs, rate, round(hrs * rate, 2)))

meridian_dec.append(("MRD-DEC-021", "Patient Telehealth App", "MRD-999", "Karan Malhotra", "iOS / Android Developer", "2026-12-01", "2026-12-31", 40, 110.0, 4400.0))

pd.DataFrame(
    meridian_dec,
    columns=["Invoice_ID", "Project", "Employee_ID", "Name", "Role", "Billing_Start_Date", "Billing_End_Date", "Hours_Billed", "Billed_Hourly_Rate", "Total_Charged"],
).to_csv("data/demo_clients/client2_meridian/meridian_invoice_dec_2026.csv", index=False)

print("Generated all Nov & Dec 2026 demo files inside data/demo_clients/ successfully!")
