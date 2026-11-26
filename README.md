# 📊 AI SQL & Data Warehouse Analyst (Text-to-SQL Agent)

An enterprise-grade **Text-to-SQL & Business Intelligence Agent** built on a local **Gold-layer Star Schema** (`fact_sales`, `dim_customers`, `dim_products`, `dim_regions`). Users ask business questions in plain English; the agent inspects live DDL schemas, enforces dual-layer read-only SQL security guardrails, self-heals syntax errors automatically, visualizes metrics, and generates executive insights.

---

## 🏗️ Architecture & Key Features

* **Gold-Layer Star Schema (`src/database.py`):** Models an enterprise Medallion Gold data warehouse in SQLite with foreign-key enforcement across 3 dimension tables (`dim_regions`, `dim_customers`, `dim_products`) and 1 fact table (`fact_sales`).
* **Dual-Layer Read-Only Guardrails (`src/sql_validator.py` & `src/sql_agent.py`):**
  * **Layer 1 (Pre-LLM Input Guardrail):** Immediately blocks destructive SQL commands (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `TRUNCATE`) in user input before invoking the LLM.
  * **Layer 2 (Post-LLM SQL Validation):** Enforces single-statement `SELECT` or `WITH` (CTE) execution, strips comments, blocks stacked SQL injection (`;`), and scans whole-word boundaries for forbidden DDL/DML keywords.
* **Self-Healing SQL Generation Loop (`src/sql_agent.py`):** Extracts live `CREATE TABLE` DDL + sample rows dynamically, generates SQLite queries via Gemini Flash (`gemini-3.6-flash` with fallback to `gemini-3.5-flash-lite`), and automatically feeds SQLite execution errors back to the LLM to self-correct (`max_retries=2`).
* **Interactive Analytics UI (`src/app.py`):** Streamlit workspace featuring live schema inspection, validated SQL transparency, execution retry telemetry, CSV exports, auto-generated bar charts, and plain-English executive summaries.

---

## 📂 Project Structure

```text
ai-sql-warehouse-analyst/
├── data/                   # Local SQLite Gold warehouse (ignored in Git)
├── src/
│   ├── __init__.py
│   ├── database.py         # Gold Star Schema creation, seeding & DDL extraction
│   ├── sql_validator.py    # Read-only SQL regex & statement security guardrails
│   ├── sql_agent.py        # Self-healing Text-to-SQL pipeline & insight generator
│   └── app.py              # Streamlit interactive BI & analytics dashboard
├── .env.example            # Environment variable template
├── .gitignore              # Excludes venv/, .env, __pycache__/, and *.db
├── requirements.txt        # Python dependencies
└── README.md