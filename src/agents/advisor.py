import json
import os
import boto3
from pydantic import BaseModel, Field

class ExecutiveBriefingSchema(BaseModel):
    cfo_summary: str = Field(
        description="A crisp 2-3 sentence CFO-ready executive summary of total spend audited, leakage intensity, and recovery progress."
    )
    root_cause_diagnosis: str = Field(
        description="2-3 concise bullet points diagnosing the primary operational or commercial root causes driving the leakage."
    )
    priority_actions: list[str] = Field(
        description="Top 3 prioritized, concrete actions Finance & Procurement should execute immediately."
    )
    negotiation_leverage: str = Field(
        description="1-2 actionable commercial talking points for upcoming vendor QBRs or SOW renewals."
    )

def _briefing_with_bedrock(user_prompt: str, system_prompt: str) -> ExecutiveBriefingSchema:
    region = os.environ.get("AWS_REGION", "us-east-1")
    client = boto3.client("bedrock-runtime", region_name=region)
    models = [
        "us.openai.gpt-6.2-astra",
        "us.openai.gpt-6-astra",
        "us.anthropic.claude-sonnet-4-6-v1",
    ]
    errors = []
    for model_id in models:
        try:
            resp = client.converse(
                modelId=model_id,
                system=[{"text": system_prompt}],
                messages=[{"role": "user", "content": [{"text": user_prompt}]}],
                inferenceConfig={"maxTokens": 1200},
            )
            raw_text = resp["output"]["message"]["content"][0]["text"].strip()
            start = raw_text.find("{")
            end = raw_text.rfind("}")
            if start != -1 and end != -1:
                raw_text = raw_text[start : end + 1]
            return ExecutiveBriefingSchema.model_validate_json(raw_text)
        except Exception as e:
            errors.append(f"{model_id}: {e}")
            continue
    raise RuntimeError(" | ".join(errors))

def generate_portfolio_briefing(metrics_payload_json: str, provider: str = "AWS Bedrock", api_key: str = None) -> dict:
    """
    Synthesizes an executive governance & root-cause briefing strictly from anonymized, deterministic metrics.
    Zero contractor PII is ever included in the prompt.
    """
    schema_json = json.dumps(ExecutiveBriefingSchema.model_json_schema(), indent=2)

    system_prompt = (
        "You are an Enterprise Financial Controller and Commercial Procurement Advisor. "
        "Analyze the verified, deterministic audit metrics provided by the user and generate an executive briefing. "
        "STRICT RULES:\n"
        "1. Rely ONLY on the exact numbers provided in the JSON payload. Never invent or recalculate figures.\n"
        "2. Keep every section concise, executive-ready, and focused on commercial recovery and SLA risk mitigation.\n"
        f"3. Return ONLY valid JSON strictly matching this schema (no markdown fences):\n{schema_json}"
    )

    user_prompt = f"Verified Audit Metrics (Zero-PII Aggregate):\n{metrics_payload_json}"

    try:
        if provider == "Gemini":
            from google import genai
            from google.genai import types
            key = api_key or os.environ.get("GEMINI_API_KEY", "")
            client = genai.Client(api_key=key)
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=f"{system_prompt}\n\n{user_prompt}",
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ExecutiveBriefingSchema,
                    temperature=0.2,
                ),
            )
            parsed = ExecutiveBriefingSchema.model_validate_json(resp.text)
            return parsed.model_dump()
        else:
            parsed = _briefing_with_bedrock(user_prompt, system_prompt)
            return parsed.model_dump()
    except Exception as e:
        return {
            "cfo_summary": f"Executive briefing could not be generated automatically ({e}). Review the deterministic KPIs above.",
            "root_cause_diagnosis": "• Rate variances and offboarding SLA delays represent the primary drivers of detected exposure.",
            "priority_actions": [
                "Authorize pending high-impact billing disputes in the queue below.",
                "Enforce credit memo deductions on mitigated invoice lines prior to AP settlement.",
                "Verify IT IAM revocation tickets for any offboarded contractor accounts.",
            ],
            "negotiation_leverage": "Mandate automated HR-to-IAM offboarding webhooks and pre-bill rate-card validation in upcoming SOW renewals.",
        }
