#!/usr/bin/env python3
"""
Asana MCP Server — Sample

Provides project management capabilities via Asana REST API:
- List workspaces and projects
- Search and create tasks
- Update task status

Usage:
  1. Copy this directory to packages/agentcore-mcp-servers/asana-mcp/
  2. Create CDK stack (clone github_mcp_stack.py, see CUSTOMIZATION_GUIDE.md)
  3. Add to Gateway stack constructor
  4. Deploy — orchestrator auto-discovers tools via Gateway
"""

import json
import logging
import os
from typing import Any

import boto3
import requests
from mcp.server.fastmcp import FastMCP

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

mcp = FastMCP(host="0.0.0.0", stateless_http=True)
ssm_client = boto3.client("ssm")


def get_config() -> dict:
    """Get Asana configuration from Parameter Store."""
    tool_name = os.environ.get("TOOL_NAME", "asana_mcp")
    try:
        response = ssm_client.get_parameters(
            Names=[f"/{tool_name}/config/asana_token"],
            WithDecryption=True,
        )
        return {p["Name"].split("/")[-1]: p["Value"] for p in response["Parameters"]}
    except Exception as e:
        logger.error(f"Config error: {e}")
        return {}


config = get_config()

session = requests.Session()
if config.get("asana_token"):
    session.headers.update({
        "Authorization": f"Bearer {config['asana_token']}",
        "Accept": "application/json",
    })
    logger.info("Asana API client initialized")
else:
    logger.warning("Asana token not configured")

ASANA_BASE = "https://app.asana.com/api/1.0"


@mcp.tool()
def list_workspaces() -> dict[str, Any]:
    """
    List all Asana workspaces accessible to the user.

    Returns:
        Dictionary containing workspace list
    """
    try:
        resp = session.get(f"{ASANA_BASE}/workspaces")
        if resp.status_code != 200:
            return {"status": "error", "message": f"HTTP {resp.status_code}"}
        data = resp.json().get("data", [])
        return {
            "status": "success",
            "workspaces": [{"gid": w["gid"], "name": w["name"]} for w in data],
            "count": len(data),
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@mcp.tool()
def list_projects(workspace_gid: str) -> dict[str, Any]:
    """
    List projects in an Asana workspace.

    Args:
        workspace_gid: The workspace GID

    Returns:
        Dictionary containing project list
    """
    try:
        resp = session.get(f"{ASANA_BASE}/workspaces/{workspace_gid}/projects")
        if resp.status_code != 200:
            return {"status": "error", "message": f"HTTP {resp.status_code}"}
        data = resp.json().get("data", [])
        return {
            "status": "success",
            "projects": [{"gid": p["gid"], "name": p["name"]} for p in data],
            "count": len(data),
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@mcp.tool()
def search_tasks(
    workspace_gid: str, query: str, limit: int = 10
) -> dict[str, Any]:
    """
    Search for tasks in an Asana workspace.

    Args:
        workspace_gid: The workspace GID
        query: Search text
        limit: Maximum results (default 10)

    Returns:
        Dictionary containing matching tasks
    """
    try:
        resp = session.get(
            f"{ASANA_BASE}/workspaces/{workspace_gid}/tasks/search",
            params={"text": query, "limit": limit},
        )
        if resp.status_code != 200:
            return {"status": "error", "message": f"HTTP {resp.status_code}"}
        data = resp.json().get("data", [])
        tasks = []
        for t in data:
            tasks.append({
                "gid": t["gid"],
                "name": t.get("name", ""),
                "completed": t.get("completed", False),
                "assignee": t.get("assignee", {}).get("name") if t.get("assignee") else None,
                "due_on": t.get("due_on"),
            })
        return {"status": "success", "tasks": tasks, "count": len(tasks)}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@mcp.tool()
def get_task(task_gid: str) -> dict[str, Any]:
    """
    Get detailed information about a specific Asana task.

    Args:
        task_gid: The task GID

    Returns:
        Dictionary containing task details
    """
    try:
        resp = session.get(f"{ASANA_BASE}/tasks/{task_gid}")
        if resp.status_code != 200:
            return {"status": "error", "message": f"HTTP {resp.status_code}"}
        t = resp.json().get("data", {})
        return {
            "status": "success",
            "task": {
                "gid": t["gid"],
                "name": t.get("name", ""),
                "notes": t.get("notes", ""),
                "completed": t.get("completed", False),
                "assignee": t.get("assignee", {}).get("name") if t.get("assignee") else None,
                "due_on": t.get("due_on"),
                "projects": [p["name"] for p in t.get("projects", [])],
                "tags": [tag["name"] for tag in t.get("tags", [])],
                "created_at": t.get("created_at"),
                "modified_at": t.get("modified_at"),
            },
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@mcp.tool()
def create_task(
    project_gid: str,
    name: str,
    notes: str = "",
    due_on: str = "",
) -> dict[str, Any]:
    """
    Create a new task in an Asana project.

    Args:
        project_gid: The project GID
        name: Task name
        notes: Task description
        due_on: Due date (YYYY-MM-DD format, optional)

    Returns:
        Dictionary containing created task details
    """
    try:
        body: dict[str, Any] = {
            "data": {
                "name": name,
                "notes": notes,
                "projects": [project_gid],
            }
        }
        if due_on:
            body["data"]["due_on"] = due_on

        resp = session.post(f"{ASANA_BASE}/tasks", json=body)
        if resp.status_code not in (200, 201):
            return {"status": "error", "message": f"HTTP {resp.status_code}: {resp.text[:200]}"}
        t = resp.json().get("data", {})
        return {
            "status": "success",
            "task": {
                "gid": t["gid"],
                "name": t.get("name", ""),
                "permalink_url": t.get("permalink_url", ""),
            },
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


mcp.run(transport="streamable-http")
