import os

from aws_cdk import (
    CfnOutput,
    CustomResource,
    Duration,
    RemovalPolicy,
    Stack,
    aws_bedrock_agentcore_alpha as agentcore,
    aws_cognito as cognito,
    aws_ecr_assets as ecr_assets,
    aws_glue as glue,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_logs as logs,
    aws_s3 as s3,
    aws_s3_deployment as s3deploy,
    aws_ssm as ssm,
    custom_resources as cr,
)
from cdk_nag import NagSuppressions
from constructs import Construct
from pathlib import Path


class Text2SqlAgentStack(Stack):
    """CDK Stack for Text2SQL Strands Agent with Cognito OAuth"""

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        agentcore_context = self.node.try_get_context("text2sql-agent") or {}
        self.tool_name = agentcore_context.get("tool-name", "text2sql_agent")
        self.model_id = agentcore_context.get("model-id", "global.anthropic.claude-sonnet-4-6")

        self.agentcore_role = self._create_agentcore_role()
        self.log_group = self._create_log_group()
        self.user_pool, self.user_pool_client, self.user_pool_domain = self._create_cognito()
        self._store_cognito_credentials()
        self.table_bucket, self.results_bucket = self._create_s3_buckets()
        self.glue_database = self._create_glue_database()
        self._create_sample_tables()
        self._upload_sample_data()
        self.runtime = self._create_agentcore_runtime()
        self._create_ssm_parameters()
        self._apply_cdk_nag_suppressions()
        self._create_outputs()

    def _create_agentcore_role(self) -> iam.Role:
        role = iam.Role(self, "AgentCoreRole", role_name=f"{self.region}-agentcore-{self.tool_name}-role", assumed_by=iam.ServicePrincipal("bedrock-agentcore.amazonaws.com"))
        self.agentcore_policy = iam.Policy(self, "AgentCorePolicy", policy_name="AgentCorePolicy", statements=[
            iam.PolicyStatement(sid="BedrockPermissions", actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"], resources=["arn:aws:bedrock:*::foundation-model/*", "arn:aws:bedrock:*:*:inference-profile/*"]),
            iam.PolicyStatement(sid="MarketplaceModelAccess", actions=["aws-marketplace:Subscribe", "aws-marketplace:ViewSubscriptions"], resources=["*"]),
            iam.PolicyStatement(sid="AthenaQueryExecution", actions=["athena:StartQueryExecution", "athena:GetQueryExecution", "athena:GetQueryResults", "athena:StopQueryExecution", "athena:GetWorkGroup"], resources=[f"arn:aws:athena:{self.region}:{self.account}:workgroup/*"]),
            iam.PolicyStatement(sid="GlueCatalogAccess", actions=["glue:GetDatabase", "glue:GetTable", "glue:GetTables", "glue:GetPartition", "glue:GetPartitions"], resources=[f"arn:aws:glue:{self.region}:{self.account}:catalog", f"arn:aws:glue:{self.region}:{self.account}:database/*", f"arn:aws:glue:{self.region}:{self.account}:table/*/*"]),
            iam.PolicyStatement(sid="S3DataAccess", actions=["s3:GetObject", "s3:ListBucket", "s3:GetBucketLocation"], resources=["*"]),
            iam.PolicyStatement(sid="S3QueryResultsAccess", actions=["s3:PutObject", "s3:GetObject", "s3:AbortMultipartUpload"], resources=["*"]),
            iam.PolicyStatement(sid="ECRImageAccess", actions=["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:GetAuthorizationToken"], resources=["*"]),
            iam.PolicyStatement(actions=["logs:DescribeLogStreams", "logs:CreateLogGroup"], resources=[f"arn:aws:logs:{self.region}:{self.account}:log-group:/aws/bedrock-agentcore/runtimes/*"]),
            iam.PolicyStatement(actions=["logs:CreateLogStream", "logs:PutLogEvents"], resources=[f"arn:aws:logs:{self.region}:{self.account}:log-group:/aws/bedrock-agentcore/runtimes/*:log-stream:*"]),
            iam.PolicyStatement(sid="XRayTracingPermissions", actions=["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules", "xray:GetSamplingTargets"], resources=["*"]),
            iam.PolicyStatement(actions=["cloudwatch:PutMetricData"], resources=["*"], conditions={"StringEquals": {"cloudwatch:namespace": "bedrock-agentcore"}}),
            iam.PolicyStatement(sid="GetAgentAccessToken", actions=["bedrock-agentcore:GetWorkloadAccessToken", "bedrock-agentcore:GetWorkloadAccessTokenForJWT", "bedrock-agentcore:GetWorkloadAccessTokenForUserId"], resources=[f"arn:aws:bedrock-agentcore:{self.region}:{self.account}:workload-identity-directory/default*"]),
            iam.PolicyStatement(sid="ParameterStoreReadOnly", actions=["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath", "ssm:DescribeParameters"], resources=["*"]),
            iam.PolicyStatement(sid="SecretsManagerReadOnly", actions=["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"], resources=["*"]),
        ])
        role.attach_inline_policy(self.agentcore_policy)
        return role

    def _create_log_group(self) -> logs.LogGroup:
        return logs.LogGroup(self, "AgentCoreLogGroup", log_group_name=f"/aws/bedrock-agentcore/runtimes/{self.tool_name}", retention=logs.RetentionDays.ONE_WEEK, removal_policy=RemovalPolicy.DESTROY)

    def _create_cognito(self):
        """Create Cognito User Pool with OAuth2 client credentials flow"""
        user_pool = cognito.UserPool(self, "UserPool", user_pool_name=f"{self.tool_name}-user-pool", self_sign_up_enabled=False, removal_policy=RemovalPolicy.DESTROY)
        resource_server = user_pool.add_resource_server("ResourceServer", identifier=f"{self.tool_name}-api", scopes=[cognito.ResourceServerScope(scope_name="invoke", scope_description="Invoke agent")])
        user_pool_client = user_pool.add_client("UserPoolClient", generate_secret=True, o_auth=cognito.OAuthSettings(
            flows=cognito.OAuthFlows(client_credentials=True),
            scopes=[cognito.OAuthScope.resource_server(resource_server, cognito.ResourceServerScope(scope_name="invoke", scope_description="Invoke agent"))],
        ))
        domain_prefix = f"{self.tool_name.replace('_', '-')}-{self.account}"
        user_pool_domain = user_pool.add_domain("UserPoolDomain", cognito_domain=cognito.CognitoDomainOptions(domain_prefix=domain_prefix))
        return user_pool, user_pool_client, user_pool_domain

    def _store_cognito_credentials(self):
        """Store Cognito client credentials in Secrets Manager"""
        cr_role = iam.Role(self, "StoreCredsRole", assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole")],
            inline_policies={"SecretsAccess": iam.PolicyDocument(statements=[
                iam.PolicyStatement(actions=["secretsmanager:CreateSecret", "secretsmanager:UpdateSecret", "secretsmanager:DeleteSecret", "secretsmanager:DescribeSecret"], resources=[f"arn:aws:secretsmanager:{self.region}:{self.account}:secret:{self.tool_name}/cognito/*"]),
                iam.PolicyStatement(actions=["cognito-idp:DescribeUserPoolClient"], resources=[self.user_pool.user_pool_arn]),
            ])})

        cr_function = lambda_.Function(self, "StoreCredsFunction", runtime=lambda_.Runtime.PYTHON_3_12, handler="index.handler", timeout=Duration.minutes(2), role=cr_role,
            code=lambda_.Code.from_inline('''
import boto3, json
def handler(event, context):
    props = event["ResourceProperties"]
    secrets = boto3.client("secretsmanager")
    cognito = boto3.client("cognito-idp")
    secret_name = f"{props['ToolName']}/cognito/credentials"
    if event["RequestType"] in ["Create", "Update"]:
        resp = cognito.describe_user_pool_client(UserPoolId=props["UserPoolId"], ClientId=props["ClientId"])
        secret_value = json.dumps({
            "user_pool_id": props["UserPoolId"],
            "client_id": props["ClientId"],
            "client_secret": resp["UserPoolClient"].get("ClientSecret", ""),
            "discovery_url": props["DiscoveryUrl"],
            "token_url": props["TokenUrl"],
            "scope": props["Scope"]
        })
        try:
            secrets.update_secret(SecretId=secret_name, SecretString=secret_value)
        except secrets.exceptions.ResourceNotFoundException:
            secrets.create_secret(Name=secret_name, SecretString=secret_value)
        return {"PhysicalResourceId": secret_name}
    return {"PhysicalResourceId": event.get("PhysicalResourceId", secret_name)}
'''))

        provider = cr.Provider(self, "StoreCredsProvider", on_event_handler=cr_function)
        domain_prefix = f"{self.tool_name.replace('_', '-')}-{self.account}"
        CustomResource(self, "StoreCreds", service_token=provider.service_token, properties={
            "ToolName": self.tool_name,
            "UserPoolId": self.user_pool.user_pool_id,
            "ClientId": self.user_pool_client.user_pool_client_id,
            "DiscoveryUrl": f"https://cognito-idp.{self.region}.amazonaws.com/{self.user_pool.user_pool_id}/.well-known/openid-configuration",
            "TokenUrl": f"https://{domain_prefix}.auth.{self.region}.amazoncognito.com/oauth2/token",
            "Scope": f"{self.tool_name}-api/invoke",
        })
        self.store_creds_role = cr_role
        self.store_creds_function = cr_function

    def _create_s3_buckets(self):
        bucket_prefix = self.tool_name.replace("_", "-")
        table_bucket = s3.Bucket(self, "TableBucket", bucket_name=f"{bucket_prefix}-tables-{self.account}-{self.region}", removal_policy=RemovalPolicy.DESTROY, auto_delete_objects=True)
        results_bucket = s3.Bucket(self, "ResultsBucket", bucket_name=f"{bucket_prefix}-results-{self.account}-{self.region}", removal_policy=RemovalPolicy.DESTROY, auto_delete_objects=True)
        return table_bucket, results_bucket

    def _create_glue_database(self):
        return glue.CfnDatabase(self, "GlueDatabase", catalog_id=self.account, database_input=glue.CfnDatabase.DatabaseInputProperty(name="workshop_db", description="Workshop database for Text2SQL queries"))

    def _create_sample_tables(self):
        for table_name, columns in [
            ("customers", [("customer_id", "int"), ("name", "string"), ("email", "string"), ("country", "string"), ("created_at", "timestamp")]),
            ("orders", [("order_id", "int"), ("customer_id", "int"), ("order_date", "timestamp"), ("total_amount", "decimal(10,2)"), ("status", "string")]),
            ("products", [("product_id", "int"), ("name", "string"), ("category", "string"), ("price", "decimal(10,2)"), ("stock", "int")]),
            ("order_items", [("order_item_id", "int"), ("order_id", "int"), ("product_id", "int"), ("quantity", "int"), ("unit_price", "decimal(10,2)")]),
        ]:
            glue.CfnTable(self, f"{table_name.title().replace('_', '')}Table", catalog_id=self.account, database_name="workshop_db",
                table_input=glue.CfnTable.TableInputProperty(name=table_name, table_type="EXTERNAL_TABLE",
                    storage_descriptor=glue.CfnTable.StorageDescriptorProperty(
                        columns=[glue.CfnTable.ColumnProperty(name=n, type=t) for n, t in columns],
                        location=f"s3://{self.table_bucket.bucket_name}/{table_name}/",
                        input_format="org.apache.hadoop.mapred.TextInputFormat",
                        output_format="org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat",
                        serde_info=glue.CfnTable.SerdeInfoProperty(serialization_library="org.apache.hadoop.hive.serde2.lazy.LazySimpleSerDe", parameters={"field.delim": ",", "skip.header.line.count": "1"}),
                    )))

    def _upload_sample_data(self):
        """Upload sample CSV data to S3"""
        sample_data_path = Path(__file__).parent.parent.parent.parent / "agentcore-agents" / "text2sql-agent" / "sample_data"
        for table_name in ["customers", "orders", "products", "order_items"]:
            s3deploy.BucketDeployment(self, f"Upload{table_name.title().replace('_', '')}Data",
                sources=[s3deploy.Source.asset(str(sample_data_path), exclude=["*", f"!{table_name}.csv"])],
                destination_bucket=self.table_bucket,
                destination_key_prefix=f"{table_name}/",
            )

    def _create_agentcore_runtime(self):
        agent_path = Path(__file__).parent.parent.parent.parent / "agentcore-agents" / "text2sql-agent"
        runtime = agentcore.Runtime(self, "Text2SqlAgentRuntime", runtime_name=self.tool_name,
            agent_runtime_artifact=agentcore.AgentRuntimeArtifact.from_asset(str(agent_path), platform=ecr_assets.Platform.LINUX_ARM64),
            execution_role=self.agentcore_role,
            protocol_configuration=agentcore.ProtocolType.HTTP,
            authorizer_configuration=agentcore.RuntimeAuthorizerConfiguration.using_jwt(
                f"https://cognito-idp.{self.region}.amazonaws.com/{self.user_pool.user_pool_id}/.well-known/openid-configuration",
                [self.user_pool_client.user_pool_client_id],
            ),
            environment_variables={"AWS_REGION": self.region, "AWS_DEFAULT_REGION": self.region, "BEDROCK_MODEL_ID": self.model_id, "TOOL_NAME": self.tool_name},
        )
        runtime.node.add_dependency(self.agentcore_policy)
        return runtime

    def _create_ssm_parameters(self):
        ssm.StringParameter(self, "AthenaWorkgroup", parameter_name=f"/{self.tool_name}/config/athena_workgroup", string_value="primary")
        ssm.StringParameter(self, "AthenaDatabase", parameter_name=f"/{self.tool_name}/config/athena_database", string_value="workshop_db")
        ssm.StringParameter(self, "S3OutputLocation", parameter_name=f"/{self.tool_name}/config/s3_output_location", string_value=f"s3://{self.results_bucket.bucket_name}/")
        ssm.StringParameter(self, "RuntimeAgentName", parameter_name=f"/{self.tool_name}/runtime/agent_name", string_value=self.tool_name)
        ssm.StringParameter(self, "RuntimeAgentArn", parameter_name=f"/{self.tool_name}/runtime/agent_arn", string_value=self.runtime.agent_runtime_arn)

    def _create_outputs(self):
        CfnOutput(self, "RuntimeArn", value=self.runtime.agent_runtime_arn)
        CfnOutput(self, "RuntimeId", value=self.runtime.agent_runtime_id)
        CfnOutput(self, "UserPoolId", value=self.user_pool.user_pool_id)
        CfnOutput(self, "TableBucketName", value=self.table_bucket.bucket_name)

    def _apply_cdk_nag_suppressions(self) -> None:
        NagSuppressions.add_resource_suppressions(self.agentcore_policy, [{"id": "AwsSolutions-IAM5", "reason": "Wildcard permissions required."}])
        NagSuppressions.add_resource_suppressions(self.store_creds_role, [{"id": "AwsSolutions-IAM4", "reason": "Lambda basic execution role required."}])
        NagSuppressions.add_resource_suppressions(self.store_creds_function, [{"id": "AwsSolutions-L1", "reason": "Python 3.12 is acceptable."}])
        NagSuppressions.add_stack_suppressions(self, [
            {"id": "AwsSolutions-IAM4", "reason": "Lambda basic execution role is acceptable."},
            {"id": "AwsSolutions-IAM5", "reason": "Custom resource needs permissions."},
            {"id": "AwsSolutions-COG1", "reason": "Simple password policy for workshop."},
            {"id": "AwsSolutions-COG2", "reason": "MFA not required for workshop."},
            {"id": "AwsSolutions-COG3", "reason": "AdvancedSecurityMode not required."},
            {"id": "AwsSolutions-S1", "reason": "S3 access logs not required."},
        ])
