#!/usr/bin/env python3
"""
Local test for Gateway integration with Strands Agent.
Tests the Gateway connection using IAM SigV4 auth via mcp-proxy-for-aws.
"""
import boto3
import json
import sys
import os

# Add parent to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from strands import Agent
from strands.models import BedrockModel
from strands.tools.mcp import MCPClient

# Try to import mcp-proxy-for-aws for SigV4 auth
try:
    from mcp_proxy_for_aws.client import aws_iam_streamablehttp_client
    HAS_MCP_PROXY = True
except ImportError:
    HAS_MCP_PROXY = False
    print("WARNING: mcp-proxy-for-aws not installed. Install with: pip install mcp-proxy-for-aws")


def get_gateway_url():
    """Get Gateway URL from SSM"""
    ssm = boto3.client('ssm', region_name='us-east-1')
    return ssm.get_parameter(Name='/agentcore_gateway/gateway_url')['Parameter']['Value']


def test_gateway_with_mcp_proxy():
    """Test Gateway using mcp-proxy-for-aws with SigV4 auth"""
    if not HAS_MCP_PROXY:
        print("Skipping test - mcp-proxy-for-aws not installed")
        return
    
    gateway_url = get_gateway_url()
    print(f"Gateway URL: {gateway_url}")
    
    # Create MCP client with SigV4 auth
    mcp_client = MCPClient(lambda: aws_iam_streamablehttp_client(
        endpoint=gateway_url,
        aws_region="us-east-1",
        aws_service="bedrock-agentcore"
    ))
    
    with mcp_client:
        # List tools
        tools = mcp_client.list_tools_sync()
        print(f"\nFound {len(tools)} tools:")
        for tool in tools:
            desc = getattr(tool, 'description', None) or getattr(tool, 'tool_description', None) or 'No description'
            print(f"  - {tool.tool_name}: {desc[:50] if desc else 'No description'}...")
        
        # Test calling list_tables
        print("\n--- Testing list_tables ---")
        result = mcp_client.call_tool_sync(
            tool_use_id="test-1",
            name="text2sql-target___list_tables",
            arguments={}
        )
        print(f"Result: {result}")
        
        # Test calling execute_sql_query
        print("\n--- Testing execute_sql_query ---")
        result = mcp_client.call_tool_sync(
            tool_use_id="test-2",
            name="text2sql-target___execute_sql_query",
            arguments={"sql_query": "SELECT COUNT(*) as total FROM customers"}
        )
        print(f"Result: {result}")


def test_agent_with_gateway():
    """Test Strands Agent with Gateway tools"""
    if not HAS_MCP_PROXY:
        print("Skipping test - mcp-proxy-for-aws not installed")
        return
    
    gateway_url = get_gateway_url()
    print(f"\nGateway URL: {gateway_url}")
    
    # Create MCP client with SigV4 auth
    mcp_client = MCPClient(lambda: aws_iam_streamablehttp_client(
        endpoint=gateway_url,
        aws_region="us-east-1",
        aws_service="bedrock-agentcore"
    ))
    
    # Create Bedrock model
    bedrock_model = BedrockModel(
        model_id="us.anthropic.claude-sonnet-4-20250514-v1:0",
        region_name="us-east-1"
    )
    
    with mcp_client:
        tools = mcp_client.list_tools_sync()
        # Filter out search tool
        tools = [t for t in tools if t.tool_name != "x_amz_bedrock_agentcore_search"]
        print(f"Using {len(tools)} tools: {[t.tool_name for t in tools]}")
        
        # Create agent with tools
        agent = Agent(
            model=bedrock_model,
            tools=tools
        )
        
        # Test query
        prompt = "How many customers are in the database?"
        print(f"\nQuery: {prompt}")
        print("=" * 60)
        
        response = agent(prompt)
        print(f"\nResponse: {response}")


if __name__ == "__main__":
    print("=" * 60)
    print("Testing Gateway with MCP Proxy (SigV4 auth)")
    print("=" * 60)
    
    # First test direct tool calls
    test_gateway_with_mcp_proxy()
    
    # Then test with agent
    print("\n" + "=" * 60)
    print("Testing Strands Agent with Gateway")
    print("=" * 60)
    test_agent_with_gateway()
