#!/usr/bin/env python3
"""
Text2SQL Agent - Natural language to SQL conversion with Aurora PostgreSQL

Receives requests from orchestrator agent via invoke API, converts natural language
to SQL using Bedrock, executes against Aurora PostgreSQL via SQLAlchemy, and returns results.
"""

import boto3
import json
import logging
import os
import time
from bedrock_agentcore import BedrockAgentCoreApp
from sqlalchemy import create_engine, inspect, text
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from strands import Agent, tool
from strands.models import BedrockModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

ssm_client = boto3.client("ssm")
secrets_client = boto3.client("secretsmanager")
bedrock_client = boto3.client("bedrock-runtime")

AWS_REGION = os.environ.get("AWS_DEFAULT_REGION", "ap-northeast-2")

app = BedrockAgentCoreApp()
app = Starlette(app)
app = BedrockAgentCoreApp(CORSMiddleware(app=app, allow_origins=["*"], allow_headers=["*"], allow_methods=["*"]))

_engine = None


def get_db_engine():
    """Create SQLAlchemy engine from SSM parameters and Secrets Manager."""
    global _engine
    if _engine is not None:
        return _engine

    tool_name = os.environ.get("TOOL_NAME", "text2sql_agent")
    response = ssm_client.get_parameters(
        Names=[
            f"/{tool_name}/config/db_host",
            f"/{tool_name}/config/db_port",
            f"/{tool_name}/config/db_name",
            f"/{tool_name}/config/db_secret_arn",
        ],
        WithDecryption=True,
    )
    params = {p["Name"].split("/")[-1]: p["Value"] for p in response["Parameters"]}

    secret = json.loads(
        secrets_client.get_secret_value(SecretId=params["db_secret_arn"])["SecretString"]
    )

    db_engine_type = os.environ.get("DB_ENGINE", "postgresql")
    if db_engine_type == "postgresql":
        driver = "postgresql+psycopg2"
    elif db_engine_type == "mysql":
        driver = "mysql+pymysql"
    else:
        driver = db_engine_type

    url = f"{driver}://{secret['username']}:{secret['password']}@{params['db_host']}:{params['db_port']}/{params['db_name']}"
    _engine = create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=2)
    logger.info(f"Database engine created: {params['db_host']}:{params['db_port']}/{params['db_name']}")
    return _engine


def execute_sql(sql: str) -> dict:
    """Execute SQL and return results."""
    start_time = time.time()
    engine = get_db_engine()
    with engine.connect() as conn:
        result = conn.execute(text(sql))
        if result.returns_rows:
            columns = list(result.keys())
            rows = [list(row) for row in result.fetchall()]
            return {
                "columns": columns,
                "results": rows,
                "row_count": len(rows),
                "execution_time_ms": int((time.time() - start_time) * 1000),
            }
        return {
            "columns": [],
            "results": [],
            "row_count": result.rowcount,
            "execution_time_ms": int((time.time() - start_time) * 1000),
        }


def get_full_schema() -> str:
    """Get schema context for all tables using SQLAlchemy inspect."""
    engine = get_db_engine()
    inspector = inspect(engine)
    schema_parts = []
    for table_name in inspector.get_table_names():
        columns = inspector.get_columns(table_name)
        col_descs = [f"{c['name']} {c['type']}" for c in columns]
        pk = inspector.get_pk_constraint(table_name)
        pk_cols = pk.get("constrained_columns", []) if pk else []
        fks = inspector.get_foreign_keys(table_name)
        fk_descs = [f"FK: {', '.join(fk['constrained_columns'])} → {fk['referred_table']}({', '.join(fk['referred_columns'])})" for fk in fks]
        parts = [f"Table: {table_name}", f"  Columns: {', '.join(col_descs)}"]
        if pk_cols:
            parts.append(f"  PK: {', '.join(pk_cols)}")
        if fk_descs:
            parts.extend(f"  {fk}" for fk in fk_descs)
        schema_parts.append("\n".join(parts))
    return "\n\n".join(schema_parts)


