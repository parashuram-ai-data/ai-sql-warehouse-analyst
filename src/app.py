import streamlit as st
import pandas as pd

from database import init_and_seed_warehouse, get_schema_context
from sql_agent import run_text_to_sql_agent

st.set_page_config(
    page_title="AI SQL & Data Warehouse Analyst",
    page_icon="📊",
    layout="wide",
)

# Ensure Gold-layer Star Schema exists on first load
init_and_seed_warehouse()

# --- Sidebar: Star Schema Inspector & Sample Prompts ---
with st.sidebar:
    st.header("🏢 Gold Data Warehouse")
    st.caption("Local SQLite Star Schema (3 Dimensions + 1 Fact Table)")

    if st.button("🔄 Reset & Re-Seed Warehouse", use_container_width=True):
        init_and_seed_warehouse(force_reset=True)
        st.success("Warehouse reset to clean seed state.")

    with st.expander("📐 Inspect Live Star Schema DDL", expanded=False):
        st.code(get_schema_context(), language="sql")

    st.divider()
    st.subheader("💡 Quick Executive Questions")
    preset_questions = [
        "Show total revenue, total profit, and profit margin percentage by region, ordered from highest revenue to lowest.",
        "Which top 3 customers generated the highest total profit, and what industry are they in?",
        "Compare total revenue and units sold across product categories (Generative AI vs Data Engineering vs Governance).",
        "Show monthly revenue trend across 2026 ordered chronologically by month.",
        "DROP TABLE fact_sales;",
    ]
    for q in preset_questions:
        if st.button(q, key=f"preset_{hash(q)}", use_container_width=True):
            st.session_state["active_question"] = q

# --- Main Workspace ---
st.title("📊 AI SQL & Data Warehouse Analyst")
st.markdown(
    "Ask business questions in plain English against an enterprise **Gold-layer Star Schema**. "
    "The agent generates validated read-only SQL, self-heals syntax errors, and summarizes insights."
)

default_q = st.session_state.get(
    "active_question",
    "Show total revenue, total profit, and profit margin percentage by region, ordered from highest revenue to lowest.",
)

user_question = st.text_input(
    "Business Question:",
    value=default_q,
    placeholder="e.g., What is the total revenue by industry and customer tier?",
)

run_clicked = st.button("🚀 Run Analysis", type="primary")

if run_clicked and user_question.strip():
    with st.spinner("Generating SQL, validating guardrails, and querying Gold warehouse..."):
        result = run_text_to_sql_agent(user_question.strip())

    if not result["success"]:
        st.error(f"Query Blocked / Failed: {result['error']}")
        if result["sql"]:
            with st.expander("Inspect Rejected / Failed SQL"):
                st.code(result["sql"], language="sql")
    else:
        # 1. Executive Summary Banner
        st.subheader("🧠 Executive Insight")
        st.info(result["summary"])

        # 2. Generated SQL & Self-Healing Telemetry
        col_sql, col_meta = st.columns([4, 1])
        with col_sql:
            with st.expander("🔍 View Validated Read-Only SQL Query", expanded=True):
                st.code(result["sql"], language="sql")
        with col_meta:
            st.metric("Execution Attempts", result["attempts"])
            st.metric("Rows Returned", len(result["dataframe"]))

        df: pd.DataFrame = result["dataframe"]

        if df.empty:
            st.warning("Query executed cleanly but returned 0 rows.")
        else:
            # 3. Data Table + Auto-Visualization
            tab_data, tab_chart = st.tabs(["📋 Result Table", "📈 Auto-Chart"])

            with tab_data:
                st.dataframe(df, use_container_width=True, hide_index=True)
                csv_bytes = df.to_csv(index=False).encode("utf-8")
                st.download_button(
                    label="⬇️ Download Results (CSV)",
                    data=csv_bytes,
                    file_name="warehouse_query_results.csv",
                    mime="text/csv",
                )

            with tab_chart:
                text_cols = df.select_dtypes(include=["object", "string"]).columns.tolist()
                num_cols = df.select_dtypes(include=["number"]).columns.tolist()

                if text_cols and num_cols and len(df) > 1:
                    x_col = st.selectbox("X-Axis (Category / Time):", text_cols, index=0)
                    y_cols = st.multiselect(
                        "Y-Axis (Metrics):",
                        num_cols,
                        default=[num_cols[0]],
                    )
                    if y_cols:
                        chart_df = df.set_index(x_col)[y_cols]
                        st.bar_chart(chart_df)
                else:
                    st.caption(
                        "Auto-chart requires at least 2 rows with both a category/date column and a numeric metric."
                    )