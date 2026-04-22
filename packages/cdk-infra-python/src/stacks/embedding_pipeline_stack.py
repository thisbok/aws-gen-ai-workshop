import os

from aws_cdk import (
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
    aws_cognito as cognito,
    aws_ecr_assets as ecr_assets,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_logs as logs,
    aws_s3 as s3,
    aws_s3_notifications as s3n,
    aws_ssm as ssm,
)
from cdk_nag import NagSuppressions
from constructs import Construct
from pathlib import Path
import json


class EmbeddingPipelineStack(Stack):
    """CDK Stack for document embedding pipeline.

    Creates:
    - S3 bucket for document uploads
    - OpenSearch Serverless collection (vector search)
    - Lambda function (Docker) triggered by S3 events
    - Cognito Identity Pool for browser-based S3 access
    """

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        orchestrator_user_pool: cognito.UserPool,
        orchestrator_user_pool_client: cognito.UserPoolClient,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        context = self.node.try_get_context("embedding-pipeline") or {}
        self.tool_name = context.get("tool-name", "embedding_pipeline")
        self.index_name = context.get("index-name", "documents")
        self.embedding_model_id = context.get(
            "embedding-model-id", "amazon.titan-embed-text-v2:0"
        )
        self.embedding_mode = os.environ.get("EMBEDDING_MODE", "text")
        self.vision_model_id = context.get(
            "vision-model-id", "global.anthropic.claude-sonnet-4-6"
        )

        self.orchestrator_user_pool = orchestrator_user_pool
        self.orchestrator_user_pool_client = orchestrator_user_pool_client

        # Resources
        self.document_bucket = self._create_document_bucket()
        self.opensearch_collection = self._create_opensearch_collection()
        self.identity_pool = self._create_identity_pool()
        self.lambda_function = self._create_lambda()
        self._add_s3_trigger()
        self._create_ssm_parameters()
        self._apply_cdk_nag_suppressions()
        self._create_outputs()

    # ------------------------------------------------------------------
    # S3
    # ------------------------------------------------------------------
    def _create_document_bucket(self) -> s3.Bucket:
        prefix = self.tool_name.replace("_", "-")
        bucket = s3.Bucket(
            self,
            "DocumentBucket",
            bucket_name=f"{prefix}-docs-{self.account}-{self.region}",
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
            cors=[
                s3.CorsRule(
                    allowed_methods=[s3.HttpMethods.GET, s3.HttpMethods.PUT, s3.HttpMethods.POST],
                    allowed_origins=["*"],
                    allowed_headers=["*"],
                    max_age=3600,
                )
            ],
        )
        return bucket

    # ------------------------------------------------------------------
    # OpenSearch Serverless
    # ------------------------------------------------------------------
    def _create_opensearch_collection(self):
        from aws_cdk import aws_opensearchserverless as aoss

        collection_name = self.tool_name.replace("_", "-")

        # Encryption policy
        enc_policy = aoss.CfnSecurityPolicy(
            self,
            "EncryptionPolicy",
            name=f"{collection_name}-enc",
            type="encryption",
            description="Encryption policy for embedding pipeline collection",
            policy=json.dumps({
                "Rules": [{"ResourceType": "collection", "Resource": [f"collection/{collection_name}"]}],
                "AWSOwnedKey": True,
            }),
        )

        # Network policy - allow public access
        net_policy = aoss.CfnSecurityPolicy(
            self,
            "NetworkPolicy",
            name=f"{collection_name}-net",
            type="network",
            description="Network policy for embedding pipeline collection",
            policy=json.dumps([{
                "Rules": [
                    {"ResourceType": "collection", "Resource": [f"collection/{collection_name}"]},
                    {"ResourceType": "dashboard", "Resource": [f"collection/{collection_name}"]},
                ],
                "AllowFromPublic": True,
            }]),
        )

        collection = aoss.CfnCollection(
            self,
            "Collection",
            name=collection_name,
            type="VECTORSEARCH",
            description="Document embeddings for RAG pipeline",
        )
        collection.add_dependency(enc_policy)
        collection.add_dependency(net_policy)

        self.collection_endpoint = collection.attr_collection_endpoint
        self.collection_arn = collection.attr_arn
        return collection

    # ------------------------------------------------------------------
    # Cognito Identity Pool (for browser S3 access)
    # ------------------------------------------------------------------
    def _create_identity_pool(self) -> cognito.CfnIdentityPool:
        identity_pool = cognito.CfnIdentityPool(
            self,
            "IdentityPool",
            identity_pool_name=f"{self.tool_name}_identity_pool",
            allow_unauthenticated_identities=False,
            cognito_identity_providers=[
                cognito.CfnIdentityPool.CognitoIdentityProviderProperty(
                    client_id=self.orchestrator_user_pool_client.user_pool_client_id,
                    provider_name=self.orchestrator_user_pool.user_pool_provider_name,
                )
            ],
        )

        # Authenticated role with S3 access
        auth_role = iam.Role(
            self,
            "CognitoAuthRole",
            assumed_by=iam.FederatedPrincipal(
                "cognito-identity.amazonaws.com",
                conditions={
                    "StringEquals": {"cognito-identity.amazonaws.com:aud": identity_pool.ref},
                    "ForAnyValue:StringLike": {"cognito-identity.amazonaws.com:amr": "authenticated"},
                },
                assume_role_action="sts:AssumeRoleWithWebIdentity",
            ),
        )
        auth_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:PutObject", "s3:GetObject", "s3:ListBucket"],
                resources=[
                    self.document_bucket.bucket_arn,
                    f"{self.document_bucket.bucket_arn}/*",
                ],
            )
        )

        cognito.CfnIdentityPoolRoleAttachment(
            self,
            "IdentityPoolRoles",
            identity_pool_id=identity_pool.ref,
            roles={"authenticated": auth_role.role_arn},
        )

        self.auth_role = auth_role
        return identity_pool

    # ------------------------------------------------------------------
    # Lambda
    # ------------------------------------------------------------------
    def _create_lambda(self) -> lambda_.DockerImageFunction:
        pipeline_path = Path(__file__).parent.parent.parent.parent / "embedding-pipeline"

        lambda_role = iam.Role(
            self,
            "LambdaRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AWSLambdaBasicExecutionRole"),
            ],
        )

        # S3 read
        lambda_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:GetObject", "s3:HeadObject"],
                resources=[f"{self.document_bucket.bucket_arn}/*"],
            )
        )
        # Bedrock invoke
        lambda_role.add_to_policy(
            iam.PolicyStatement(
                actions=["bedrock:InvokeModel"],
                resources=["arn:aws:bedrock:*::foundation-model/*"],
            )
        )
        # OpenSearch Serverless
        lambda_role.add_to_policy(
            iam.PolicyStatement(
                actions=["aoss:APIAccessAll"],
                resources=[self.collection_arn],
            )
        )

        # AOSS data access policy
        from aws_cdk import aws_opensearchserverless as aoss

        collection_name = self.tool_name.replace("_", "-")
        aoss.CfnAccessPolicy(
            self,
            "DataAccessPolicy",
            name=f"{collection_name}-data",
            type="data",
            description="Data access policy for embedding pipeline Lambda",
            policy=json.dumps([{
                "Rules": [
                    {"ResourceType": "index", "Resource": [f"index/{collection_name}/*"], "Permission": ["aoss:*"]},
                    {"ResourceType": "collection", "Resource": [f"collection/{collection_name}"], "Permission": ["aoss:*"]},
                ],
                "Principal": [lambda_role.role_arn],
            }]),
        )

        fn = lambda_.DockerImageFunction(
            self,
            "EmbeddingFunction",
            function_name=f"{self.tool_name}-handler",
            code=lambda_.DockerImageCode.from_image_asset(
                str(pipeline_path),
                platform=ecr_assets.Platform.LINUX_ARM64,
            ),
            architecture=lambda_.Architecture.ARM_64,
            memory_size=3008,
            timeout=Duration.minutes(15),
            role=lambda_role,
            environment={
                "OPENSEARCH_ENDPOINT": self.collection_endpoint,
                "OPENSEARCH_INDEX": self.index_name,
                "EMBEDDING_MODEL_ID": self.embedding_model_id,
                "EMBEDDING_MODE": self.embedding_mode,
                "VISION_MODEL_ID": self.vision_model_id,
                "DOCUMENTS_BUCKET": self.document_bucket.bucket_name,
            },
            log_retention=logs.RetentionDays.TWO_WEEKS,
        )

        self.lambda_role = lambda_role
        return fn

    # ------------------------------------------------------------------
    # S3 Event Trigger
    # ------------------------------------------------------------------
    def _add_s3_trigger(self) -> None:
        self.document_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.LambdaDestination(self.lambda_function),
            s3.NotificationKeyFilter(prefix="uploads/"),
        )

    # ------------------------------------------------------------------
    # SSM Parameters
    # ------------------------------------------------------------------
    def _create_ssm_parameters(self) -> None:
        ssm.StringParameter(
            self,
            "DocumentBucketParam",
            parameter_name=f"/{self.tool_name}/config/document_bucket",
            string_value=self.document_bucket.bucket_name,
        )
        ssm.StringParameter(
            self,
            "OpensearchEndpointParam",
            parameter_name=f"/{self.tool_name}/config/opensearch_endpoint",
            string_value=self.collection_endpoint,
        )
        ssm.StringParameter(
            self,
            "OpensearchIndexParam",
            parameter_name=f"/{self.tool_name}/config/opensearch_index",
            string_value=self.index_name,
        )
        ssm.StringParameter(
            self,
            "IdentityPoolIdParam",
            parameter_name=f"/{self.tool_name}/config/identity_pool_id",
            string_value=self.identity_pool.ref,
        )

    # ------------------------------------------------------------------
    # Outputs
    # ------------------------------------------------------------------
    def _create_outputs(self) -> None:
        CfnOutput(self, "DocumentBucketName", value=self.document_bucket.bucket_name, description="S3 bucket for document uploads")
        CfnOutput(self, "CollectionEndpoint", value=self.collection_endpoint, description="OpenSearch Serverless endpoint")
        CfnOutput(self, "IdentityPoolId", value=self.identity_pool.ref, description="Cognito Identity Pool ID for browser S3 access")
        CfnOutput(self, "LambdaFunctionName", value=self.lambda_function.function_name, description="Embedding pipeline Lambda function")

    # ------------------------------------------------------------------
    # CDK Nag
    # ------------------------------------------------------------------
    def _apply_cdk_nag_suppressions(self) -> None:
        NagSuppressions.add_resource_suppressions(
            self.lambda_role,
            [{"id": "AwsSolutions-IAM4", "reason": "Lambda basic execution role required."}],
        )
        NagSuppressions.add_resource_suppressions(
            self.auth_role,
            [{"id": "AwsSolutions-IAM5", "reason": "S3 wildcard needed for user uploads."}],
        )
        NagSuppressions.add_stack_suppressions(
            self,
            [
                {"id": "AwsSolutions-IAM5", "reason": "Wildcard permissions required for Bedrock and AOSS."},
                {"id": "AwsSolutions-S1", "reason": "S3 access logs not required for workshop."},
                {"id": "AwsSolutions-L1", "reason": "Docker Lambda uses custom runtime."},
            ],
        )
