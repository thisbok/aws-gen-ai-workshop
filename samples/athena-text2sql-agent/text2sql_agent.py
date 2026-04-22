#!/usr/bin/env python3
"""
Text2SQL Agent - Strands Agent for natural language to SQL conversion

Receives requests from orchestrator agent via invoke API, converts natural language
to SQL, executes against Athena, and returns results.
"""

import boto3
import json
import logging
import os
import time
from bedrock_agentcore import BedrockAgentCoreApp
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from strands import Agent, tool
from strands.models import BedrockModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize AWS clients
ssm_client = boto3.client("ssm")
athena_client = boto3.client("athena")
bedrock_client = boto3.client("bedrock-runtime")

# Get region
AWS_REGION = os.environ.get("AWS_DEFAULT_REGION", "ap-northeast-2")

app = BedrockAgentCoreApp()
app = Starlette(app)
app = BedrockAgentCoreApp(CORSMiddleware(app=app, allow_origins=["*"], allow_headers=["*"], allow_methods=["*"]))


def get_config():
    """Get configuration from Parameter Store"""
    tool_name = os.environ.get("TOOL_NAME", "text2sql_agent")
    try:
        response = ssm_client.get_parameters(
            Names=[
                f"/{tool_name}/config/athena_workgroup",
                f"/{tool_name}/config/athena_database",
                f"/{tool_name}/config/s3_output_location",
            ],
            WithDecryption=True,
        )
        return {param["Name"].split("/")[-1]: param["Value"] for param in response["Parameters"]}
    except Exception as e:
        logger.error(f"Error getting config: {e}")
        return {"athena_workgroup": "primary", "athena_database": "workshop_db", "s3_output_location": ""}


def execute_athena_query(query: str, database: str, output_location: str, workgroup: str, skip_header: bool = True) -> dict:
    """Execute Athena query and return results"""
    start_time = time.time()
    try:
        response = athena_client.start_query_execution(
            QueryString=query,
            QueryExecutionContext={"Database": database},
            ResultConfiguration={"OutputLocation": output_location},
            WorkGroup=workgroup,
        )
        query_execution_id = response["QueryExecutionId"]

        while True:
            status = athena_client.get_query_execution(QueryExecutionId=query_execution_id)
            state = status["QueryExecution"]["Status"]["State"]
            if state in ["SUCCEEDED", "FAILED", "CANCELLED"]:
                break
            time.sleep(0.5)

        if state != "SUCCEEDED":
            reason = status["QueryExecution"]["Status"].get("StateChangeReason", "Unknown")
            raise Exception(f"Query failed: {state} - {reason}")

        results = athena_client.get_query_results(QueryExecutionId=query_execution_id)
        rows = []
        start_index = 1 if skip_header else 0
        for row in results["ResultSet"]["Rows"][start_index:]:
            rows.append([col.get("VarCharValue", "") for col in row["Data"]])

        return {"results": rows, "row_count": len(rows), "execution_time_ms": int((time.time() - start_time) * 1000)}
    except Exception as e:
        logger.error(f"Error executing query: {e}")
        raise


def get_table_schema(database: str, config: dict) -> str:
    """Get schema context for all tables"""
    try:
        tables_result = execute_athena_query("SHOW TABLES", database, config.get("s3_output_location"), config.get("athena_workgroup", "primary"), skip_header=False)
        schema_parts = []
        for table_row in tables_result["results"]:
            table_name = table_row[0]
            desc_result = execute_athena_query(f"DESCRIBE {table_name}", database, config.get("s3_output_location"), config.get("athena_workgroup", "primary"), skip_header=False)
            columns = []
            for row in desc_result["results"]:
                if len(row) >= 1 and row[0]:
                    parts = row[0].split("\t")
                    if len(parts) >= 2:
                        columns.append(f"{parts[0].strip()} {parts[1].strip()}")
            schema_parts.append(f"Table: {table_name}\nColumns: {', '.join(columns)}")
        return "\n\n".join(schema_parts)
    except Exception as e:
        logger.error(f"Error getting schema: {e}")
        return "No schema available"


@tool
def query_database(natural_language_query: str) -> dict:
    """
    Convert natural language to SQL and execute against the database.
    
    Args:
        natural_language_query: Natural language description of what data to retrieve
    
    Returns:
        Query results with generated SQL and data
    """
    config = get_config()
    database = config.get("athena_database", "workshop_db")
    
    # Get schema context
    schema = get_table_schema(database, config)
    
    # Generate SQL using Bedrock
    prompt = f"""Convert this natural language query to SQL.

Database Schema:
{schema}

Natural Language Query: {natural_language_query}

Generate only the SQL query without explanation. Use standard SQL syntax compatible with Athena/Presto."""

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
    sql_query = result["content"][0]["text"].strip().replace("```sql", "").replace("```", "").strip()
    
    logger.info(f"Generated SQL: {sql_query}")
    
    # Execute query
    query_result = execute_athena_query(sql_query, database, config.get("s3_output_location"), config.get("athena_workgroup", "primary"))
    
    return {
        "natural_language_query": natural_language_query,
        "generated_sql": sql_query,
        "results": query_result["results"],
        "row_count": query_result["row_count"],
        "execution_time_ms": query_result["execution_time_ms"],
    }


@tool
def list_available_tables() -> dict:
    """List all available tables in the database"""
    config = get_config()
    database = config.get("athena_database", "workshop_db")
    result = execute_athena_query("SHOW TABLES", database, config.get("s3_output_location"), config.get("athena_workgroup", "primary"), skip_header=False)
    return {"database": database, "tables": [row[0] for row in result["results"]]}


@tool
def get_table_info(table_name: str) -> dict:
    """Get schema information for a specific table"""
    config = get_config()
    database = config.get("athena_database", "workshop_db")
    result = execute_athena_query(f"DESCRIBE {table_name}", database, config.get("s3_output_location"), config.get("athena_workgroup", "primary"), skip_header=False)
    columns = []
    for row in result["results"]:
        if len(row) >= 1 and row[0]:
            parts = row[0].split("\t")
            if len(parts) >= 2:
                columns.append({"name": parts[0].strip(), "type": parts[1].strip()})
    return {"table": table_name, "columns": columns}


SYSTEM_PROMPT = """You are a Text2SQL Agent that helps users query databases using natural language.

Your capabilities:
1. Convert natural language questions to SQL queries
2. Execute SQL queries against the database
3. List available tables and their schemas
4. Return query results in a clear format

When a user asks a data question:
1. Use query_database tool to convert their question to SQL and execute it
2. Present the results clearly
3. If the query fails, explain the error and suggest corrections

Available tables are in the workshop_db database with customer, order, product, and order_items data.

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
