#!/usr/bin/env python3
"""
Test script to demonstrate log analysis agent memory functionality
"""

import json
import os
import sys


# Add parent directory to path to import from common and memory modules
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from bedrock_agentcore.memory import MemoryClient  # noqa: E402
from common.aws_config import AWS_REGION  # noqa: E402
from memory.memory_hooks import MEMORY_NAME  # noqa: E402


def test_memory_setup():
    """Test memory setup and seeding with sample data"""

    # Configuration
    REGION = AWS_REGION or "us-west-2"  # Use detected region or fallback
    CUSTOMER_ID = "customer_test_001"

    print("🧠 Testing Log Analysis Agent Memory Setup")
    print("=" * 50)

    try:
        # Initialize Memory Client
        client = MemoryClient(region_name=REGION)

        # Find existing memory
        memories = client.list_memories()
        memory_id = next((m["id"] for m in memories if m["id"].startswith(MEMORY_NAME)), None)

        if not memory_id:
            print("❌ Memory not found. Please run the agent first to create memory.")
            return

        print(f"✅ Found memory: {memory_id}")

        # Seed with sample user interactions
        sample_interactions = [
            ("I'm investigating application errors in our Paris region for next month's deployment.", "USER"),
            (
                "I'll help you investigate those application errors! Let me analyze the CloudWatch logs for the Paris region. I'll search for error patterns and performance issues related to your upcoming deployment.",
                "ASSISTANT",
            ),
            (
                "I prefer detailed error analysis with stack traces and prefer logs with high verbosity. Focus on errors from the last 7 days.",
                "USER",
            ),
            (
                "Perfect! I'll focus on detailed error analysis with full stack traces from the last 7 days. Let me search for high-verbosity logs that will give us comprehensive insights.",
                "ASSISTANT",
            ),
            ("I also have a preference for Lambda timeout errors over general application errors.", "USER"),
            (
                "Noted! Lambda timeout errors often provide more actionable insights and are critical for deployment success. I'll prioritize Lambda timeout analysis in my investigation.",
                "ASSISTANT",
            ),
        ]

        # Save sample interactions
        client.create_event(
            memory_id=memory_id, actor_id=CUSTOMER_ID, session_id="sample_session_001", messages=sample_interactions
        )
        print("✅ Seeded sample customer interactions")

        # Test memory retrieval
        print("\n📚 Testing Memory Retrieval:")
        print("-" * 30)

        # Get memory strategies
        strategies = client.get_memory_strategies(memory_id)
        namespaces = {i["type"]: i["namespaces"][0] for i in strategies}

        for context_type, namespace_template in namespaces.items():
            namespace = namespace_template.replace("{actorId}", CUSTOMER_ID)

            memories = client.retrieve_memories(
                memory_id=memory_id, namespace=namespace, query="log analysis preferences and requirements", top_k=3
            )

            print(f"\n{context_type.upper()} ({len(memories)} items):")
            for i, memory in enumerate(memories, 1):
                if isinstance(memory, dict):
                    content = memory.get("content", {})
                    if isinstance(content, dict):
                        text = content.get("text", "")[:100] + "..."
                        print(f"  {i}. {text}")

        print("\n" + "=" * 50)
        print("✅ Memory functionality test completed!")
        print(f"Customer ID for testing: {CUSTOMER_ID}")
        print("You can now test the agent with this customer ID to see memory in action.")

    except Exception as e:
        print(f"❌ Error testing memory: {e}")
        import traceback

        traceback.print_exc()


def test_agent_payload():
    """Generate sample payloads for testing the agent"""

    print("\n🧪 Sample Test Payloads:")
    print("=" * 30)

    payloads = [
        {
            "prompt": "I'm analyzing logs in Paris region again. Do you remember my analysis preferences?",
            "customer_id": "customer_test_001",
        },
        {
            "prompt": "Can you analyze some Lambda timeout errors in Rome region with detailed stack traces?",
            "customer_id": "customer_test_001",
        },
        {
            "prompt": "I need log analysis in Tokyo region for production issues. Something different from my usual preferences.",
            "customer_id": "customer_test_001",
        },
    ]

    for i, payload in enumerate(payloads, 1):
        print(f"\nTest Payload {i}:")
        print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    test_memory_setup()
    test_agent_payload()
