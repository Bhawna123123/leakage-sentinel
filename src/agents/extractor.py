import os
import pdfplumber
import time
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import ServerError, ClientError
from pydantic import BaseModel, Field

# Load the API key from .env BEFORE initializing the client
load_dotenv()

# 1. Define the target structural schema using Pydantic
class BillingRule(BaseModel):
    standard_role_title: str = Field(description="The job title specified in the contract (e.g., Senior Developer, Tech Lead, Junior Developer)")
    contracted_hourly_rate: float = Field(description="The allowed hourly billing rate for this specific role")
    source_clause_excerpt: str = Field(default="", description="Exact verbatim 2-5 line excerpt from the contract where this role's billing rate is stated")

class OffboardingSla(BaseModel):
    system_access_revocation_window_hours: int = Field(description="Max hours allowed to kill system keys post-offboarding")
    daily_non_compliance_penalty_amount: float = Field(description="Daily financial fine for active keys past window")
    source_clause_excerpt: str = Field(default="", description="Exact verbatim 2-5 line excerpt from the contract stating the offboarding window and penalty")

class ContractSchema(BaseModel):
    client_name: str
    project_name: str
    billing_rules: list[BillingRule] = Field(description="All billable job roles and their contracted hourly rates")
    offboarding_slas: OffboardingSla

# 2. Initialize the core Gemini Developer API Client
client = genai.Client(
    http_options=types.HttpOptions(
        timeout=15_000,
        retry_options=types.HttpRetryOptions(attempts=1)
    )
)
# client = genai.Client()

def read_contract_file(file_source) -> str:
    """Extracts text from a local file path or a Streamlit UploadedFile (PDF or TXT)."""
    if isinstance(file_source, str):
        if file_source.lower().endswith(".pdf"):
            with pdfplumber.open(file_source) as pdf:
                return "\n".join(page.extract_text() or "" for page in pdf.pages)
        with open(file_source, "r", encoding="utf-8") as f:
            return f.read()
    else:
        if file_source.name.lower().endswith(".pdf"):
            with pdfplumber.open(file_source) as pdf:
                return "\n".join(page.extract_text() or "" for page in pdf.pages)
        return file_source.getvalue().decode("utf-8")

def extract_contract_rules(contract_text: str, provider: str = "OpenAI", api_key: str = None) -> ContractSchema:
    clean_text = contract_text[:60000].strip()
    if not clean_text:
        raise ValueError("No readable text found in the uploaded contract. Make sure the PDF contains selectable text, not a scanned image.")

    system_instruction = """
    You are an expert Enterprise Procurement and Compliance Auditor. Carefully read the ENTIRE contract text—including later sections, schedules, and rate tables—to extract ALL commercial billing rates and offboarding security SLA rules.

    Extraction & Conversion Rules:
    1. billing_rules: Extract EVERY distinct job role/title and its corresponding hourly rate into the list (e.g., Senior Developer = 100.0, Tech Lead = 140.0, Junior Developer = 70.0).
    2. system_access_revocation_window_hours: Look for offboarding, access revocation, key deactivation, or Active Directory/Okta termination deadlines. Convert days to hours if needed (e.g., "1 day" or "24 hours" = 24; "2 days" = 48).
    3. daily_non_compliance_penalty_amount: Look for daily fines, liquidated damages, or service-credit penalties per day for late access revocation or offboarding delays (e.g., "$1,000 per day" = 1000.0).
    4. source_clause_excerpt: Copy the exact verbatim 2-5 lines/sentences from the contract text where you extracted the billing rate or offboarding SLA rule so a Finance Manager can verify the evidence.
    5. amendment precedence: If multiple documents are provided (e.g., an MSA/SOW plus an Amendment or Addendum), any updated hourly rates, new roles, or modified offboarding SLA windows/penalties in the Amendment/Addendum strictly supersede the earlier document's terms.
    """

    prompt = f"Analyze the entire contract below and extract all role rate tiers and offboarding SLA parameters:\n\n{clean_text}"

    # --- PROVIDER 1: OPENAI ---
    if provider == "OpenAI":
        from openai import OpenAI
        key = api_key or os.environ.get("OPENAI_API_KEY")
        if not key:
            raise ValueError("Missing OPENAI_API_KEY. Please add it to your .env file.")
        oa_client = OpenAI(api_key=key)
        completion = oa_client.beta.chat.completions.parse(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt}
            ],
            response_format=ContractSchema,
            temperature=0.1,
        )
        return completion.choices[0].message.parsed

    # --- PROVIDER 2: GOOGLE GEMINI ---
    from google import genai
    from google.genai import types
    key = api_key or os.environ.get("GEMINI_API_KEY")
    if not key:
        raise ValueError("Missing GEMINI_API_KEY. Please add it to your .env file.")

    g_client = genai.Client(
        api_key=key,
        http_options=types.HttpOptions(
            timeout=30_000,
            retry_options=types.HttpRetryOptions(attempts=1)
        )
    )

    fallback_models = [
        'gemini-3.5-flash-lite',
        'gemini-3.7-flash',
        'gemini-3.8-flash',
        'gemini-3.6-flash'
    ]
    errors = []

    for model_name in fallback_models:
        try:
            response = g_client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_schema=ContractSchema,
                    temperature=0.1
                ),
            )
            return ContractSchema.model_validate_json(response.text)
        except Exception as e:
            errors.append(f"{model_name}: {e}")
            continue

    raise RuntimeError("All Gemini fallback models failed:\n" + "\n".join(errors))

