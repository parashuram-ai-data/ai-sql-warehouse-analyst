import re
from typing import Tuple

# Mutating or database-admin keywords forbidden in read-only analytics mode
FORBIDDEN_KEYWORDS = (
    "DROP",
    "DELETE",
    "UPDATE",
    "INSERT",
    "ALTER",
    "TRUNCATE",
    "REPLACE",
    "CREATE",
    "ATTACH",
    "DETACH",
    "PRAGMA",
    "VACUUM",
    "GRANT",
    "REVOKE",
)


def clean_sql_output(raw_sql: str) -> str:
    """Strips markdown code fences and trims whitespace from LLM-generated SQL."""
    cleaned = re.sub(r"```(?:sql)?|```", "", raw_sql, flags=re.IGNORECASE).strip()
    # Remove a single trailing semicolon if present
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    return cleaned


def validate_read_only_sql(raw_sql: str) -> Tuple[bool, str, str]:
    """
    Validates that generated SQL is a single, safe, read-only SELECT/CTE query.

    Returns:
        (is_valid, cleaned_sql, reason_message)
    """
    cleaned = clean_sql_output(raw_sql)

    if not cleaned:
        return False, "", "Generated SQL query is empty."

    # 1. Block multi-statement SQL injection (e.g., 'SELECT 1; DROP TABLE fact_sales')
    if ";" in cleaned:
        return False, cleaned, "Security block: Multiple SQL statements are not permitted."

    # 2. Strip SQL comments before inspecting structure and keywords
    no_comments = re.sub(r"--.*?$", "", cleaned, flags=re.MULTILINE)
    no_comments = re.sub(r"/\*.*?\*/", "", no_comments, flags=re.DOTALL).strip()

    # 3. Require query to begin strictly with SELECT or WITH (Common Table Expression)
    if not re.match(r"^(SELECT|WITH)\b", no_comments, flags=re.IGNORECASE):
        return (
            False,
            cleaned,
            "Security block: Only read-only SELECT or WITH (CTE) queries are allowed.",
        )

    # 4. Scan for forbidden write/DDL keywords using whole-word boundaries
    for kw in FORBIDDEN_KEYWORDS:
        if re.search(rf"\b{kw}\b", no_comments, flags=re.IGNORECASE):
            return (
                False,
                cleaned,
                f"Security block: Forbidden SQL keyword '{kw}' detected.",
            )

    return True, cleaned, "Valid read-only SQL query."


if __name__ == "__main__":
    # Quick security self-test
    test_cases = [
        "```sql\nSELECT region_name, SUM(total_revenue) FROM fact_sales f JOIN dim_customers c ON f.customer_id = c.customer_id JOIN dim_regions r ON c.region_id = r.region_id GROUP BY region_name;\n```",
        "DROP TABLE fact_sales;",
        "SELECT * FROM fact_sales; DELETE FROM dim_customers;",
        "WITH top_prod AS (SELECT product_id FROM fact_sales) SELECT * FROM top_prod",
    ]

    for idx, sql in enumerate(test_cases, 1):
        valid, clean_q, msg = validate_read_only_sql(sql)
        status = "PASS" if valid else "BLOCKED"
        print(f"Test {idx} [{status}]: {msg}")