@tool
def query_database(natural_language_query: str) -> dict:
    """
    Convert natural language to SQL and execute against the database.

    Args:
        natural_language_query: Natural language description of what data to retrieve

    Returns:
        Query results with generated SQL, columns, and data
    """
    schema = get_full_schema()

    prompt = f"""Convert this natural language query to SQL.

Database Schema:
{schema}

Natural Language Query: {natural_language_query}

Rules:
- Generate only the SQL query without explanation
- Use standard PostgreSQL syntax
- Use proper JOINs when multiple tables are needed
- Use Korean column aliases for readability (e.g., AS "회원명")
- Only generate SELECT queries (no INSERT, UPDATE, DELETE, DROP, etc.)
- Limit results to 100 rows maximum"""

    model_id = os.environ.get("BEDROCK_MODEL_ID", "global.anthropic.claude-sonnet-4-6")
    response = bedrock_client.invoke_model(
        modelId=model_id,
        body=json.dumps({
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 1000,
            "messages": [{"role": "user", "content": prompt}],
        }),
    )
    result = json.loads(response["body"].read())
    sql_query = result["content"][0]["text"].strip()
    sql_query = sql_query.replace("```sql", "").replace("```", "").strip()

    logger.info(f"Generated SQL: {sql_query}")

    upper = sql_query.upper().lstrip()
    if not upper.startswith("SELECT") and not upper.startswith("WITH"):
        return {"error": "Only SELECT queries are allowed", "generated_sql": sql_query}

    query_result = execute_sql(sql_query)

    return {
        "natural_language_query": natural_language_query,
        "generated_sql": sql_query,
        "columns": query_result["columns"],
        "results": query_result["results"],
        "row_count": query_result["row_count"],
        "execution_time_ms": query_result["execution_time_ms"],
    }


@tool
def list_available_tables() -> dict:
    """List all available tables in the database with row counts."""
    engine = get_db_engine()
    inspector = inspect(engine)
    tables = []
    with engine.connect() as conn:
        for table_name in inspector.get_table_names():
            count = conn.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar()
            tables.append({"name": table_name, "row_count": count})
    return {"tables": tables}


@tool
def get_table_info(table_name: str) -> dict:
    """
    Get detailed schema information for a specific table.

    Args:
        table_name: Name of the table to inspect

    Returns:
        Table schema with columns, types, primary keys, and foreign keys
    """
    engine = get_db_engine()
    inspector = inspect(engine)
    if table_name not in inspector.get_table_names():
        return {"error": f"Table '{table_name}' not found"}

    columns = [{"name": c["name"], "type": str(c["type"]), "nullable": c["nullable"]} for c in inspector.get_columns(table_name)]
    pk = inspector.get_pk_constraint(table_name)
    fks = [{"columns": fk["constrained_columns"], "references": f"{fk['referred_table']}({', '.join(fk['referred_columns'])})"} for fk in inspector.get_foreign_keys(table_name)]

    with engine.connect() as conn:
        row_count = conn.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar()
        sample = conn.execute(text(f'SELECT * FROM "{table_name}" LIMIT 3'))
        sample_rows = [dict(row._mapping) for row in sample]

    return {
        "table": table_name,
        "columns": columns,
        "primary_key": pk.get("constrained_columns", []) if pk else [],
        "foreign_keys": fks,
        "row_count": row_count,
        "sample_rows": sample_rows,
    }


SYSTEM_PROMPT = """You are a Text2SQL Agent that helps users query a PostgreSQL database using natural language.

Your capabilities:
1. Convert natural language questions to SQL queries and execute them
2. List available tables and their schemas
3. Show sample data from tables

Database contains Korean e-commerce data:
- members (회원정보): 이름, 이메일, 등급(STANDARD/GOLD/VIP), 포인트
- products (상품정보): 이름, 카테고리, 가격, 재고
- orders (주문정보): 회원ID, 주문일, 금액, 상태, 결제수단
- order_items (주문상세): 주문ID, 상품ID, 수량, 단가
- sales_monthly (월별매출): 연월, 매출, 주문수, 신규회원수

When a user asks a data question:
1. Use query_database to convert their question to SQL and execute it
2. Present the results clearly in a table format
3. If the query fails, explain the error and suggest corrections

Example queries users might ask:
- "VIP 회원의 총 주문 금액은?"
- "카테고리별 매출 순위를 보여줘"
- "최근 3개월 매출 추이는?"
- "가장 많이 팔린 상품 top 5는?"

Always be helpful and explain the SQL you generated if asked."""


@app.entrypoint
async def agent_invocation(payload, context):
    """Handler for agent invocation from orchestrator"""
    logger.info(f"Received payload: {payload}")

    prompt = payload.get("prompt", payload.get("question", ""))
    user_id = payload.get("user_id", payload.get("customer_id", "unknown"))

    if not prompt:
        yield {"type": "error", "error": "No prompt/question provided in payload"}
        return

    logger.info(f"Processing query for user {user_id}: {prompt}")

    try:
        bedrock_model = BedrockModel(model_id="global.anthropic.claude-sonnet-4-6", client=bedrock_client)

        agent = Agent(
            model=bedrock_model,
            system_prompt=SYSTEM_PROMPT,
            tools=[query_database, list_available_tables, get_table_info],
        )

        stream = agent.stream_async(prompt)
        async for event in stream:
            yield event

    except Exception as e:
        logger.error(f"Error processing request: {e}")
        yield {"type": "error", "error": str(e)}


if __name__ == "__main__":
    app.run()
