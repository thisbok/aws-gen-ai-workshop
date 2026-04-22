import json
import os

from aws_cdk import (
    CfnOutput,
    CustomResource,
    Duration,
    RemovalPolicy,
    Stack,
    aws_bedrock_agentcore_alpha as agentcore,
    aws_cognito as cognito,
    aws_ec2 as ec2,
    aws_ecr_assets as ecr_assets,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_logs as logs,
    aws_rds as rds,
    aws_secretsmanager as secretsmanager,
    aws_ssm as ssm,
    custom_resources as cr,
)
from cdk_nag import NagSuppressions
from constructs import Construct
from pathlib import Path


INIT_SQL = """
CREATE TABLE IF NOT EXISTS members (
    member_id SERIAL PRIMARY KEY,
    name VARCHAR(50) NOT NULL,
    email VARCHAR(100) UNIQUE NOT NULL,
    grade VARCHAR(20) NOT NULL DEFAULT 'STANDARD',
    points INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS products (
    product_id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    category VARCHAR(50) NOT NULL,
    price INTEGER NOT NULL,
    stock INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS orders (
    order_id SERIAL PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(member_id),
    order_date DATE NOT NULL DEFAULT CURRENT_DATE,
    total_amount INTEGER NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'COMPLETED',
    payment_method VARCHAR(20) NOT NULL DEFAULT 'CARD'
);

CREATE TABLE IF NOT EXISTS order_items (
    item_id SERIAL PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(order_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    quantity INTEGER NOT NULL,
    unit_price INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sales_monthly (
    id SERIAL PRIMARY KEY,
    year_month VARCHAR(7) NOT NULL,
    total_sales BIGINT NOT NULL,
    order_count INTEGER NOT NULL,
    new_members INTEGER NOT NULL DEFAULT 0
);

-- Members
INSERT INTO members (name, email, grade, points) VALUES
    ('김민수', 'minsu@example.com', 'VIP', 15200),
    ('이서연', 'seoyeon@example.com', 'GOLD', 8400),
    ('박지훈', 'jihoon@example.com', 'STANDARD', 2100),
    ('최유진', 'yujin@example.com', 'VIP', 22800),
    ('정하나', 'hana@example.com', 'GOLD', 6700),
    ('강태우', 'taewoo@example.com', 'STANDARD', 1500),
    ('윤수빈', 'subin@example.com', 'GOLD', 9300),
    ('임재현', 'jaehyun@example.com', 'STANDARD', 3200),
    ('한소희', 'sohee@example.com', 'VIP', 18900),
    ('오동현', 'donghyun@example.com', 'STANDARD', 800)
ON CONFLICT (email) DO NOTHING;

-- Products
INSERT INTO products (name, category, price, stock) VALUES
    ('맥북 프로 16인치', '전자기기', 3490000, 25),
    ('아이패드 에어', '전자기기', 899000, 50),
    ('에어팟 프로', '전자기기', 359000, 120),
    ('나이키 에어맥스', '의류/신발', 189000, 80),
    ('아디다스 후드티', '의류/신발', 79000, 150),
    ('스타벅스 텀블러', '생활용품', 35000, 200),
    ('다이슨 헤어드라이어', '생활용품', 550000, 30),
    ('삼성 모니터 27인치', '전자기기', 450000, 40),
    ('로지텍 키보드', '전자기기', 129000, 90),
    ('몰스킨 노트북', '문구', 32000, 300)
ON CONFLICT DO NOTHING;

-- Orders
INSERT INTO orders (member_id, order_date, total_amount, status, payment_method) VALUES
    (1, '2025-01-15', 3849000, 'COMPLETED', 'CARD'),
    (2, '2025-01-18', 899000, 'COMPLETED', 'CARD'),
    (1, '2025-02-03', 359000, 'COMPLETED', 'POINT'),
    (3, '2025-02-10', 189000, 'COMPLETED', 'CARD'),
    (4, '2025-02-14', 1348000, 'COMPLETED', 'CARD'),
    (5, '2025-02-28', 79000, 'COMPLETED', 'TRANSFER'),
    (4, '2025-03-05', 550000, 'COMPLETED', 'CARD'),
    (6, '2025-03-12', 35000, 'COMPLETED', 'CARD'),
    (7, '2025-03-15', 579000, 'COMPLETED', 'CARD'),
    (2, '2025-03-20', 129000, 'COMPLETED', 'POINT'),
    (8, '2025-04-01', 189000, 'CANCELLED', 'CARD'),
    (9, '2025-04-05', 3490000, 'COMPLETED', 'CARD'),
    (1, '2025-04-10', 161000, 'COMPLETED', 'CARD'),
    (10, '2025-04-12', 32000, 'COMPLETED', 'TRANSFER'),
    (4, '2025-04-15', 899000, 'SHIPPING', 'CARD')
ON CONFLICT DO NOTHING;

-- Order Items
INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES
    (1, 1, 1, 3490000), (1, 3, 1, 359000),
    (2, 2, 1, 899000),
    (3, 3, 1, 359000),
    (4, 4, 1, 189000),
    (5, 2, 1, 899000), (5, 9, 1, 129000), (5, 5, 1, 79000), (5, 10, 1, 32000),
    (6, 5, 1, 79000),
    (7, 7, 1, 550000),
    (8, 6, 1, 35000),
    (9, 8, 1, 450000), (9, 9, 1, 129000),
    (10, 9, 1, 129000),
    (11, 4, 1, 189000),
    (12, 1, 1, 3490000),
    (13, 9, 1, 129000), (13, 10, 1, 32000),
    (14, 10, 1, 32000),
    (15, 2, 1, 899000)
ON CONFLICT DO NOTHING;

-- Monthly Sales
INSERT INTO sales_monthly (year_month, total_sales, order_count, new_members) VALUES
    ('2024-05', 4200000, 35, 5),
    ('2024-06', 5100000, 42, 3),
    ('2024-07', 6800000, 55, 7),
    ('2024-08', 5500000, 48, 4),
    ('2024-09', 7200000, 61, 6),
    ('2024-10', 8100000, 68, 8),
    ('2024-11', 12500000, 95, 12),
    ('2024-12', 15800000, 120, 15),
    ('2025-01', 4748000, 38, 3),
    ('2025-02', 2425000, 45, 5),
    ('2025-03', 1372000, 52, 4),
    ('2025-04', 4771000, 48, 6)
ON CONFLICT DO NOTHING;
"""


