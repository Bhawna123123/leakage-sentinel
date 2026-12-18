import os
import pdfplumber
import time
import json
import boto3
import re
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import ServerError, ClientError
from pydantic import BaseModel, Field, ConfigDict

# Load the API key from .env BEFORE initializing the client
load_dotenv()

# 1. Define the target structural schema using Pydantic
# class BillingRule(BaseModel):
#     standard_role_title: str = Field(description="The job title specified in the contract (e.g., Senior Developer, Tech Lead, Junior Developer)")
#     contracted_hourly_rate: float = Field(description="The allowed hourly billing rate for this specific role")
#     source_clause_excerpt: str = Field(default="", description="Exact verbatim 2-5 line excerpt from the contract where this role's billing rate is stated")

# class OffboardingSla(BaseModel):
#     system_access_revocation_window_hours: int = Field(description="Max hours allowed to kill system keys post-offboarding")
#     daily_non_compliance_penalty_amount: float = Field(description="Daily financial fine for active keys past window")
#     source_clause_excerpt: str = Field(default="", description="Exact verbatim 2-5 line excerpt from the contract stating the offboarding window and penalty")

# class ContractSchema(BaseModel):
#     client_name: str
#     project_name: str
#     billing_rules: list[BillingRule] = Field(description="All billable job roles and their contracted hourly rates")
#     offboarding_slas: OffboardingSla

class BillingRule(BaseModel):
    standard_role_title: str = Field(description="The job title specified in the contract (e.g., Senior Developer, Tech Lead, Junior Developer)")
    contracted_hourly_rate: float = Field(description="The allowed hourly billing rate for this specific role")
    source_clause_excerpt: str = Field(default="", description="Exact verbatim 2-5 line excerpt from the contract where this role's billing rate is stated")

class OffboardingSla(BaseModel):
    system_access_revocation_window_hours: int = Field(description="Max hours allowed to kill system keys post-offboarding")
    daily_non_compliance_penalty_amount: float = Field(description="Daily financial fine for active keys past window")
    source_clause_excerpt: str = Field(default="", description="Exact verbatim 2-5 line excerpt from the contract stating the offboarding window and penalty")

class ProjectContractRule(BaseModel):
    project_name: str = Field(description="Project, SOW, or Work Order name (use 'General / MSA' if rates apply across all client projects)")
    billing_rules: list[BillingRule] = Field(description="All billable job roles and their contracted hourly rates for this project/SOW")
    offboarding_slas: OffboardingSla = Field(description="Offboarding access revocation SLA window and daily fine for this project/SOW")

class ContractSchema(BaseModel):
    client_name: str = Field(description="Enterprise client or hiring organization name")
    projects: list[ProjectContractRule] = Field(description="All project/SOW rate cards and SLA schedules extracted across all uploaded contracts and addendums")

    @property
    def project_name(self) -> str:
        names = [p.project_name for p in self.projects if p.project_name]
        if not names:
            return "General Engagement"
        return names[0] if len(names) == 1 else f"{len(names)} Projects ({', '.join(names[:2])}{'...' if len(names) > 2 else ''})"

    @property
    def billing_rules(self) -> list[BillingRule]:
        return [r for p in self.projects for r in p.billing_rules]

    @property
    def offboarding_slas(self) -> OffboardingSla:
        return self.projects[0].offboarding_slas if self.projects else OffboardingSla(
            system_access_revocation_window_hours=24,
            daily_non_compliance_penalty_amount=0.0,
        )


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

