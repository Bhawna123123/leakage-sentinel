import re
from typing import Dict, Optional
import pandas as pd
from pydantic import BaseModel, Field


ROSTER_ALIASES = {
    "Employee_ID": ["employeeid", "empid", "staffid", "workerid", "resourceid", "contractorid", "id", "badgeid"],
    "Name": ["employeename", "fullname", "resourcename", "staffname", "workername", "consultant", "person"],
    "Role": ["jobtitle", "title", "designation", "position", "billingrole", "laborcategory", "skilltier"],
    "Project": ["project", "projectname", "sow", "sowname", "engagement", "workorder", "wo", "track", "accountproject"],
    "Status": ["employeestatus", "workerstatus", "state", "activestatus"],
    "Offboard_Date": ["terminationdate", "enddate", "lastworkingday", "lwd", "exitdate", "rolloffdate", "offboardingdate"],
    "Access_Deactivation_Date": [
        "accessrevokeddate",
        "deactivationdate",
        "revocationdate",
        "ssorevokeddate",
        "accessenddate",
        "itoffboarddate",
        "keyrevokeddate",
    ],
}

INVOICE_ALIASES = {
    "Invoice_ID": ["invoiceid", "invoicenumber", "invoiceno", "invid", "billid", "billnumber", "referenceid"],
    "Employee_ID": ["employeeid", "empid", "staffid", "workerid", "resourceid", "contractorid", "id", "badgeid"],
    "Name": ["employeename", "fullname", "resourcename", "staffname", "workername", "consultant", "person"],
    "Role": ["jobtitle", "title", "designation", "position", "billingrole", "laborcategory", "skilltier"],
    "Project": ["project", "projectname", "sow", "sowname", "engagement", "workorder", "wo", "track", "accountproject"],
    "Billing_Start_Date": ["billingstartdate", "startdate", "periodstart", "fromdate", "workstartdate", "servicestartdate"],
    "Billing_End_Date": ["billingenddate", "enddate", "periodend", "todate", "workenddate", "serviceenddate"],
    "Hours_Billed": ["hours", "billedhours", "totalhours", "workedhours", "qty", "quantity", "units", "effort"],
    "Billed_Hourly_Rate": ["rate", "hourlyrate", "billrate", "billedrate", "unitprice", "price", "rateusd"],
    "Total_Charged": ["total", "amount", "totalamount", "linetotal", "billedamount", "cost", "netpayable", "extendedamount"],
}


class ColumnMappingSchema(BaseModel):
    mapping: Dict[str, Optional[str]] = Field(
        description="Maps each canonical column name to the exact matching raw column name from the CSV, or null if absent."
    )


def _clean_key(col_name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(col_name).strip().lower())


def _llm_infer_mapping(df: pd.DataFrame, target_cols: list[str], provider: str, api_key: str) -> dict[str, str]:
    """Uses structured LLM inference on column headers + 2 sample rows for non-standard schemas."""
    if not api_key:
        return {}

    sample_preview = df.head(2).to_dict(orient="records")
    prompt = (
        f"Map the raw CSV columns below to these canonical target columns: {target_cols}.\n"
        f"Raw CSV Headers: {list(df.columns)}\n"
        f"Sample Rows: {sample_preview}\n"
        f"Return a dictionary mapping each target column to its exact raw CSV header name (or null if none matches)."
    )

    try:
        if provider in ("AWS Bedrock (Open AI)", "AWS Bedrock"):
            from src.agents.extractor import extract_with_bedrock
            import json
            schema_prompt = f"{prompt}\n\nReturn ONLY valid JSON matching:\n{json.dumps(ColumnMappingSchema.model_json_schema())}"
            raw_json = extract_with_bedrock(schema_prompt, "You are a data schema mapper. Output valid JSON only.")
            parsed = ColumnMappingSchema.model_validate_json(raw_json) if isinstance(raw_json, str) else raw_json
        elif provider == "OpenAI":
            from openai import OpenAI
            client = OpenAI(api_key=api_key)
            resp = client.beta.chat.completions.parse(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                response_format=ColumnMappingSchema,
                temperature=0.0,
            )
            parsed = resp.choices[0].message.parsed
        else:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=api_key)
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ColumnMappingSchema,
                    temperature=0.0,
                ),
            )
            parsed = ColumnMappingSchema.model_validate_json(resp.text)

        return {
            canonical: raw
            for canonical, raw in parsed.mapping.items()
            if raw and raw in df.columns
        }
    except Exception:
        return {}


def normalize_dataframe_columns(
    df: pd.DataFrame,
    schema_type: str,
    provider: str = "AWS Bedrock",
    api_key: str = None,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """
    Normalizes messy CSV column headers into canonical Leakage Sentinel columns.
    Optional offboarding & billing period dates default gracefully when absent.
    """
    df_out = df.copy()
    df_out.columns = df_out.columns.str.strip()

    aliases = ROSTER_ALIASES if schema_type == "roster" else INVOICE_ALIASES
    required = (
        ["Employee_ID", "Name", "Role"]
        if schema_type == "roster"
        else ["Employee_ID", "Name", "Hours_Billed", "Billed_Hourly_Rate", "Total_Charged"]
    )
    optional_defaults = (
        {"Status": "Active", "Offboard_Date": "", "Access_Deactivation_Date": "", "Project": "General / MSA"}
        if schema_type == "roster"
        else {"Billing_Start_Date": "", "Billing_End_Date": ""}
    )

    rename_map: dict[str, str] = {}
    used_raw_cols = set()

    # Pass 1: Exact & Alias Dictionary Matching (covers both required and optional columns)
    for canonical, alias_list in aliases.items():
        if canonical in df_out.columns:
            used_raw_cols.add(canonical)
            continue
        for raw_col in df_out.columns:
            if raw_col in used_raw_cols:
                continue
            cleaned = _clean_key(raw_col)
            if cleaned == _clean_key(canonical) or cleaned in alias_list:
                rename_map[raw_col] = canonical
                used_raw_cols.add(raw_col)
                break

    # Pass 2: AI Semantic Fallback ONLY for still-missing strictly required columns
    mapped_targets = set(df_out.columns) | set(rename_map.values())
    missing_required = [col for col in required if col not in mapped_targets]

    if missing_required and api_key:
        llm_map = _llm_infer_mapping(df_out, missing_required, provider, api_key)
        for canonical, raw_col in llm_map.items():
            if raw_col not in used_raw_cols and canonical not in mapped_targets:
                rename_map[raw_col] = canonical
                used_raw_cols.add(raw_col)

    if rename_map:
        df_out = df_out.rename(columns=rename_map)

    # Auto-compute Total_Charged if Hours_Billed and Billed_Hourly_Rate exist but Total_Charged was omitted
    if schema_type == "invoice" and "Total_Charged" not in df_out.columns:
        if "Hours_Billed" in df_out.columns and "Billed_Hourly_Rate" in df_out.columns:
            df_out["Total_Charged"] = (
                df_out["Hours_Billed"].astype(float) * df_out["Billed_Hourly_Rate"].astype(float)
            ).round(2)

    # Populate safe empty defaults for absent optional columns so downstream checks never fail
    for opt_col, default_val in optional_defaults.items():
        if opt_col not in df_out.columns:
            df_out[opt_col] = default_val

    missing_final = [col for col in required if col not in df_out.columns]
    if missing_final:
        raise ValueError(
            f"Uploaded {schema_type} CSV is missing required columns {missing_final}. "
            f"Detected headers: {list(df.columns)}"
        )

    return df_out, rename_map