class Text2SqlAgentStack(Stack):
    """CDK Stack for Text2SQL Agent with Aurora PostgreSQL"""

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        agentcore_context = self.node.try_get_context("text2sql-agent") or {}
        self.tool_name = agentcore_context.get("tool-name", "text2sql_agent")
        self.model_id = agentcore_context.get("model-id", "global.anthropic.claude-sonnet-4-6")
        self.db_name = agentcore_context.get("db-name", "workshop")

        self.vpc = self._create_vpc()
        self._create_security_groups()
        self.db_secret = self._create_db_secret()
        self.db_cluster = self._create_aurora_cluster()
        self._init_database()
        self.agentcore_role = self._create_agentcore_role()
        self.log_group = self._create_log_group()
        self.user_pool, self.user_pool_client, self.user_pool_domain = self._create_cognito()
        self._store_cognito_credentials()
        self.runtime = self._create_agentcore_runtime()
        self._create_ssm_parameters()
        self._apply_cdk_nag_suppressions()
        self._create_outputs()

    def _create_vpc(self) -> ec2.Vpc:
        return ec2.Vpc(
            self, "Vpc",
            vpc_name=f"{self.tool_name}-vpc",
            max_azs=2,
            nat_gateways=1,
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="public",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24,
                ),
                ec2.SubnetConfiguration(
                    name="private",
                    subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
                    cidr_mask=24,
                ),
            ],
        )

    def _create_security_groups(self) -> None:
        self.runtime_sg = ec2.SecurityGroup(
            self, "RuntimeSecurityGroup",
            vpc=self.vpc,
            description="AgentCore Runtime VPC ENI",
            allow_all_outbound=True,
        )
        self.lambda_sg = ec2.SecurityGroup(
            self, "LambdaSecurityGroup",
            vpc=self.vpc,
            description="DB init Lambda",
            allow_all_outbound=True,
        )
        self.db_security_group = ec2.SecurityGroup(
            self, "DbSecurityGroup",
            vpc=self.vpc,
            description="Aurora from Runtime and DbInit Lambda only",
            allow_all_outbound=False,
        )
        self.db_security_group.add_ingress_rule(
            self.runtime_sg, ec2.Port.tcp(5432), "from Runtime"
        )
        self.db_security_group.add_ingress_rule(
            self.lambda_sg, ec2.Port.tcp(5432), "from DbInit Lambda"
        )

    def _create_db_secret(self) -> secretsmanager.Secret:
        return secretsmanager.Secret(
            self, "DbSecret",
            secret_name=f"{self.tool_name}/db/credentials",
            generate_secret_string=secretsmanager.SecretStringGenerator(
                secret_string_template=json.dumps({"username": "workshopadmin"}),
                generate_string_key="password",
                exclude_punctuation=True,
                password_length=24,
            ),
            removal_policy=RemovalPolicy.DESTROY,
        )

    def _create_aurora_cluster(self) -> rds.DatabaseCluster:
        return rds.DatabaseCluster(
            self, "AuroraCluster",
            engine=rds.DatabaseClusterEngine.aurora_postgres(
                version=rds.AuroraPostgresEngineVersion.VER_16_4,
            ),
            credentials=rds.Credentials.from_secret(self.db_secret),
            default_database_name=self.db_name,
            writer=rds.ClusterInstance.serverless_v2("writer"),
            serverless_v2_min_capacity=0.5,
            serverless_v2_max_capacity=2,
            vpc=self.vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            security_groups=[self.db_security_group],
            removal_policy=RemovalPolicy.DESTROY,
            deletion_protection=False,
        )

    def _init_database(self):
        """Custom Resource Lambda to create tables and seed data using pg8000."""
        init_role = iam.Role(
            self, "DbInitRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaVPCAccessExecutionRole"),
            ],
        )
        self.db_secret.grant_read(init_role)

        init_function = lambda_.Function(
            self, "DbInitFunction",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="index.handler",
            timeout=Duration.minutes(5),
            role=init_role,
            vpc=self.vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            security_groups=[self.lambda_sg],
            layers=[
                lambda_.LayerVersion(
                    self, "Pg8000Layer",
                    code=lambda_.Code.from_asset(
                        str(Path(__file__).parent.parent.parent / "layers" / "pg8000"),
                    ),
                    compatible_runtimes=[lambda_.Runtime.PYTHON_3_12],
                    description="pg8000 PostgreSQL driver",
                ),
            ],
            code=lambda_.Code.from_inline("""
import json
import boto3
import pg8000.native

def handler(event, context):
    if event["RequestType"] == "Delete":
        return {"PhysicalResourceId": event.get("PhysicalResourceId", "db-init")}

    props = event["ResourceProperties"]
    secrets = boto3.client("secretsmanager")
    secret = json.loads(secrets.get_secret_value(SecretId=props["SecretArn"])["SecretString"])

    conn = pg8000.native.Connection(
        user=secret["username"],
        password=secret["password"],
        host=props["Host"],
        port=int(props["Port"]),
        database=props["DatabaseName"],
        ssl_context=False,
    )
    try:
        for statement in props["SqlStatements"].split(";"):
            stmt = statement.strip()
            if stmt:
                conn.run(stmt)
    finally:
        conn.close()

    return {"PhysicalResourceId": "db-init"}
"""),
        )
        self.db_init_role = init_role
        self.db_init_function = init_function

        provider = cr.Provider(
            self, "DbInitProvider",
            on_event_handler=init_function,
            vpc=self.vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            security_groups=[self.lambda_sg],
        )
        db_init = CustomResource(
            self, "DbInit",
            service_token=provider.service_token,
            properties={
                "SecretArn": self.db_secret.secret_arn,
                "Host": self.db_cluster.cluster_endpoint.hostname,
                "Port": str(self.db_cluster.cluster_endpoint.port),
                "DatabaseName": self.db_name,
                "SqlStatements": INIT_SQL,
            },
        )
        db_init.node.add_dependency(self.db_cluster)

    def _create_agentcore_role(self) -> iam.Role:
        role = iam.Role(
            self, "AgentCoreRole",
            role_name=f"{self.region}-agentcore-{self.tool_name}-role",
            assumed_by=iam.ServicePrincipal("bedrock-agentcore.amazonaws.com"),
        )
        self.agentcore_policy = iam.Policy(self, "AgentCorePolicy", policy_name="AgentCorePolicy", statements=[
            iam.PolicyStatement(
                sid="BedrockPermissions",
                actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                resources=["arn:aws:bedrock:*::foundation-model/*", "arn:aws:bedrock:*:*:inference-profile/*"],
            ),
            iam.PolicyStatement(
                sid="ECRImageAccess",
                actions=["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:GetAuthorizationToken"],
                resources=["*"],
            ),
            iam.PolicyStatement(
                actions=["logs:DescribeLogStreams", "logs:CreateLogGroup"],
                resources=[f"arn:aws:logs:{self.region}:{self.account}:log-group:/aws/bedrock-agentcore/runtimes/*"],
            ),
            iam.PolicyStatement(
                actions=["logs:CreateLogStream", "logs:PutLogEvents"],
                resources=[f"arn:aws:logs:{self.region}:{self.account}:log-group:/aws/bedrock-agentcore/runtimes/*:log-stream:*"],
            ),
            iam.PolicyStatement(
                sid="XRayTracingPermissions",
                actions=["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules", "xray:GetSamplingTargets"],
                resources=["*"],
            ),
            iam.PolicyStatement(
                actions=["cloudwatch:PutMetricData"],
                resources=["*"],
                conditions={"StringEquals": {"cloudwatch:namespace": "bedrock-agentcore"}},
            ),
            iam.PolicyStatement(
                sid="GetAgentAccessToken",
                actions=["bedrock-agentcore:GetWorkloadAccessToken", "bedrock-agentcore:GetWorkloadAccessTokenForJWT", "bedrock-agentcore:GetWorkloadAccessTokenForUserId"],
                resources=[f"arn:aws:bedrock-agentcore:{self.region}:{self.account}:workload-identity-directory/default*"],
            ),
            iam.PolicyStatement(
                sid="ParameterStoreReadOnly",
                actions=["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath", "ssm:DescribeParameters"],
                resources=["*"],
            ),
            iam.PolicyStatement(
                sid="SecretsManagerReadOnly",
                actions=["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"],
                resources=["*"],
            ),
        ])
        role.attach_inline_policy(self.agentcore_policy)
        return role

    def _create_log_group(self) -> logs.LogGroup:
        return logs.LogGroup(
            self, "AgentCoreLogGroup",
            log_group_name=f"/aws/bedrock-agentcore/runtimes/{self.tool_name}",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )

    def _create_cognito(self):
        user_pool = cognito.UserPool(
            self, "UserPool",
            user_pool_name=f"{self.tool_name}-user-pool",
            self_sign_up_enabled=False,
            removal_policy=RemovalPolicy.DESTROY,
        )
        resource_server = user_pool.add_resource_server(
            "ResourceServer",
            identifier=f"{self.tool_name}-api",
            scopes=[cognito.ResourceServerScope(scope_name="invoke", scope_description="Invoke agent")],
        )
        user_pool_client = user_pool.add_client(
            "UserPoolClient",
            generate_secret=True,
            o_auth=cognito.OAuthSettings(
                flows=cognito.OAuthFlows(client_credentials=True),
                scopes=[cognito.OAuthScope.resource_server(resource_server, cognito.ResourceServerScope(scope_name="invoke", scope_description="Invoke agent"))],
            ),
        )
        domain_prefix = f"{self.tool_name.replace('_', '-')}-{self.account}"
        user_pool_domain = user_pool.add_domain(
            "UserPoolDomain",
            cognito_domain=cognito.CognitoDomainOptions(domain_prefix=domain_prefix),
        )
        return user_pool, user_pool_client, user_pool_domain

    def _store_cognito_credentials(self):
        cr_role = iam.Role(
            self, "StoreCredsRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole")],
            inline_policies={"SecretsAccess": iam.PolicyDocument(statements=[
                iam.PolicyStatement(
                    actions=["secretsmanager:CreateSecret", "secretsmanager:UpdateSecret", "secretsmanager:DeleteSecret", "secretsmanager:DescribeSecret"],
                    resources=[f"arn:aws:secretsmanager:{self.region}:{self.account}:secret:{self.tool_name}/cognito/*"],
                ),
                iam.PolicyStatement(
                    actions=["cognito-idp:DescribeUserPoolClient"],
                    resources=[self.user_pool.user_pool_arn],
                ),
            ])},
        )

        cr_function = lambda_.Function(
            self, "StoreCredsFunction",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="index.handler",
            timeout=Duration.minutes(2),
            role=cr_role,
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
'''),
        )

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

    def _create_agentcore_runtime(self):
        agent_path = Path(__file__).parent.parent.parent.parent / "agentcore-agents" / "text2sql-agent"
        runtime = agentcore.Runtime(
            self, "Text2SqlAgentRuntime",
            runtime_name=self.tool_name,
            agent_runtime_artifact=agentcore.AgentRuntimeArtifact.from_asset(
                str(agent_path), platform=ecr_assets.Platform.LINUX_ARM64,
            ),
            execution_role=self.agentcore_role,
            protocol_configuration=agentcore.ProtocolType.HTTP,
            authorizer_configuration=agentcore.RuntimeAuthorizerConfiguration.using_jwt(
                f"https://cognito-idp.{self.region}.amazonaws.com/{self.user_pool.user_pool_id}/.well-known/openid-configuration",
                [self.user_pool_client.user_pool_client_id],
            ),
            network_configuration=agentcore.RuntimeNetworkConfiguration.using_vpc(
                self,
                vpc=self.vpc,
                vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
                security_groups=[self.runtime_sg],
            ),
            environment_variables={
                "AWS_REGION": self.region,
                "AWS_DEFAULT_REGION": self.region,
                "BEDROCK_MODEL_ID": self.model_id,
                "TOOL_NAME": self.tool_name,
                "DB_ENGINE": "postgresql",
            },
        )
        runtime.node.add_dependency(self.agentcore_policy)
        return runtime

    def _create_ssm_parameters(self):
        ssm.StringParameter(self, "DbHost", parameter_name=f"/{self.tool_name}/config/db_host", string_value=self.db_cluster.cluster_endpoint.hostname)
        ssm.StringParameter(self, "DbPort", parameter_name=f"/{self.tool_name}/config/db_port", string_value=str(self.db_cluster.cluster_endpoint.port))
        ssm.StringParameter(self, "DbName", parameter_name=f"/{self.tool_name}/config/db_name", string_value=self.db_name)
        ssm.StringParameter(self, "DbSecretArn", parameter_name=f"/{self.tool_name}/config/db_secret_arn", string_value=self.db_secret.secret_arn)
        ssm.StringParameter(self, "RuntimeAgentName", parameter_name=f"/{self.tool_name}/runtime/agent_name", string_value=self.tool_name)
        ssm.StringParameter(self, "RuntimeAgentArn", parameter_name=f"/{self.tool_name}/runtime/agent_arn", string_value=self.runtime.agent_runtime_arn)

    def _create_outputs(self):
        CfnOutput(self, "RuntimeArn", value=self.runtime.agent_runtime_arn)
        CfnOutput(self, "RuntimeId", value=self.runtime.agent_runtime_id)
        CfnOutput(self, "UserPoolId", value=self.user_pool.user_pool_id)
        CfnOutput(self, "AuroraEndpoint", value=self.db_cluster.cluster_endpoint.hostname)
        CfnOutput(self, "DatabaseName", value=self.db_name)

    def _apply_cdk_nag_suppressions(self) -> None:
        NagSuppressions.add_resource_suppressions(self.agentcore_policy, [{"id": "AwsSolutions-IAM5", "reason": "Wildcard permissions required."}])
        NagSuppressions.add_resource_suppressions(self.store_creds_role, [{"id": "AwsSolutions-IAM4", "reason": "Lambda basic execution role required."}])
        NagSuppressions.add_resource_suppressions(self.store_creds_function, [{"id": "AwsSolutions-L1", "reason": "Python 3.12 is acceptable."}])
        NagSuppressions.add_resource_suppressions(self.db_init_role, [{"id": "AwsSolutions-IAM4", "reason": "Lambda basic execution role required."}])
        NagSuppressions.add_resource_suppressions(self.db_init_function, [{"id": "AwsSolutions-L1", "reason": "Python 3.12 is acceptable."}])
        NagSuppressions.add_stack_suppressions(self, [
            {"id": "AwsSolutions-IAM4", "reason": "Lambda basic execution role is acceptable."},
            {"id": "AwsSolutions-IAM5", "reason": "Custom resource needs permissions."},
            {"id": "AwsSolutions-COG1", "reason": "Simple password policy for workshop."},
            {"id": "AwsSolutions-COG2", "reason": "MFA not required for workshop."},
            {"id": "AwsSolutions-COG3", "reason": "AdvancedSecurityMode not required."},
            {"id": "AwsSolutions-RDS6", "reason": "IAM authentication not needed for workshop."},
            {"id": "AwsSolutions-RDS10", "reason": "Deletion protection disabled for workshop cleanup."},
            {"id": "AwsSolutions-RDS11", "reason": "Default port acceptable for workshop."},
            {"id": "AwsSolutions-RDS14", "reason": "Backtrack not needed for workshop."},
            {"id": "AwsSolutions-RDS15", "reason": "Multi-AZ not needed for workshop."},
            {"id": "AwsSolutions-VPC7", "reason": "VPC Flow Logs not required for workshop."},
            {"id": "AwsSolutions-SMG4", "reason": "Secret rotation not needed for workshop."},
        ])
