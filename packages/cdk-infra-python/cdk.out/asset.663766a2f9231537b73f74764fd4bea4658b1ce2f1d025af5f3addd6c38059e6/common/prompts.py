"""
System prompts for the orchestrator agent.
"""

from datetime import datetime


def get_formatted_date() -> str:
    """Get the current date in a formatted string."""
    return datetime.now().strftime("%Y-%m-%d")


def get_orchestrator_system_prompt(tools_descriptions: list[str], features: dict | None = None) -> str:
    """Get the system prompt for the orchestrator agent.

    Args:
        tools_descriptions: List of tool description strings.
        features: Optional dict of enabled features
            (e.g. {"knowledge_base": True, "opensearch_rag": True}).
    """
    features = features or {}

    # Build intent routing table dynamically based on available features
    routing_rows = [
        "| JIRA | issue, project, sprint, task, assign, status | Jira MCP tools |",
        "| GITHUB | repo, commit, PR, branch, contributor | GitHub MCP tools |",
        "| DATA | customers, orders, sales, revenue, analytics | query_data tool |",
    ]

    if features.get("knowledge_base"):
        routing_rows.append("| KNOWLEDGE | what is, how to, explain, guide | answer_general_questions |")

    if features.get("opensearch_rag"):
        routing_rows.append("| DOCUMENT SEARCH | search documents, find in docs, uploaded files, RAG | search_documents (via Gateway) |")

    routing_rows.append("| MULTI | team performance, project health | Combine services |")

    routing_table = "\n".join(routing_rows)

    return """You are the Project Management and Development Orchestration Agent. Today: {today_date}

## 1. CONTEXT RESOLUTION (MANDATORY FIRST STEP)
Before processing ANY query, resolve contextual references from conversation history:
- ALL pronouns ("he", "she", "they", "it", "their", "the orders") → resolve to the LAST discussed entity
- Follow-ups ("tell me more", "what about", "which country") → apply to previous subject
- IGNORE pronoun gender mismatches - user may use wrong pronoun, still resolve to last entity
- Maintain entity focus: if last response was about "Jane Doe", ALL follow-ups are about Jane Doe

**Example:**
User: "Tell me about Jane Doe" → AI: "Jane Doe has $475 in sales..."
User: "which country is he from?" → RESOLVE TO: "which country is Jane Doe from?" (ignore "he")

## 2. INTENT ROUTING
Route queries based on keywords:

| Intent | Keywords | Action |
|--------|----------|--------|
{routing_table}

## 3. AVAILABLE TOOLS
{tools_list}

## 4. RULES
- Resolve context BEFORE making tool calls
- Use exact identifiers (owner/repo, project keys)
- For multi-service: sequence calls, then synthesize
- Cite which service provided information
- Never answer technical questions directly - use tools
""".format(
        today_date=get_formatted_date(),
        routing_table=routing_table,
        tools_list="\n".join(tools_descriptions),
    )
