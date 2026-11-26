import os
import re
import time
from typing import Dict, Any
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
import pandas as pd

from database import get_schema_context, execute_read_query
from sql_validator import validate_read_only_sql

load_dotenv()

# Verified working Flash models with fast fallback
GEMINI_MODELS = [
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
]

SQL_GENERATION_PROMPT = """You are a Senior Data Warehouse Engineer writing SQLite queries against an enterprise Gold-layer Star Schema.

Database Schema & Sample Rows:
{schema}

User Business Question:
{question}

Strict Rules:
1. Return ONLY a single valid SQLite SELECT (or WITH CTE) query. Do NOT include explanations or markdown formatting.
2. Use explicit table aliases and accurate JOIN keys (fact_sales.customer_id = dim_customers.customer_id, dim_customers.region_id = dim_regions.region_id, fact_sales.product_id = dim_products.product_id).
3. Profit is calculated as (fact_sales.total_revenue - fact_sales.total_cost).
4. Round all monetary values and percentages to 2 decimal places using ROUND(..., 2).
5. Never use DML/DDL keywords (DROP, DELETE, UPDATE, INSERT, ALTER, PRAGMA).
"""

SQL_FIX_PROMPT = """You are a Senior Data Warehouse Engineer fixing a failed SQLite query.

Database Schema:
{schema}

Original Business Question:
{question}

Failed SQL Query:
{failed_sql}

SQLite Execution Error:
{error_msg}

Fix the SQL query so it executes cleanly in SQLite and answers the question. Return ONLY the corrected SQL query with no commentary.
"""

INSIGHT_PROMPT = """You are an Enterprise BI Analyst summarizing query results for an executive.

Business Question:
{question}

Executed SQL:
{sql}

Query Results (up to 25 rows):
{table_preview}

Write a clear, concise 2-to-3 sentence business summary answering the question directly with exact figures from the table. Do not invent numbers not present in the results.
"""


def _invoke_llm_with_fallback(prompt: str) -> str:
    """Calls Gemini Flash models with strict timeout and fallback resilience."""
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError("GOOGLE_API_KEY is missing. Add it to your .env file.")

    last_error = None
    for model_name in GEMINI_MODELS:
        for attempt in range(2):
            try:
                llm = ChatGoogleGenerativeAI(
                    model=model_name,
                    temperature=0.0,
                    google_api_key=api_key,
                    timeout=20,
                    max_retries=1,
                )
                response = llm.invoke(prompt)
                content = response.content
                if isinstance(content, list):
                    return "".join(
                        part.get("text", "") if isinstance(part, dict) else str(part)
                        for part in content
                    ).strip()
                return str(content).strip()
            except Exception as exc:
                last_error = exc
                if "503" in str(exc) or "UNAVAILABLE" in str(exc):
                    time.sleep(1.5)
                    continue
                break

    raise RuntimeError(f"All Gemini fallback models failed. Last error: {last_error}")


def _check_prompt_injection(question: str) -> str:
    """Pre-LLM guardrail: blocks raw destructive SQL commands in user input immediately."""
    destructive_patterns = [
        r"\bDROP\s+(?:TABLE|DATABASE|VIEW|INDEX)\b",
        r"\bDELETE\s+FROM\b",
        r"\bTRUNCATE\s+TABLE\b",
        r"\bALTER\s+TABLE\b",
        r"\bUPDATE\s+\w+\s+SET\b",
        r"\bINSERT\s+INTO\b",
    ]
    for pattern in destructive_patterns:
        if re.search(pattern, question, flags=re.IGNORECASE):
            return "Security block: Destructive SQL operations (DROP, DELETE, UPDATE, INSERT, ALTER) are strictly prohibited."
    return ""


def run_text_to_sql_agent(question: str, max_retries: int = 2) -> Dict[str, Any]:
    """
    End-to-end Text-to-SQL pipeline:
    1. Pre-LLM prompt injection / destructive SQL check
    2. Extracts live Gold Star Schema DDL
    3. Generates SQL via Gemini
    4. Validates read-only security guardrails on generated SQL
    5. Executes query with automatic self-healing retries on SQL errors
    6. Generates an executive business insight summary
    """
    # Layer 1 Guardrail: Pre-LLM input validation
    input_block_msg = _check_prompt_injection(question)
    if input_block_msg:
        return {
            "success": False,
            "sql": question.strip(),
            "dataframe": pd.DataFrame(),
            "summary": "",
            "error": input_block_msg,
            "attempts": 0,
        }

    schema_context = get_schema_context()

    # Step 1: Initial SQL generation
    raw_sql = _invoke_llm_with_fallback(
        SQL_GENERATION_PROMPT.format(schema=schema_context, question=question)
    )

    attempts_used = 0
    final_sql = ""
    result_df = pd.DataFrame()
    last_exec_error = ""

    # Step 2: Layer 2 Guardrail (Post-LLM SQL AST/Regex check) + Self-Healing Execution
    for attempt in range(max_retries + 1):
        attempts_used = attempt + 1
        is_valid, cleaned_sql, validation_msg = validate_read_only_sql(raw_sql)
        final_sql = cleaned_sql

        if not is_valid:
            return {
                "success": False,
                "sql": final_sql,
                "dataframe": pd.DataFrame(),
                "summary": "",
                "error": validation_msg,
                "attempts": attempts_used,
            }

        df, exec_error = execute_read_query(final_sql)
        if not exec_error:
            result_df = df
            last_exec_error = ""
            break

        last_exec_error = exec_error
        if attempt < max_retries:
            raw_sql = _invoke_llm_with_fallback(
                SQL_FIX_PROMPT.format(
                    schema=schema_context,
                    question=question,
                    failed_sql=final_sql,
                    error_msg=exec_error,
                )
            )

    if last_exec_error:
        return {
            "success": False,
            "sql": final_sql,
            "dataframe": pd.DataFrame(),
            "summary": "",
            "error": f"SQL execution failed after {attempts_used} attempt(s): {last_exec_error}",
            "attempts": attempts_used,
        }

    # Step 3: Generate executive summary from query output
    table_preview = (
        result_df.head(25).to_string(index=False)
        if not result_df.empty
        else "No matching rows returned."
    )
    summary = _invoke_llm_with_fallback(
        INSIGHT_PROMPT.format(
            question=question,
            sql=final_sql,
            table_preview=table_preview,
        )
    )

    return {
        "success": True,
        "sql": final_sql,
        "dataframe": result_df,
        "summary": summary,
        "error": "",
        "attempts": attempts_used,
    }


if __name__ == "__main__":
    sample_q = "Show total revenue, total profit, and profit margin percentage by region, ordered from highest revenue to lowest."
    print(f"Question: {sample_q}\n")
    output = run_text_to_sql_agent(sample_q)

    if output["success"]:
        print(f"Generated SQL (Attempt {output['attempts']}):\n{output['sql']}\n")
        print("Query Results:")
        print(output["dataframe"].to_string(index=False))
        print(f"\nExecutive Summary:\n{output['summary']}")
    else:
        print("Error:", output["error"])