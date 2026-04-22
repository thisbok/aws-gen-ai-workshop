#!/usr/bin/env python3
import boto3
import json
import requests
import uuid
import sys
import os

# Add parent directory to path
current_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(current_dir, "packages/agentcore-agents/orchestrator-agent"))

from common.cognito_token_manager import CognitoTokenManager

# Get agent ARN
ssm_client = boto3.client("ssm", region_name="us-east-1")
agent_arn_response = ssm_client.get_parameter(Name="/orchestrator_agent/runtime/agent_arn")
agent_arn = agent_arn_response["Parameter"]["Value"]

# Setup URL
encoded_arn = agent_arn.replace(":", "%3A").replace("/", "%2F")
url = f"https://bedrock-agentcore.us-east-1.amazonaws.com/runtimes/{encoded_arn}/invocations"

# Get token
token_manager = CognitoTokenManager(secret_name="orchestrator_agent/cognito/credentials")
bearer_token = token_manager.get_fresh_token()

# Setup headers
headers = {"authorization": f"Bearer {bearer_token}", "Content-Type": "application/json"}

# Test message
payload = json.dumps({
    "prompt": "Hello, can you help me test the system?", 
    "session_id": str(uuid.uuid4()), 
    "customer_id": str(uuid.uuid4())
})

print(f"Sending to: {url}")
print(f"Payload: {payload}")

response = requests.post(url, headers=headers, data=payload, stream=True)

print(f"\nStatus Code: {response.status_code}")

if response.status_code == 200:
    print("\n=== Streaming Response ===\n")
    full_text = ""
    
    for line in response.iter_lines():
        if line:
            line_str = line.decode('utf-8')
            # Parse SSE format lines that start with "data: "
            if line_str.startswith('data: '):
                data_str = line_str[6:]  # Remove "data: " prefix
                try:
                    data = json.loads(data_str)
                    # Extract text from contentBlockDelta events
                    if isinstance(data, dict) and 'event' in data and 'contentBlockDelta' in data['event']:
                        text_chunk = data['event']['contentBlockDelta']['delta'].get('text', '')
                        full_text += text_chunk
                        print(text_chunk, end='', flush=True)
                except json.JSONDecodeError:
                    # Skip lines that aren't valid JSON (like Python dict strings)
                    pass
    
    print("\n\n=== Complete Response ===")
    print(full_text)
else:
    print(f"Error: {response.status_code}")
    print(f"Response: {response.text}")
