# MCP Server Bruno Tests

This directory contains Bruno test files for testing the deployed MCP server directly through AgentCore endpoints.

## 📁 Directory Structure

```
mcp_server_tests/
├── bruno.json                    # Bruno collection configuration
├── environments/
│   └── MCPServer.bru             # MCP server environment variables
├── Tools/
│   ├── 01_Search_Logs.bru        # Test CloudWatch log search functionality
│   ├── 02_Analyze_Logs.bru       # Test log analysis capabilities
│   └── 03_Query_Metrics.bru      # Test log metrics and insights
└── README.md                     # This file
```

## 🚀 Setup Instructions

### 1. Update Environment Variables

After deploying the MCP server, update the values in `environments/MCPServer.bru`:

```bash
# Get the MCP server ARN from Parameter Store
aws ssm get-parameter --name "/log_analysis_mcp/runtime/agent_arn" --query "Parameter.Value" --output text

# Get a fresh Cognito bearer token
# (Use the cognito_token_manager.py or test_mcp_direct.py to get a token)
```

Update these values in `MCPServer.bru`:

- `mcpServerUrl`: Replace with the correct AgentCore URL using your MCP server ARN
- `bearerToken`: Replace with a valid Cognito bearer token

### 2. URL Format

The MCP server URL should follow this format:

```
https://bedrock-agentcore.{region}.amazonaws.com/runtimes/{encoded_arn}/invocations
```

Where `{encoded_arn}` is your MCP server ARN with URL encoding:

- `:` becomes `%3A`
- `/` becomes `%2F`

Example:

```
Original ARN: arn:aws:bedrock-agentcore:us-east-1:123456789012:runtime/log_analysis_mcp
Encoded ARN:  arn%3Aaws%3Abedrock-agentcore%3Aus-east-1%3A123456789012%3Aruntime%2Flog_analysis_mcp
Full URL:     https://bedrock-agentcore.us-east-1.amazonaws.com/runtimes/arn%3Aaws%3Abedrock-agentcore%3Aus-east-1%3A123456789012%3Aruntime%2Flog_analysis_mcp/invocations
```

## 🧪 Running Tests

### Using Bruno CLI

```bash
# Install Bruno CLI if not already installed
npm install -g @usebruno/cli

# Run all tests
bru run packages/cdk-infra-python/tests/bruno/mcp_server_tests --env MCPServer

# Run specific test
bru run packages/cdk-infra-python/tests/bruno/mcp_server_tests/Tools/01_Search_Logs.bru --env MCPServer
```

### Using Bruno GUI

1. Open Bruno application
2. Open the collection: `packages/cdk-infra-python/tests/bruno/mcp_server_tests`
3. Select the `MCPServer` environment
4. Run individual tests or the entire collection

## 📋 Test Descriptions

### 1. Search Logs (`01_Search_Logs.bru`)

- **Purpose**: Tests the `search_logs` MCP tool
- **Service**: CloudWatch Logs via MCP server
- **Expected**: Returns log search results from CloudWatch
- **Validation**: HTTP 200, response contains log data

### 2. Analyze Logs (`02_Analyze_Logs.bru`)

- **Purpose**: Tests the `analyze_logs` MCP tool
- **Service**: CloudWatch Logs analysis via MCP server
- **Expected**: Provides log analysis and insights
- **Validation**: HTTP 200, response contains analysis results

### 3. Query Metrics (`03_Query_Metrics.bru`)

- **Purpose**: Tests the `query_metrics` MCP tool
- **Service**: CloudWatch Logs metrics via MCP server
- **Expected**: Returns log metrics and statistics
- **Validation**: HTTP 200, response contains metrics data

## 🔧 Troubleshooting

### Common Issues

1. **401 Unauthorized**

   - Check that `bearerToken` is valid and not expired
   - Regenerate token using `cognito_token_manager.py`

2. **404 Not Found**

   - Verify `mcpServerUrl` is correctly formatted
   - Ensure MCP server is deployed and running
   - Check ARN encoding is correct

3. **500 Internal Server Error**
   - Check MCP server logs in CloudWatch
   - Verify Parameter Store configuration
   - Ensure CloudWatch Logs permissions are properly configured

### Getting Fresh Tokens

Use the existing test script to get a fresh token:

```bash
cd src/agentcore/mcp-server/log-analysis
python -c "
from cognito_token_manager import CognitoTokenManager
token_manager = CognitoTokenManager(secret_name='log_analysis_mcp/cognito/credentials')
print('Bearer Token:', token_manager.get_fresh_token())
"
```

## 🔗 Related Files

- **MCP Server Code**: `src/agentcore/mcp-server/log-analysis/`
- **Direct Test Script**: `src/agentcore/mcp-server/log-analysis/test_mcp_direct.py`
- **Local Test Script**: `src/agentcore/mcp-server/log-analysis/test_bruno_local.py`
- **CloudWatch Logs Integration**: Direct AWS CloudWatch Logs access for real log analysis

## 📊 Test Results

After running tests, you should see:

- ✅ All HTTP requests return 200 status
- ✅ Responses contain expected data structures
- ✅ MCP tools are properly invoked through AgentCore
- ✅ Integration with AWS CloudWatch Logs works correctly

## 🎯 Next Steps

1. Deploy the MCP server using the deployment script
2. Update environment variables with actual values
3. Run tests to verify end-to-end functionality
4. Use results to debug any integration issues
