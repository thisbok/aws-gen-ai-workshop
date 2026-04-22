"""
SigV4 Authentication for AgentCore Gateway
Based on: https://github.com/aws-samples/sample-strands-agent-with-agentcore
"""

import boto3
import httpx
from typing import Generator, Optional
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest


class SigV4HTTPXAuth(httpx.Auth):
    """HTTPX Auth class that signs requests with AWS SigV4."""

    def __init__(self, service: str = "bedrock-agentcore", region: Optional[str] = None):
        session = boto3.Session()
        credentials = session.get_credentials()
        if credentials is None:
            raise ValueError("No AWS credentials found")
        
        if region is None:
            region = session.region_name or "us-east-1"
        
        self.signer = SigV4Auth(credentials, service, region)

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        headers = dict(request.headers)
        headers.pop("connection", None)
        
        aws_request = AWSRequest(
            method=request.method,
            url=str(request.url),
            data=request.content,
            headers=headers,
        )
        self.signer.add_auth(aws_request)
        request.headers.update(dict(aws_request.headers))
        yield request


def get_sigv4_auth(region: str = "us-east-1") -> SigV4HTTPXAuth:
    """Get SigV4 auth handler for Gateway requests."""
    return SigV4HTTPXAuth(service="bedrock-agentcore", region=region)
