from aws_cdk import (
    CfnOutput,
    Stack,
    aws_bedrock_agentcore_alpha as agentcore,
    aws_iam as iam,
    aws_ssm as ssm,
)
from cdk_nag import NagSuppressions
from constructs import Construct


class AgentCoreGatewayStack(Stack):
    """CDK Stack for AgentCore Gateway with MCP Server targets."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        jira_mcp_stack=None,
        github_mcp_stack=None,
        opensearch_mcp_stack=None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.mcp_stacks = {"jira": jira_mcp_stack, "github": github_mcp_stack, "opensearch": opensearch_mcp_stack}

        # Create Gateway with IAM auth and MCP protocol with semantic search
        self.gateway = agentcore.Gateway(
            self,
            "WorkshopGateway",
            gateway_name="workshop-gateway-cdk",
            description="Workshop Gateway for Jira and GitHub MCP servers (CDK)",
            protocol_configuration=agentcore.McpProtocolConfiguration(
                search_type=agentcore.McpGatewaySearchType.SEMANTIC,
            ),
            authorizer_configuration=agentcore.GatewayAuthorizer.using_aws_iam(),
        )

        # Add permissions for tool calls (CDK L2 doesn't add these automatically)
        self.gateway.role.add_to_policy(
            iam.PolicyStatement(
                actions=["bedrock-agentcore:*"],
                resources=["*"],
            )
        )
        self.gateway.role.add_to_policy(
            iam.PolicyStatement(
                actions=["secretsmanager:GetSecretValue"],
                resources=[f"arn:aws:secretsmanager:{self.region}:{self.account}:secret:bedrock-agentcore-identity*"],
            )
        )

        # Add MCP Server targets using existing OAuth providers
        if jira_mcp_stack:
            self._add_mcp_target("jira", jira_mcp_stack)
        if github_mcp_stack:
            self._add_mcp_target("github", github_mcp_stack)
        if opensearch_mcp_stack:
            self._add_mcp_target("opensearch", opensearch_mcp_stack)

        self._create_ssm_parameters()
        self._create_outputs()
        self._apply_cdk_nag_suppressions()

    def _add_mcp_target(self, name: str, mcp_stack) -> None:
        """Add MCP Server target using OAuth provider from MCP stack."""
        self.gateway.add_mcp_server_target(
            f"{name.capitalize()}McpTarget",
            gateway_target_name=f"{name}-target",
            description=f"{name.capitalize()} MCP Server",
            endpoint=mcp_stack.runtime_endpoint_url,
            credential_provider_configurations=[
                agentcore.GatewayCredentialProvider.from_oauth_identity_arn(
                    provider_arn=mcp_stack.oauth_provider_arn,
                    secret_arn=mcp_stack.oauth_secret_arn,
                    scopes=[f"{mcp_stack.tool_name}-api/invoke"],
                )
            ],
        )

    def _create_ssm_parameters(self) -> None:
        """Store Gateway details in SSM."""
        ssm.StringParameter(
            self,
            "GatewayIdParameter",
            parameter_name="/agentcore_gateway/gateway_id",
            string_value=self.gateway.gateway_id,
        )
        ssm.StringParameter(
            self,
            "GatewayUrlParameter",
            parameter_name="/agentcore_gateway/gateway_url",
            string_value=self.gateway.gateway_url,
        )

    def _create_outputs(self) -> None:
        CfnOutput(self, "GatewayId", value=self.gateway.gateway_id)
        CfnOutput(self, "GatewayUrl", value=self.gateway.gateway_url)
        CfnOutput(self, "GatewayArn", value=self.gateway.gateway_arn)

    def _apply_cdk_nag_suppressions(self) -> None:
        NagSuppressions.add_stack_suppressions(
            self,
            [
                {
                    "id": "AwsSolutions-IAM5",
                    "reason": "Gateway requires broad permissions for MCP targets.",
                },
                {
                    "id": "AwsSolutions-IAM4",
                    "reason": "Using AWS managed policies for Gateway.",
                },
            ],
        )
