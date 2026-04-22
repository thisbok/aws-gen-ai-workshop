import boto3
import json
import logging
import os
import requests
import traceback
import uuid
from bedrock_agentcore import BedrockAgentCoreApp

from common.aws_config import AWSConfig
from common.cognito_token_manager import CognitoTokenManager
from common.sigv4_auth import get_sigv4_auth
from common.prompts import get_orchestrator_system_prompt
from datetime import datetime
from mcp.client.streamable_http import streamablehttp_client
from memory.short_term_memory import ShortTermMemoryHooks, create_orchestrator_short_term_memory
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from strands import Agent, tool
from strands.models import BedrockModel
from strands.tools.mcp.mcp_client import MCPClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

logger.info("Orchestrator agent initialized")

aws_config = AWSConfig(logger)
AWS_REGION = aws_config.get_region()

bedrock_client = boto3.client("bedrock-runtime")
bedrock_agent_runtime = boto3.client('bedrock-agent-runtime', region_name=AWS_REGION)

app = BedrockAgentCoreApp()
app = Starlette(app)
app = BedrockAgentCoreApp(CORSMiddleware(app=app, allow_origins=["*"], allow_headers=["*"], allow_methods=["*"]))

memory_id = None
memory_client = None
short_term_memory_id = None
short_term_memory_client = None
SHORT_TERM_MEMORY_NAME = "orchestrator_agent_stm"


def initialize_memory():
    global memory_id, memory_client, short_term_memory_id, short_term_memory_client
    try:
        if AWS_REGION:
            short_term_memory_id, short_term_memory_client = create_orchestrator_short_term_memory(
                logger, AWS_REGION, memory_name=SHORT_TERM_MEMORY_NAME
            )
            logger.info(f"✅ Short-term memory initialized: {short_term_memory_id}")
    except Exception as e:
        logger.warning(f"⚠️ Failed to initialize memory: {e}")


initialize_memory()


def is_knowledge_base_available() -> bool:
    """Check if Knowledge Base is deployed by probing the SSM parameter."""
    try:
        ssm = boto3.client("ssm", region_name=AWS_REGION)
        ssm.get_parameter(Name="/workshop/knowledge_base/kb_id")
        return True
    except Exception:
        return False


KB_AVAILABLE = is_knowledge_base_available()
logger.info(f"Knowledge Base available: {KB_AVAILABLE}")


def invoke_text2sql_agent(question: str, user_id: str) -> dict:
    """Invoke Text2SQL agent via HTTP API"""
    try:
        ssm_client = boto3.client("ssm", region_name=AWS_REGION)
        
        # Get Text2SQL agent configuration
        agent_arn = ssm_client.get_parameter(Name="/text2sql_agent/runtime/agent_arn")["Parameter"]["Value"]
        
        # Get Cognito token for authentication
        token_manager = CognitoTokenManager(secret_name="text2sql_agent/cognito/credentials")
        bearer_token = token_manager.get_fresh_token()
        
        # Build agent URL
        encoded_arn = agent_arn.replace(":", "%3A").replace("/", "%2F")
        agent_url = f"https://bedrock-agentcore.{AWS_REGION}.amazonaws.com/runtimes/{encoded_arn}/invocations?qualifier=DEFAULT"
        
        headers = {"authorization": f"Bearer {bearer_token}", "Content-Type": "application/json"}
        payload = {"prompt": question, "user_id": user_id}
        
        logger.info(f"Invoking Text2SQL agent with question: {question}")
        response = requests.post(agent_url, headers=headers, json=payload, timeout=180)
        response.raise_for_status()
        
        # Parse streaming response to extract text
        full_text = ""
        for line in response.text.split("\n"):
            if line.startswith("data: ") and "contentBlockDelta" in line:
                try:
                    data = json.loads(line[6:])
                    if "event" in data and "contentBlockDelta" in data["event"]:
                        text = data["event"]["contentBlockDelta"]["delta"].get("text", "")
                        full_text += text
                except:
                    pass
        
        logger.info(f"Text2SQL agent response received")
        return {"response": full_text, "question": question}
        
    except Exception as e:
        logger.error(f"Error invoking Text2SQL agent: {e}")
        return {"error": str(e)}


@tool
def query_data(question: str) -> dict:
    """
    Query the database using natural language. Converts questions to SQL and executes them.
    
    Use this tool for data queries like:
    - "Show me total sales by customer"
    - "What are the top 5 products by revenue?"
    - "List all pending orders"
    - "Which customers have spent more than $1000?"
    
    Args:
        question: Natural language question about the data
    
    Returns:
        Query results with generated SQL and data
    """
    return invoke_text2sql_agent(question, f"orchestrator_{uuid.uuid4().hex[:8]}")


