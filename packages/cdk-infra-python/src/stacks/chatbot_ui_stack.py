from aws_cdk import (
    CfnOutput,
    CustomResource,
    Duration,
    RemovalPolicy,
    Stack,
    aws_cloudfront as cloudfront,
    aws_cloudfront_origins as origins,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_s3 as s3,
    aws_s3_deployment as s3deploy,
    aws_ssm as ssm,
    custom_resources as cr,
)
from cdk_nag import NagSuppressions
from constructs import Construct
from pathlib import Path
import json


class ChatbotUiStack(Stack):
    """CDK Stack for Chatbot UI static hosting.

    Creates:
    - S3 bucket for static site
    - CloudFront distribution
    - Auto-generated config.json with deployment outputs
    - S3 deployment of built UI assets
    """

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        orchestrator_runtime_arn: str,
        cognito_user_pool_id: str,
        cognito_client_id: str,
        cognito_secret_name: str = "orchestrator_agent/cognito/credentials",
        identity_pool_id: str = "",
        document_bucket_name: str = "",
        app_title: str = "AI Workshop",
        app_subtitle: str = "Multi-Agent Orchestrator",
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.orchestrator_runtime_arn = orchestrator_runtime_arn
        self.cognito_user_pool_id = cognito_user_pool_id
        self.cognito_client_id = cognito_client_id
        self.cognito_secret_name = cognito_secret_name
        self.identity_pool_id = identity_pool_id
        self.document_bucket_name = document_bucket_name
        self.app_title = app_title
        self.app_subtitle = app_subtitle

        # Resources
        self.site_bucket = self._create_site_bucket()
        self.distribution = self._create_cloudfront()
        self._deploy_config_json()
        self._deploy_ui_assets()
        self._create_outputs()
        self._apply_cdk_nag_suppressions()

    # ------------------------------------------------------------------
    # S3 Static Site Bucket
    # ------------------------------------------------------------------
    def _create_site_bucket(self) -> s3.Bucket:
        return s3.Bucket(
            self,
            "SiteBucket",
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
        )

    # ------------------------------------------------------------------
    # CloudFront
    # ------------------------------------------------------------------
    def _create_cloudfront(self) -> cloudfront.Distribution:
        oai = cloudfront.OriginAccessIdentity(self, "OAI")
        self.site_bucket.grant_read(oai)

        distribution = cloudfront.Distribution(
            self,
            "Distribution",
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.S3Origin(self.site_bucket, origin_access_identity=oai),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
            ),
            default_root_object="index.html",
            error_responses=[
                cloudfront.ErrorResponse(
                    http_status=403,
                    response_http_status=200,
                    response_page_path="/index.html",
                    ttl=Duration.seconds(0),
                ),
                cloudfront.ErrorResponse(
                    http_status=404,
                    response_http_status=200,
                    response_page_path="/index.html",
                    ttl=Duration.seconds(0),
                ),
            ],
        )
        return distribution

    # ------------------------------------------------------------------
    # Generate and deploy config.json
    # ------------------------------------------------------------------
    def _deploy_config_json(self) -> None:
        config = {
            "region": self.region,
            "agentArn": self.orchestrator_runtime_arn,
            "cognitoSecret": self.cognito_secret_name,
            "documentBucket": self.document_bucket_name,
            "appTitle": self.app_title,
            "appSubtitle": self.app_subtitle,
            "cognito": {
                "userPoolId": self.cognito_user_pool_id,
                "clientId": self.cognito_client_id,
                "identityPoolId": self.identity_pool_id,
            },
        }

        s3deploy.BucketDeployment(
            self,
            "DeployConfig",
            sources=[s3deploy.Source.json_data("config.json", config)],
            destination_bucket=self.site_bucket,
            cache_control=[s3deploy.CacheControl.no_cache()],
        )

    # ------------------------------------------------------------------
    # Deploy pre-built UI assets
    # ------------------------------------------------------------------
    def _deploy_ui_assets(self) -> None:
        ui_dist_path = Path(__file__).parent.parent.parent.parent / "chatbot-ui" / "dist"

        if ui_dist_path.exists():
            s3deploy.BucketDeployment(
                self,
                "DeployUiAssets",
                sources=[s3deploy.Source.asset(str(ui_dist_path))],
                destination_bucket=self.site_bucket,
                exclude=["config.json"],
                distribution=self.distribution,
                distribution_paths=["/*"],
            )

    # ------------------------------------------------------------------
    # Outputs
    # ------------------------------------------------------------------
    def _create_outputs(self) -> None:
        CfnOutput(
            self,
            "CloudFrontUrl",
            value=f"https://{self.distribution.distribution_domain_name}",
            description="Chatbot UI URL",
        )
        CfnOutput(self, "SiteBucketName", value=self.site_bucket.bucket_name, description="S3 bucket for UI static files")
        CfnOutput(self, "DistributionId", value=self.distribution.distribution_id, description="CloudFront distribution ID")

    # ------------------------------------------------------------------
    # CDK Nag
    # ------------------------------------------------------------------
    def _apply_cdk_nag_suppressions(self) -> None:
        NagSuppressions.add_stack_suppressions(
            self,
            [
                {"id": "AwsSolutions-IAM4", "reason": "Lambda basic execution role required for BucketDeployment."},
                {"id": "AwsSolutions-IAM5", "reason": "BucketDeployment needs S3 wildcard."},
                {"id": "AwsSolutions-S1", "reason": "S3 access logs not required for workshop."},
                {"id": "AwsSolutions-CFR1", "reason": "Geo restriction not required for workshop."},
                {"id": "AwsSolutions-CFR2", "reason": "WAF not required for workshop."},
                {"id": "AwsSolutions-CFR4", "reason": "Custom SSL certificate not required for workshop."},
                {"id": "AwsSolutions-L1", "reason": "BucketDeployment uses managed runtime."},
            ],
        )
