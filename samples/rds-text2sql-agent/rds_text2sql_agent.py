#!/usr/bin/env python3
"""
RDS Text2SQL Agent — Sample

Converts natural language queries to SQL and executes against Amazon RDS
(Aurora PostgreSQL / MySQL). Deployed as an AgentCore Runtime (HTTP protocol).

Usage:
  1. Copy this directory to packages/agentcore-agents/rds-text2sql-agent/
  2. Create CDK stack (see CUSTOMIZATION_GUIDE.md)
  3. Add invoke function + @tool in orchestrator_agent.py
"""

import boto3
import json
import logging
import os
from bedrock_agentcore import BedrockAgentCoreApp
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from strands import Agent, tool
from strands.models import BedrockModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

ssm_client = boto3.client("ssm")
bedrock_client = boto3.client("bedrock-runtime")
AWS_REGION = os.environ.get("AWS_DEFAULT_REGION", "ap-northeast-2")

app = BedrockAgentCoreApp()
app = Starlette(app)
app = BedrockAgentCoreApp(
    CORSMiddleware(app=app, allow_origins=["*"], allow_headers=["*"], allow_methods=["*"])
)


def get_config() -> dict:
    """Get RDS configuration from SSM Parameter Store."""
    tool_name = os.environ.get("TOOL_NAME", "rds_text2sql_agent")
    try:
        response = ssm_client.get_parameters(
            Names=[
                f"/{tool_name}/config/rds_host",
                f"/{tool_name}/config/rds_port",
                f"/{tool_name}/config/rds_database",
                f"/{tool_name}/config/rds_secret_arn",
            ],
            WithDecryption=True,
        )
        return {p["Name"].split("/")[-1]: p["Value"] for p in response["Parameters"]}
    except Exception as e:
        logger.error(f"Config error: {e}")
        return {}


def get_db_connection():
    """Create database connection using RDS credentials from Secrets Manager."""
    config = get_config()
    secrets_client = boto3.client("secretsmanager", region_name=AWS_REGION)
    secret = json.loads(
        secrets_client.get_secret_value(SecretId=config["rds_secret_arn"])["SecretString"]
    )

    # PostgreSQL example (change to mysql.connector for MySQL)
    import psycopg2

    return psycopg2.connect(
        host=config.get("rds_host", "localhost"),
        port=int(config.get("rds_port", "5432")),
        database=config.get("rds_database", "workshop"),
        user=secret["username"],
        password=secret["password"],
    )


def execute_query(sql: str) -> dict:
    """Execute SQL query against RDS and return results."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            if cur.description:
                columns = [desc[0] for desc in cur.description]
                rows = cur.fetchall()
                return {"columns": columns, "rows": [list(r) for r in rows], "row_count": len(rows)}
            return {"message": "Query executed successfully", "rowcount": cur.rowcount}
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def get_schema() -> str:
    """Get database schema for LLM context."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            # PostgreSQL: list tables and columns
            cur.execute("""
                SELECT table_name, column_name, data_type
                FROM information_schema.columns
                WHERE table_schema = 'public'
                ORDER BY table_name, ordinal_position
            """)
            rows = cur.fetchall()
            tables = {}
            for table, col, dtype in rows:
                tables.setdefault(table, []).append(f"{col} ({dtype})")
            return "\n\n".join(
                f"Table: {t}\nColumns: {', '.join(cols)}" for t, cols in tables.items()
            )
    finally:
        conn.close()


@tool
def query_rds_database(natural_language_query: str) -> dict:
    """
    Convert natural language to SQL and execute against the RDS database.

    Use this tool for data queries like:
    - "Show me all users who signed up this month"
    - "What is the total revenue by product category?"
    - "List the top 10 customers by order count"

    Args:
        natural_language_query: Natural language description of what data to retrieve

    Returns:
        Query results with generated SQL and data
    """
    schema = get_schema()
    model_id = os.environ.get("BEDROCK_MODEL_ID", "global.anthropic.claude-sonnet-4-6")

    prompt = f"""Convert this natural language query to SQL.

Database Schema:
{schema}

Natural Language Query: {natural_language_query}

Generate only the SQL query without explanation. Use standard PostgreSQL syntax."""

    response = bedrock_client.invoke_model(
        modelId=model_id,
        body=json.dumps({
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 1000,
            "messages": [{"role": "user", "content": prompt}],
        }),
    )
    result = json.loads(response["body"].read())
    sql = result["content"][0]["text"].strip().replace("```sql", "").replace("```", "").strip()

    logger.info(f"Generated SQL: {sql}")
    query_result = execute_query(sql)

    return {
        "natural_language_query": natural_language_query,
        "generated_sql": sql,
        **query_result,
    }


@tool
def list_rds_tables() -> dict:
    """List all available tables in the RDS database."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT table_name FROM information_schema.tables
                WHERE table_schema = 'public' ORDER BY table_name
            """)
            return {"tables": [r[0] for r in cur.fetchall()]}
    finally:
        conn.close()


SYSTEM_PROMPT = """You are an RDS Text2SQL Agent that helps users query relational databases using natural language.

Your capabilities:
1. Convert natural language questions to SQL queries
2. Execute SQL queries against the RDS database
3. List available tables in the database

When a user asks a data question:
1. Use query_rds_database to convert and execute the query
2. Present results clearly
3. If the query fails, explain the error"""


@app.entrypoint
async def agent_invocation(payload, context):
    """Handler for agent invocation from orchestrator."""
    prompt = payload.get("prompt", payload.get("question", ""))
    if not prompt:
        yield {"type": "error", "error": "No prompt provided"}
        return

    try:
        model_id = os.environ.get("BEDROCK_MODEL_ID", "global.anthropic.claude-sonnet-4-6")
        bedrock_model = BedrockModel(model_id=model_id, client=bedrock_client)
        agent = Agent(
            model=bedrock_model,
            system_prompt=SYSTEM_PROMPT,
            tools=[query_rds_database, list_rds_tables],
        )
        stream = agent.stream_async(prompt)
        async for event in stream:
            yield event
    except Exception as e:
        logger.error(f"Error: {e}")
        yield {"type": "error", "error": str(e)}


if __name__ == "__main__":
    app.run()