def extract_with_bedrock(prompt, system_instruction, model_id=None, schema=None):
    model_ids = [
        "us.openai.gpt-6.2-astra",
        "us.openai.gpt-6-astra"
    ]

    client = boto3.client(
        "bedrock-runtime",
        region_name=os.getenv("AWS_REGION", "us-east-1"),
        config=__import__("botocore.config", fromlist=["Config"]).Config(
            connect_timeout=15,
            read_timeout=120,
            retries={"max_attempts": 2, "mode": "standard"}
        )
    )

    errors = []

    for model_id in dict.fromkeys(model_ids):
        try:
            response = client.converse(
                modelId=model_id,
                system=[{"text": system_instruction}],
                messages=[
                    {
                        "role": "user",
                        "content": [{"text": prompt}]
                    }
                ],
                inferenceConfig={
                    "maxTokens": 8000                }
            )

            result_text = "".join(
                block.get("text", "")
                for block in response["output"]["message"]["content"]
            ).strip()

            if not result_text:
                raise ValueError("Bedrock returned an empty response.")

            return ContractSchema.model_validate_json(result_text)

        except Exception as e:
            errors.append(f"{model_id}: {type(e).__name__}: {e}")
            continue

    raise RuntimeError("All Bedrock models failed:\n" + "\n".join(errors))

def extract_with_gemini(prompt, system_instruction, api_key=None):
    key = api_key or os.environ.get("GEMINI_API_KEY")

    if not key:
        raise ValueError(
            "Missing GEMINI_API_KEY. Please add it to your .env file."
        )

    g_client = genai.Client(
        api_key=key,
        http_options=types.HttpOptions(
            timeout=30_000,
            retry_options=types.HttpRetryOptions(attempts=1)
        )
    )

    fallback_models = [
        "gemini-3.5-flash-lite",
        "gemini-3.7-flash",
        "gemini-3.8-flash",
        "gemini-3.6-flash"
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
                )
            )

            return ContractSchema.model_validate_json(response.text)

        except Exception as e:
            errors.append(f"{model_name}: {e}")

    raise RuntimeError(
        "All Gemini fallback models failed:\n" + "\n".join(errors)
    )

def extract_with_openai(prompt, system_instruction, api_key=None):
    from openai import OpenAI

    key = os.environ.get("OPENAI_API_KEY")
    model = "gpt-4o-mini"

    if not key:
        raise ValueError("Missing OPENAI_API_KEY.")

    client = OpenAI(
        api_key=key,
        timeout=60,
        max_retries=2
    )

    try:
        completion = client.beta.chat.completions.parse(
            model=model,
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt}
            ],
            response_format=ContractSchema,
            temperature=0.1
        )

        parsed = completion.choices[0].message.parsed

        if parsed is None:
            raise ValueError("OpenAI returned no parsed contract data.")

        return parsed

    except Exception as e:
        raise RuntimeError(f"OpenAI extraction failed ({type(e).__name__}): {e}") from e

# def extract_contract_rules(contract_text: str, provider: str = "AWS Bedrock (Open AI)", api_key: str = None, model_id: str = "us.openai.gpt-6.2-astra") -> ContractSchema:
#     clean_text = contract_text[:60000].strip()
#     if not clean_text:
#         raise ValueError("No readable text found in the uploaded contract. Make sure the PDF contains selectable text, not a scanned image.")

#     schema_json = json.dumps(ContractSchema.model_json_schema(), indent=2)

#     system_instruction = f"""You are an expert Enterprise Procurement and Compliance Auditor. Carefully read the ENTIRE contract text—including later sections, schedules, and rate tables—to extract ALL commercial billing rates and offboarding security SLA rules.

# Extraction & Conversion Rules:
# 1. billing_rules: Extract EVERY distinct job role/title and its corresponding hourly rate into the list (e.g., Senior Developer = 100.0, Tech Lead = 140.0, Junior Developer = 70.0).
# 2. system_access_revocation_window_hours: Look for offboarding, access revocation, key deactivation, or Active Directory/Okta termination deadlines. Convert days to hours if needed (e.g., "1 day" or "24 hours" = 24; "2 days" = 48).
# 3. daily_non_compliance_penalty_amount: Look for daily fines, liquidated damages, or service-credit penalties per day for late access revocation or offboarding delays (e.g., "$1,000 per day" = 1000.0).
# 4. source_clause_excerpt: Copy the exact verbatim 2-5 lines/sentences from the contract text where you extracted the billing rate or offboarding SLA rule so a Finance Manager can verify the evidence.
# 5. amendment precedence: If multiple documents are provided (e.g., an MSA/SOW plus an Amendment or Addendum), any updated hourly rates, new roles, or modified offboarding SLA windows/penalties in the Amendment/Addendum strictly supersede the earlier document's terms.

