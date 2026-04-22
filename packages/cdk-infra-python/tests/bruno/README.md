# Bruno Testing Setup

This directory contains Bruno tests for the agentcore-log-analysis system.

## Quick Start

### 1. Deploy the Infrastructure

```bash
# From the monorepo root
pnpm cdk deploy AgentCoreLogAnalysisOrchestratorAgent
pnpm cdk deploy AgentCoreLogAnalysisLogAnalysis
```

### 2. Verify Deployment

After deployment, verify the stacks are deployed correctly:

```bash
aws cloudformation describe-stacks \
  --stack-name AgentCoreLogAnalysisLogAnalysis \
  --query 'Stacks[0].Outputs[*].[OutputKey,OutputValue]' \
  --output table
```

### 3. Test MCP Server Integration

The system now integrates directly with AWS CloudWatch Logs. Test the MCP server functionality:

```bash
# Navigate to MCP server test directory
cd packages/cdk-infra-python/tests/bruno/mcp_server_tests

# Run MCP server tests (when available)
# bru run --env local
```

## System Architecture

The agentcore-log-analysis system consists of:

1. **Orchestrator Agent Stack** - Coordinates between specialist agents
2. **Log Analysis Stack** - Provides CloudWatch Logs analysis capabilities

## CloudWatch Logs Integration

The system now works directly with AWS CloudWatch Logs instead of mock APIs:

- Real-time log analysis from CloudWatch
- Direct AWS service integration
- Production-ready log processing capabilities

## Troubleshooting

### Common Issues

1. **CloudWatch Logs Permissions**

   - Verify IAM roles have CloudWatch Logs read permissions
   - Ensure log groups exist and are accessible

2. **MCP Server Connection**

   - Check MCP server is running and accessible
   - Verify network connectivity and security groups

3. **Integration Issues**
   - Check CloudWatch logs for Lambda function errors
   - Verify CloudWatch Logs integration works correctly

### Manual Testing

You can test the system components manually:

```bash
# Navigate to test directory
cd packages/cdk-infra-python/tests/bruno/mcp_server_tests

# Test MCP server functionality
python -m pytest ../../../agentcore-mcp-servers/log-analysis/tests/
```

## Environment Setup

For local development and testing:

1. Ensure AWS credentials are configured
2. Deploy the CDK stacks
3. Verify CloudWatch Logs access
4. Test MCP server connectivity