def draft_remediation_notice(client_name: str, project_name: str, exception_dict: dict, provider: str = "Gemini", api_key: str = "") -> str:
    """Generates either an IT Security Access Revocation Ticket (for SLA breaches) or a Vendor Billing Dispute Notice."""
    is_sla = "SLA" in exception_dict.get("type", "")

    if is_sla:
        prompt = f"""
        You are an Enterprise Security & Revenue Operations Analyst. Draft an urgent, concise internal IT Security / IAM Helpdesk ticket email requesting immediate system access revocation for an offboarded resource.

        Engagement Context:
        - Client: {client_name}
        - Project: {project_name}
        - Offboarded Resource: {exception_dict.get('resource')}
        - Role: {exception_dict.get('role', 'N/A')}
        - SLA Breach Details: {exception_dict.get('details')}
        - Accrued Contractual SLA Penalty Exposure: ${exception_dict.get('impact', 0):,.2f} USD

        Instructions:
        - Address it to IT Security Operations / IAM Support.
        - Request immediate revocation of all active SSO sessions, VPN credentials, API keys, and repository access for the offboarded resource.
        - Emphasize that daily contractual SLA penalties are actively accruing until deactivation is confirmed.
        - Ask IT to reply with the deactivation timestamp and ServiceNow/Jira ticket reference ID for audit closure.
        - Keep it crisp, professional, and ready to send (do not include a Subject line since the UI provides one separately).
        """
    else:
        prompt = f"""
        You are a Senior Revenue Assurance Controller. Draft a firm, polite, and concise commercial dispute notice regarding a contract billing discrepancy.

        Engagement Context:
        - Client: {client_name}
        - Project: {project_name}
        - Exception Type: {exception_dict.get('type')}
        - Resource: {exception_dict.get('resource')}
        - Role: {exception_dict.get('role', 'N/A')}
        - Finding Details: {exception_dict.get('details')}
        - Recoverable Financial Variance: ${exception_dict.get('impact', 0):,.2f} USD

        Instructions:
        - Reference the Master Services Agreement / SOW billing schedule.
        - Request a formal credit memo or adjusted invoice reflecting the contractual rate/roster terms.
        - Keep it professional, factual, and under 180 words (do not include a Subject line).
        """

    if provider == "OpenAI":
        client = OpenAI(api_key=api_key or os.environ.get("OPENAI_API_KEY"))
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2
        )
        return response.choices[0].message.content.strip()
    else:
        client = genai.Client(api_key=api_key or os.environ.get("GEMINI_API_KEY"))
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.2)
        )
        return response.text.strip()


if __name__ == "__main__":
    print("🚀 Extracting rules from contract...")
    rules = extract_contract_rules("data/mock/contract.txt")
    print(rules.model_dump_json(indent=2))