# Output Format Requirements:
# Return ONLY a valid JSON object that strictly conforms to this exact JSON Schema (use the exact field names defined in the schema, with no markdown code fences or extra commentary):

# {schema_json}"""

#     prompt = f"Analyze the entire contract below and extract all role rate tiers and offboarding SLA parameters:\n\n{clean_text}"

#     # --- PROVIDERS ---
#     if provider in ("AWS Bedrock (Open AI)", "AWS Bedrock"):
#         return extract_with_bedrock(prompt, system_instruction)

#     elif provider == "Gemini":
#         return extract_with_gemini(prompt, system_instruction)

#     else:
#         raise ValueError(f"Unsupported AI provider: {provider}")

def extract_contract_rules(contract_text: str, provider: str = "AWS Bedrock (Open AI)", api_key: str = None, model_id: str = "us.openai.gpt-6.2-astra") -> ContractSchema:
    clean_text = contract_text[:60000].strip()
    if not clean_text:
        raise ValueError("No readable text found in the uploaded contract. Make sure the PDF contains selectable text, not a scanned image.")

    schema_json = json.dumps(ContractSchema.model_json_schema(), indent=2)

    system_instruction = f"""You are an expert Enterprise Procurement and Compliance Auditor. Carefully read ALL uploaded contract documents—including MSAs, multiple SOWs, Addendums, and rate tables—to extract commercial billing rates and offboarding security SLA rules grouped by Project / SOW.

Extraction & Conversion Rules:
1. projects: Group extracted rules by each distinct Project / SOW / Work Order found across the documents. If an MSA defines baseline rates/SLAs without a specific project name, label that entry "General / MSA".
2. billing_rules: Inside each project, extract EVERY distinct job role/title and its corresponding hourly rate (e.g., Senior Developer = 100.0, Tech Lead = 140.0).
3. system_access_revocation_window_hours: Look for offboarding, access revocation, or Active Directory/Okta termination deadlines. Convert days to hours if needed (e.g., "1 day" = 24; "2 days" = 48).
4. daily_non_compliance_penalty_amount: Look for daily fines, liquidated damages, or service-credit penalties per day for late access revocation (e.g., "$1,000 per day" = 1000.0).
5. source_clause_excerpt: Copy the exact verbatim 2-5 lines/sentences from the contract text where each rate or offboarding SLA rule is stated.
6. amendment precedence: If an Amendment or Addendum updates hourly rates, adds roles, or modifies offboarding SLA windows/penalties for a specific Project/SOW (or the MSA), those amended terms strictly supersede the earlier document's terms for that project.

Output Format Requirements:
Return ONLY a valid JSON object that strictly conforms to this exact JSON Schema (with no markdown code fences or extra commentary):

{schema_json}"""

    prompt = f"Analyze the entire contract below and extract all role rate tiers and offboarding SLA parameters:\n\n{clean_text}"

    # --- PROVIDERS ---
    if provider in ("AWS Bedrock (Open AI)", "AWS Bedrock"):
        return extract_with_bedrock(prompt, system_instruction)

    elif provider == "Gemini":
        return extract_with_gemini(prompt, system_instruction)

    else:
        raise ValueError(f"Unsupported AI provider: {provider}")

