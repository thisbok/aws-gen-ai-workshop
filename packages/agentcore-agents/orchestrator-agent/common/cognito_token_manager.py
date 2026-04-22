"""
Cognito Token Manager for refreshing bearer tokens using Cognito credentials.
Supports both USER_PASSWORD_AUTH and client_credentials (M2M) flows.
"""

import base64
import boto3
import json
import logging
import requests
from botocore.exceptions import ClientError


logger = logging.getLogger(__name__)


class CognitoTokenManager:
    """Manages Cognito authentication tokens for AgentCore communication."""

    def __init__(self, secret_name: str = "orchestrator_agent/cognito/credentials"):
        """
        Initialize the token manager.

        Args:
            secret_name: AWS Secrets Manager secret name containing Cognito credentials
        """
        self.secret_name = secret_name
        self.secrets_client = boto3.client("secretsmanager")
        self._cached_credentials = None

    def _get_cognito_credentials(self) -> dict[str, str]:
        """Retrieve Cognito credentials from AWS Secrets Manager."""
        try:
            if self._cached_credentials is None:
                logger.info(f"Retrieving Cognito credentials from secret: {self.secret_name}")
                secret_value = self.secrets_client.get_secret_value(SecretId=self.secret_name)
                self._cached_credentials = json.loads(secret_value["SecretString"])
                logger.info("Successfully retrieved Cognito credentials")
            return self._cached_credentials
        except ClientError as e:
            logger.error(f"Failed to retrieve Cognito credentials: {e}")
            raise

    def refresh_bearer_token(self) -> str:
        """
        Refresh the bearer token using Cognito authentication.
        Auto-detects flow type based on credentials (client_secret = M2M, password = user auth).
        """
        credentials = self._get_cognito_credentials()
        
        # Check if this is M2M (client_credentials) or user auth flow
        if credentials.get("client_secret") and credentials.get("token_url"):
            return self._refresh_client_credentials_token(credentials)
        else:
            return self._refresh_user_password_token(credentials)

    def _refresh_client_credentials_token(self, credentials: dict) -> str:
        """Refresh token using OAuth2 client_credentials flow (M2M)."""
        try:
            client_id = credentials["client_id"]
            client_secret = credentials["client_secret"]
            token_url = credentials["token_url"]
            scope = credentials.get("scope", "")

            logger.info(f"Refreshing bearer token using client_credentials flow")

            # Create Basic auth header
            auth_string = f"{client_id}:{client_secret}"
            auth_header = base64.b64encode(auth_string.encode()).decode()

            response = requests.post(
                token_url,
                headers={
                    "Authorization": f"Basic {auth_header}",
                    "Content-Type": "application/x-www-form-urlencoded"
                },
                data={"grant_type": "client_credentials", "scope": scope},
                timeout=30
            )
            response.raise_for_status()
            
            bearer_token = response.json()["access_token"]
            logger.info("Successfully refreshed bearer token (client_credentials)")
            return bearer_token

        except Exception as e:
            logger.error(f"Client credentials token refresh failed: {e}")
            raise Exception(f"Token refresh failed: {str(e)}") from e

    def _refresh_user_password_token(self, credentials: dict) -> str:
        """Refresh token using USER_PASSWORD_AUTH flow."""
        try:
            client_id = credentials["client_id"]
            username = credentials.get("username", "")
            password = credentials.get("password", "")

            logger.info(f"Refreshing bearer token for user: {username}")

            cognito_client = boto3.client("cognito-idp")
            auth_response = cognito_client.initiate_auth(
                ClientId=client_id,
                AuthFlow="USER_PASSWORD_AUTH",
                AuthParameters={"USERNAME": username, "PASSWORD": password},
            )

            bearer_token = auth_response["AuthenticationResult"]["AccessToken"]
            logger.info("Successfully refreshed bearer token (user_password)")
            return bearer_token

        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "Unknown")
            error_message = e.response.get("Error", {}).get("Message", str(e))
            logger.error(f"Cognito authentication failed - {error_code}: {error_message}")
            raise Exception(f"Cognito authentication error: {error_message}") from e

    def get_fresh_token(self) -> str:
        """Get a fresh bearer token, refreshing if necessary."""
        return self.refresh_bearer_token()

    def get_cognito_info(self) -> dict[str, str]:
        """Get Cognito configuration information."""
        credentials = self._get_cognito_credentials()
        return {
            "pool_id": credentials.get("user_pool_id"),
            "client_id": credentials.get("client_id"),
            "discovery_url": credentials.get("discovery_url"),
        }
