import aws_cdk as cdk
from aws_cdk import (
    Stack,
    aws_ssm as ssm,
    RemovalPolicy,
)
from constructs import Construct
from cdklabs.generative_ai_cdk_constructs import bedrock


class KnowledgeBaseStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Get web crawler URL from context
        web_crawler_url = self.node.try_get_context("webCrawlerUrl") or "https://en.wikipedia.org/wiki/Artificial_intelligence"

        # Create Knowledge Base using GenAI CDK constructs
        knowledge_base = bedrock.VectorKnowledgeBase(
            self,
            "WorkshopKnowledgeBase",
            embeddings_model=bedrock.BedrockFoundationModel.TITAN_EMBED_TEXT_V2_1024,
            description="Knowledge Base for Workshop",
        )

        # Web Crawler Data Source
        web_data_source = bedrock.WebCrawlerDataSource(
            self,
            "WebCrawlerDataSource",
            knowledge_base=knowledge_base,
            data_source_name="workshop-web-crawler",
            source_urls=[web_crawler_url],
            chunking_strategy=bedrock.ChunkingStrategy.fixed_size(
                max_tokens=500,
                overlap_percentage=20,
            ),
        )

        # Store Knowledge Base ID in Parameter Store
        ssm.StringParameter(
            self,
            "KnowledgeBaseIdParameter",
            parameter_name="/workshop/knowledge_base/kb_id",
            string_value=knowledge_base.knowledge_base_id,
            description="Workshop Knowledge Base ID",
        )

        # Outputs
        cdk.CfnOutput(
            self,
            "KnowledgeBaseId",
            value=knowledge_base.knowledge_base_id,
            description="Bedrock Knowledge Base ID",
        )

        cdk.CfnOutput(
            self,
            "KnowledgeBaseArn",
            value=knowledge_base.knowledge_base_arn,
            description="Bedrock Knowledge Base ARN",
        )

        cdk.CfnOutput(
            self,
            "WebCrawlerUrl",
            value=web_crawler_url,
            description="Web crawler URL configured for the knowledge base",
        )
