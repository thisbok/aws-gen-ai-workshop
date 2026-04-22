#!/usr/bin/env python3

import os
from pathlib import Path
from dotenv import load_dotenv
import aws_cdk as cdk
from src.stacks.orchestrator_agent_stack import OrchestratorAgentCoreStack
from src.stacks.jira_mcp_stack import JiraMcpAgentCoreStack
from src.stacks.github_mcp_stack import GitHubMcpAgentCoreStack
from src.stacks.text2sql_agent_stack import Text2SqlAgentStack
from src.stacks.knowledge_base_stack import KnowledgeBaseStack
from src.stacks.agentcore_gateway_stack import AgentCoreGatewayStack
from src.stacks.embedding_pipeline_stack import EmbeddingPipelineStack
from src.stacks.chatbot_ui_stack import ChatbotUiStack

# Load environment variables from .env file
env_path = Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)


def is_enabled(env_var: str, default: bool = False) -> bool:
    """Read a boolean feature flag from environment."""
    return os.getenv(env_var, str(default)).lower() in ("true", "1", "yes")


# Feature flags
ENABLE_EMBEDDING_PIPELINE = is_enabled("ENABLE_EMBEDDING_PIPELINE", False)
ENABLE_OPENSEARCH_MCP = is_enabled("ENABLE_OPENSEARCH_MCP", False)
ENABLE_KNOWLEDGE_BASE = is_enabled("ENABLE_KNOWLEDGE_BASE", True)

# Dependency validation
if ENABLE_OPENSEARCH_MCP and not ENABLE_EMBEDDING_PIPELINE:
    raise ValueError(
        "ENABLE_OPENSEARCH_MCP=true requires ENABLE_EMBEDDING_PIPELINE=true. "
        "The OpenSearch MCP server needs the OpenSearch collection created by the embedding pipeline."
    )


app = cdk.App()

# Resolve deployment environment from CDK_DEFAULT or AWS env vars
cdk_env = cdk.Environment(
    account=os.environ.get("CDK_DEFAULT_ACCOUNT", os.environ.get("AWS_ACCOUNT_ID")),
    region=os.environ.get("CDK_DEFAULT_REGION", os.environ.get("AWS_DEFAULT_REGION", "ap-northeast-2")),
)

# --- Always-on stacks ---

orchestrator_agent_stack = OrchestratorAgentCoreStack(
    app, "AgentCoreWorkshopOrchestratorAgent", description="Orchestrator Agent for AgentCore MCP Workshop", env=cdk_env
)

jira_mcp_stack = JiraMcpAgentCoreStack(
    app, "AgentCoreWorkshopJiraMcp", description="Jira MCP Server for AgentCore MCP Workshop", env=cdk_env
)

github_mcp_stack = GitHubMcpAgentCoreStack(
    app, "AgentCoreWorkshopGitHubMcp", description="GitHub MCP Server for AgentCore MCP Workshop", env=cdk_env
)

text2sql_agent_stack = Text2SqlAgentStack(
    app, "AgentCoreWorkshopText2SqlAgent", description="Text2SQL Strands Agent for AgentCore Workshop", env=cdk_env
)

# --- Optional: Knowledge Base ---

knowledge_base_stack = None
if ENABLE_KNOWLEDGE_BASE:
    knowledge_base_stack = KnowledgeBaseStack(
        app, "WorkshopKnowledgeBase", description="Bedrock Knowledge Base with Web Crawler for Workshop", env=cdk_env
    )

# --- Optional: Embedding Pipeline ---

embedding_pipeline_stack = None
if ENABLE_EMBEDDING_PIPELINE:
    embedding_pipeline_stack = EmbeddingPipelineStack(
        app, "WorkshopEmbeddingPipeline",
        description="Document embedding pipeline with S3, OpenSearch Serverless, and Lambda",
        orchestrator_user_pool=orchestrator_agent_stack.user_pool,
        orchestrator_user_pool_client=orchestrator_agent_stack.user_pool_client,
        env=cdk_env,
    )

# --- Optional: OpenSearch MCP ---

opensearch_mcp_stack = None
if ENABLE_OPENSEARCH_MCP:
    from src.stacks.opensearch_mcp_stack import OpenSearchMcpAgentCoreStack

    ep_context = app.node.try_get_context("embedding-pipeline") or {}
    collection_name = ep_context.get("tool-name", "embedding_pipeline").replace("_", "-")
    index_name = ep_context.get("index-name", "documents")
    embedding_model_id = ep_context.get("embedding-model-id", "amazon.titan-embed-text-v2:0")

    opensearch_mcp_stack = OpenSearchMcpAgentCoreStack(
        app, "AgentCoreWorkshopOpenSearchMcp",
        description="OpenSearch MCP Server for document RAG search", env=cdk_env,
        opensearch_endpoint=embedding_pipeline_stack.collection_endpoint,
        opensearch_collection_arn=embedding_pipeline_stack.collection_arn,
        opensearch_collection_name=collection_name,
        opensearch_index=index_name,
        embedding_model_id=embedding_model_id,
    )

# --- Gateway (always on, with optional OpenSearch target) ---

gateway_stack = AgentCoreGatewayStack(
    app, "AgentCoreWorkshopGateway",
    description="AgentCore Gateway for MCP Servers", env=cdk_env,
    jira_mcp_stack=jira_mcp_stack,
    github_mcp_stack=github_mcp_stack,
    opensearch_mcp_stack=opensearch_mcp_stack,
)

# --- Chatbot UI ---

ui_context = app.node.try_get_context("chatbot-ui") or {}

chatbot_ui_stack = ChatbotUiStack(
    app, "WorkshopChatbotUi",
    description="Chatbot UI with CloudFront hosting", env=cdk_env,
    orchestrator_runtime_arn=orchestrator_agent_stack.runtime.agent_runtime_arn,
    cognito_user_pool_id=orchestrator_agent_stack.user_pool.user_pool_id,
    cognito_client_id=orchestrator_agent_stack.user_pool_client.user_pool_client_id,
    identity_pool_id=embedding_pipeline_stack.identity_pool.ref if embedding_pipeline_stack else "",
    document_bucket_name=embedding_pipeline_stack.document_bucket.bucket_name if embedding_pipeline_stack else "",
    app_title=ui_context.get("app-title", "AI Workshop"),
    app_subtitle=ui_context.get("app-subtitle", "Multi-Agent Orchestrator"),
)

# --- Dependencies ---

jira_mcp_stack.add_dependency(orchestrator_agent_stack)
github_mcp_stack.add_dependency(orchestrator_agent_stack)
text2sql_agent_stack.add_dependency(orchestrator_agent_stack)
gateway_stack.add_dependency(jira_mcp_stack)
gateway_stack.add_dependency(github_mcp_stack)
chatbot_ui_stack.add_dependency(orchestrator_agent_stack)
chatbot_ui_stack.add_dependency(gateway_stack)

if embedding_pipeline_stack:
    embedding_pipeline_stack.add_dependency(orchestrator_agent_stack)
    chatbot_ui_stack.add_dependency(embedding_pipeline_stack)

if opensearch_mcp_stack:
    opensearch_mcp_stack.add_dependency(orchestrator_agent_stack)
    opensearch_mcp_stack.add_dependency(embedding_pipeline_stack)
    gateway_stack.add_dependency(opensearch_mcp_stack)

app.synth()
