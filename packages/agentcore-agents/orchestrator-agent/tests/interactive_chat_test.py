#!/usr/bin/env python3
"""
Interactive Chat Test for Log Analysis Agent

This script provides a back-and-forth conversation interface to test
the log analysis agent's chatbot functionality with memory persistence.
"""

import boto3
import json
import os
import requests
import sys
import uuid
from boto3.session import Session


# Add parent directory to path to import from common and memory modules
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from common.cognito_token_manager import CognitoTokenManager  # noqa: E402


class OrchestratorChatTester:
    def __init__(self):
        self.session = Session()
        self.region = self.session.region_name
        self.conversation_id = str(uuid.uuid4())
        self.customer_id = str(uuid.uuid4())
        self.chat_history = []  # Initialize chat history

        print(f"🌍 Using AWS region: {self.region}")
        print(f"💬 Conversation ID: {self.conversation_id}")
        print(f"💬 Customer ID: {self.customer_id}")

        # Initialize connection
        self._setup_connection()

    def _setup_connection(self):
        """Setup connection to AgentCore service"""
        try:
            # Get agent ARN from parameter store
            ssm_client = boto3.client("ssm", region_name=self.region)
            agent_arn_response = ssm_client.get_parameter(Name="/orchestrator_agent/runtime/agent_arn")
            self.agent_arn = agent_arn_response["Parameter"]["Value"]
            print(f"🤖 Agent ARN: {self.agent_arn}")

            # Setup URL
            encoded_arn = self.agent_arn.replace(":", "%3A").replace("/", "%2F")
            self.url = f"https://bedrock-agentcore.{self.region}.amazonaws.com/runtimes/{encoded_arn}/invocations"

            # Get authentication token
            token_manager = CognitoTokenManager(secret_name="orchestrator_agent/cognito/credentials")
            self.bearer_token = token_manager.get_fresh_token()
            print("🔐 Authentication token retrieved")

            # Setup headers
            self.headers = {"authorization": f"Bearer {self.bearer_token}", "Content-Type": "application/json"}

            # self.url="http://0.0.0.0:8080/invocations"
            # self.headers = {"Content-Type": "application/json"}

        except Exception as e:
            print(f"❌ Error setting up connection: {e}")
            sys.exit(1)

    def send_message(self, prompt):
        """Send a message to the agent and get response"""
        try:
            payload = json.dumps(
                {"prompt": prompt, "session_id": self.conversation_id, "customer_id": self.customer_id}
            )

            response = requests.post(self.url, headers=self.headers, data=payload, stream=True)

            if response.status_code == 200:
                agent_text = ""

                for line in response.iter_lines():
                    if not line:
                        continue

                    line_str = line.decode("utf-8")
                    if not line_str.startswith("data: "):
                        continue

                    data = line_str[6:]

                    try:
                        parsed = json.loads(data)

                        if isinstance(parsed, str):
                            parsed = json.loads(parsed)

                        if isinstance(parsed, dict):
                            if "event" in parsed and isinstance(parsed["event"], dict):
                                if "contentBlockDelta" in parsed["event"]:
                                    delta = parsed["event"]["contentBlockDelta"].get("delta", {})
                                    if "text" in delta:
                                        text_chunk = delta["text"]
                                        agent_text += text_chunk
                                        print(text_chunk, end="", flush=True)
                    except (json.JSONDecodeError, TypeError):
                        continue

                print()  # New line after streaming
                self.chat_history.append({"user": prompt, "agent": agent_text})
                return agent_text if agent_text else "No response received"
            else:
                error_msg = f"Error {response.status_code}: {response.text}"
                print(f"❌ {error_msg}")
                return None

        except Exception as e:
            import traceback

            print(f"❌ Error sending message: {e}")
            print(traceback.format_exc())
            return None

    def start_conversation(self):
        """Start interactive conversation"""
        print("\n" + "=" * 60)
        print("📊 LOG ANALYSIS AGENT - INTERACTIVE CHAT TEST")
        print("=" * 60)
        print("Type 'quit' to exit, 'history' to see conversation history")
        print("Type 'clear' to start a new conversation")
        print("-" * 60)

        while True:
            try:
                # Get user input
                user_input = input("\n👤 You: ").strip()

                if not user_input:
                    continue

                # Handle special commands
                if user_input.lower() == "quit":
                    print("\n👋 Goodbye! Thanks for testing the log analysis agent.")
                    break

                elif user_input.lower() == "history":
                    self._show_history()
                    continue

                elif user_input.lower() == "clear":
                    self._clear_conversation()
                    continue

                # Send message to agent
                print("🤖 Agent: ", end="", flush=True)
                response = self.send_message(user_input)

                if response:
                    print(response)
                else:
                    print("Sorry, I couldn't process your request. Please try again.")

            except KeyboardInterrupt:
                print("\n\n👋 Chat interrupted. Goodbye!")
                break
            except Exception as e:
                print(f"\n❌ Unexpected error: {e}")

    def _show_history(self):
        """Show conversation history"""
        if not self.chat_history:
            print("📝 No conversation history yet.")
            return

        print(f"\n📝 Conversation History (ID: {self.conversation_id})")
        print("-" * 50)
        for i, turn in enumerate(self.chat_history, 1):
            print(f"{i}. 👤 You: {turn['user']}")
            print(f"   🤖 Agent: {turn['agent']}")
            print()

    def _clear_conversation(self):
        """Clear conversation and start fresh"""
        self.conversation_id = str(uuid.uuid4())
        self.chat_history = []
        print(f"🔄 Started new conversation (ID: {self.conversation_id})")


def run_sample_conversation():
    """Run a sample conversation for testing"""
    tester = OrchestratorChatTester()

    sample_messages = [
        "Hello! I'm analyzing application logs in New York region for next month.",
        "I need to investigate errors for 2 services from July 15th to July 18th, 2025.",
        "What error patterns do you see in the logs?",
        "Can you tell me more about the Lambda timeout errors?",
        "I'd like to analyze the root cause of these timeout issues.",
        "What's my analysis session ID?",
    ]

    print("\n🧪 Running sample conversation...")
    print("=" * 60)

    for i, message in enumerate(sample_messages, 1):
        print(f"\n{i}. 👤 User: {message}")
        print("🤖 Agent: ", end="", flush=True)

        response = tester.send_message(message)
        if response:
            print(response)
        else:
            print("Error getting response")

        # Small delay for readability
        import time

        time.sleep(1)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--sample":
        run_sample_conversation()
    else:
        tester = OrchestratorChatTester()
        tester.start_conversation()