@tool
def answer_general_questions(query):
    """Answer general questions using the workshop knowledge base"""
    try:
        ssm_client = boto3.client("ssm", region_name=AWS_REGION)
        kb_param = ssm_client.get_parameter(Name="/workshop/knowledge_base/kb_id")
        kb_id = kb_param["Parameter"]["Value"]
        
        retrieve_response = bedrock_agent_runtime.retrieve(
            knowledgeBaseId=kb_id,
            retrievalQuery={'text': query},
            retrievalConfiguration={'vectorSearchConfiguration': {'numberOfResults': 10}}
        )
        return retrieve_response
    except Exception as e:
        logger.error(f"Error in knowledge base query: {e}")
        return f"Error retrieving information: {e}"


@app.entrypoint
async def agent_invocation(payload, context):
    logger.info(f"Received payload: {payload}")

    prompt = payload.get("prompt", "No prompt found")
    customer_id = payload.get("customer_id", f"customer_{uuid.uuid4().hex[:8]}")
    session_id = payload.get("session_id", f"session_{datetime.now().strftime('%Y%m%d%H%M%S')}")

    try:
        ssm_client = boto3.client("ssm", region_name=AWS_REGION)
        
        # Get Gateway URL (Jira + GitHub via Gateway)
        gateway_url = ssm_client.get_parameter(Name="/agentcore_gateway/gateway_url")["Parameter"]["Value"]
        logger.info(f"Using Gateway URL (Jira + GitHub): {gateway_url}")

        global short_term_memory_id, short_term_memory_client
        if not short_term_memory_id or not short_term_memory_client:
            short_term_memory_id, short_term_memory_client = create_orchestrator_short_term_memory(
                logger, AWS_REGION, memory_name=SHORT_TERM_MEMORY_NAME
            )

    except Exception as e:
        logger.error(f"Setup error: {e}")
        yield {"type": "error", "error": f"Setup error: {e}"}
        return

    model_id = os.environ.get("BEDROCK_MODEL_ID", "global.anthropic.claude-sonnet-4-6")
    bedrock_model = BedrockModel(model_id=model_id, client=bedrock_client)

    # Gateway for Jira + GitHub MCP servers
    sigv4_auth = get_sigv4_auth(region=AWS_REGION)
    gateway_mcp_client = MCPClient(lambda: streamablehttp_client(gateway_url, auth=sigv4_auth))

    with gateway_mcp_client:
        try:
            logger.info("Connected to Gateway")

            # Get tools from Gateway (Jira + GitHub only, Text2SQL is now a separate agent)
            gateway_tools_all = gateway_mcp_client.list_tools_sync()
            # Filter out text2sql tools and internal search tool
            gateway_tools = [t for t in gateway_tools_all 
                          if t.tool_name != "x_amz_bedrock_agentcore_search" 
                          and not t.tool_name.startswith("text2sql")]
            
            logger.info(f"Found {len(gateway_tools)} Gateway tools (Jira + GitHub)")
            for gt in gateway_tools:
                logger.info(f"Gateway tool: {gt.tool_name}")

            # Local tools: query_data (Text2SQL agent) + conditionally knowledge base
            local_tools = [query_data]
            if KB_AVAILABLE:
                local_tools.append(answer_general_questions)
                logger.info("Knowledge Base tool enabled")
            else:
                logger.info("Knowledge Base not deployed, skipping answer_general_questions tool")
            tools = gateway_tools + local_tools
            logger.info(f"Total tools: {len(tools)} (Gateway: {len(gateway_tools)}, Local: {len(local_tools)})")

            # Build tool descriptions for system prompt
            tool_descriptions = []
            for t in gateway_tools:
                try:
                    props = t.get_display_properties()
                    tool_descriptions.append(f"{t.tool_name}: {json.dumps(props) if isinstance(props, dict) else props}")
                except:
                    tool_descriptions.append(f"{t.tool_name}: MCP tool")
            
            for t in local_tools:
                tool_descriptions.append(f"{t.__name__}: {t.__doc__ or 'No description'}")

            features = {
                "knowledge_base": KB_AVAILABLE,
                "opensearch_rag": any("search_documents" in str(getattr(t, 'tool_name', '')) for t in gateway_tools),
            }
            system_prompt = get_orchestrator_system_prompt(tool_descriptions, features=features)

            short_term_hooks = ShortTermMemoryHooks(
                memory_client=short_term_memory_client,
                memory_id=short_term_memory_id,
                actor_id=customer_id,
                session_id=session_id,
                logger=logger,
                conversation_turns=20,
            )

            agent = Agent(
                model=bedrock_model,
                system_prompt=system_prompt,
                tools=tools,
                hooks=[short_term_hooks],
            )
            logger.info("Agent created with Gateway (Jira+GitHub) + Text2SQL agent + Knowledge Base")

            stream = agent.stream_async(prompt)
            async for event in stream:
                yield event

        except Exception as e:
            logger.error(f"Error: {e}")
            logger.error(traceback.format_exc())
            yield {"type": "error", "error": str(e)}


if __name__ == "__main__":
    app.run()