def generate_text_with_bedrock(prompt: str, system_instruction: str) -> str:
    model_ids = ["us.openai.gpt-6.2-astra", "us.openai.gpt-6-astra"]
    b_client = boto3.client("bedrock-runtime", region_name=os.getenv("AWS_REGION", "us-east-1"))
    errors = []
    for m_id in model_ids:
        try:
            resp = b_client.converse(
                modelId=m_id,
                system=[{"text": system_instruction}],
                messages=[{"role": "user", "content": [{"text": prompt}]}],
                inferenceConfig={"maxTokens": 8000},
            )
            text = "".join(b.get("text", "") for b in resp["output"]["message"]["content"]).strip()
            if not text:
                raise ValueError("Empty Bedrock response")
            return text
        except Exception as e:
            errors.append(f"{m_id}: {e}")
    raise RuntimeError("Bedrock text generation failed:\n" + "\n".join(errors))


def generate_text_with_gemini(prompt: str, system_instruction: str, api_key: str = None) -> str:
    key = api_key or os.environ.get("GEMINI_API_KEY")
    if not key:
        raise ValueError("Missing GEMINI_API_KEY.")
    g_client = genai.Client(api_key=key)
    models = ["gemini-3.5-flash-lite", "gemini-3.7-flash", "gemini-3.8-flash", "gemini-3.6-flash"]
    errors = []
    for m_name in models:
        try:
            resp = g_client.models.generate_content(
                model=m_name,
                contents=prompt,
                config=types.GenerateContentConfig(system_instruction=system_instruction, temperature=0.2),
            )
            return resp.text.strip()
        except Exception as e:
            errors.append(f"{m_name}: {e}")
    raise RuntimeError("Gemini text generation failed:\n" + "\n".join(errors))

def draft_remediation_notice(arg1, arg2, arg3, provider: str = "AWS Bedrock", api_key: str = "") -> str:
    if isinstance(arg1, dict):
        exc, client_name, project_name = arg1, str(arg2), str(arg3)
    elif isinstance(arg3, dict):
        client_name, project_name, exc = str(arg1), str(arg2), arg3
    else:
        raise ValueError("Expected an exception dictionary.")

    # Mask employee PII before sending prompt to LLM
    raw_res = str(exc.get("resource", "Resource"))
    id_match = re.search(r"\(([A-Za-z0-9_-]+)\)", raw_res)
    masked_res = f"Resource ID {id_match.group(1)}" if id_match else "[REDACTED_RESOURCE]"
    safe_details = re.sub(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
        "[REDACTED_EMAIL]",
        str(exc.get("details", "")),
    )
    if raw_res != masked_res:
        safe_details = safe_details.replace(raw_res, masked_res)

    is_sla = "SLA" in exc.get("type", "")
    sys_msg = (
        "You are an Enterprise Security Analyst drafting urgent IT IAM access revocation tickets."
        if is_sla
        else "You are a Senior Revenue Controller drafting polite commercial billing dispute notices."
    )
    action_goal = (
        f"Address IT Security / IAM Support. Request immediate revocation of SSO, VPN, API keys, and repo access for {masked_res} to halt daily SLA penalties. Ask for deactivation timestamp and ticket ID."
        if is_sla
        else "Reference the MSA/SOW rate schedule and request a formal credit memo or adjusted invoice under 180 words."
    )
    prompt = (
        f"Client: {client_name} | Project: {project_name}\n"
        f"Type: {exc.get('type')} | Resource: {masked_res} | Impact: ${exc.get('impact', 0):,.2f}\n"
        f"Details: {safe_details}\n\n{action_goal} (No subject line)."
    )

    if provider in ("AWS Bedrock (Open AI)", "AWS Bedrock"):
        drafted = generate_text_with_bedrock(prompt, sys_msg)
    elif provider == "Gemini":
        drafted = generate_text_with_gemini(prompt, sys_msg, api_key=api_key)
    else:
        raise ValueError(f"Unsupported AI provider: {provider}")

    return drafted.replace(masked_res, raw_res)

if __name__ == "__main__":
    print("Extracting rules from contract...")
    rules = extract_contract_rules("data/mock/contract.txt")
    print(rules.model_dump_json(indent=2))
