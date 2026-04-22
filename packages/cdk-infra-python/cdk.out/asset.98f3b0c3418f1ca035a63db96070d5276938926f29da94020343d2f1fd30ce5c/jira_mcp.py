#!/usr/bin/env python3
"""
Jira MCP Server

This MCP server provides comprehensive Jira integration capabilities:
- Query Jira issues and projects
- Create and update issues
- Search issues with JQL queries
- Manage issue transitions and workflows
- Handle comments and attachments
- Generate reports and analytics
- Monitor project progress

The server integrates directly with Jira REST API and provides
intelligent issue management and project tracking capabilities.
"""

import asyncio
import json
import logging
import os
import sys
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import boto3
from jira import JIRA
from mcp.server.fastmcp import FastMCP
from typing import Any


# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastMCP server
mcp = FastMCP(host="0.0.0.0", stateless_http=True)

# Initialize AWS SSM client for parameter store
ssm_client = boto3.client('ssm')

def get_jira_config():
    """Get Jira configuration from Parameter Store"""
    try:
        tool_name = os.environ.get('TOOL_NAME', 'jira_mcp')
        
        # Get parameters from Parameter Store
        response = ssm_client.get_parameters(
            Names=[
                f'/{tool_name}/config/jira_base_url',
                f'/{tool_name}/config/jira_email', 
                f'/{tool_name}/config/jira_api_token'
            ],
            WithDecryption=True
        )
        
        config = {}
        for param in response['Parameters']:
            name = param['Name'].split('/')[-1]
            config[name] = param['Value']
            
        return config
    except Exception as e:
        logger.error(f"Error getting Jira config from Parameter Store: {e}")
        return {}

# Get Jira configuration
jira_config = get_jira_config()

# Initialize Jira client with configuration from Parameter Store
try:
    if jira_config.get('jira_base_url') and jira_config.get('jira_email') and jira_config.get('jira_api_token'):
        jira_client = JIRA(
            server=jira_config.get('jira_base_url'),
            basic_auth=(jira_config.get('jira_email'), jira_config.get('jira_api_token'))
        )
        logger.info("✅ Successfully initialized Jira client")
    else:
        logger.warning("⚠️ Jira configuration incomplete, using placeholder mode")
        jira_client = None
except Exception as e:
    logger.error(f"❌ Error initializing Jira client: {e}")
    jira_client = None


@mcp.tool()
def list_projects(limit: int = 50) -> dict[str, Any]:
    """
    List Jira projects accessible to the user.
    
    Args:
        limit: Maximum number of projects to return (default: 50)
    
    Returns:
        Dictionary containing project information or error details
    """
    try:
        if not jira_client:
            return {
                "status": "error",
                "message": "Jira client not initialized. Check configuration."
            }
        
        projects = jira_client.projects()
        
        project_list = []
        for project in projects[:limit]:
            project_list.append({
                "key": project.key,
                "name": project.name,
                "description": getattr(project, 'description', ''),
                "lead": getattr(project.lead, 'displayName', '') if hasattr(project, 'lead') else ''
            })
        
        return {
            "status": "success",
            "projects": project_list,
            "count": len(project_list),
            "limit": limit
        }
    
    except Exception as e:
        logger.error(f"Error listing projects: {e}")
        return {
            "status": "error",
            "message": f"Failed to list projects: {str(e)}"
        }


@mcp.tool()
def search_issues(jql: str = "", limit: int = 50) -> dict[str, Any]:
    """
    Search Jira issues using JQL (Jira Query Language).
    
    Args:
        jql: JQL query string (default: returns recent issues)
        limit: Maximum number of issues to return (default: 50)
    
    Returns:
        Dictionary containing issue information or error details
    """
    try:
        if not jira_client:
            return {
                "status": "error",
                "message": "Jira client not initialized. Check configuration."
            }
        
        if not jql:
            jql = "ORDER BY created DESC"
            
        issues = jira_client.search_issues(jql, maxResults=limit)
        
        issue_list = []
        for issue in issues:
            issue_list.append({
                "key": issue.key,
                "summary": issue.fields.summary,
                "status": issue.fields.status.name,
                "assignee": issue.fields.assignee.displayName if issue.fields.assignee else "Unassigned",
                "reporter": issue.fields.reporter.displayName if issue.fields.reporter else "",
                "created": issue.fields.created,
                "updated": issue.fields.updated
            })
        
        return {
            "status": "success",
            "issues": issue_list,
            "count": len(issue_list),
            "jql": jql,
            "limit": limit
        }
    
    except Exception as e:
        logger.error(f"Error searching issues: {e}")
        return {
            "status": "error",
            "message": f"Failed to search issues: {str(e)}"
        }


@mcp.tool()
def get_issue(issue_key: str) -> dict[str, Any]:
    """
    Get detailed information about a specific Jira issue.
    
    Args:
        issue_key: The issue key (e.g., "PROJ-123")
    
    Returns:
        Dictionary containing detailed issue information or error details
    """
    try:
        if not jira_client:
            return {
                "status": "error",
                "message": "Jira client not initialized. Check configuration."
            }
        
        issue = jira_client.issue(issue_key)
        
        return {
            "status": "success",
            "issue": {
                "key": issue.key,
                "summary": issue.fields.summary,
                "description": issue.fields.description or "",
                "status": issue.fields.status.name,
                "assignee": issue.fields.assignee.displayName if issue.fields.assignee else "Unassigned",
                "reporter": issue.fields.reporter.displayName if issue.fields.reporter else "",
                "created": issue.fields.created,
                "updated": issue.fields.updated,
                "priority": issue.fields.priority.name if issue.fields.priority else "",
                "issueType": issue.fields.issuetype.name
            }
        }
    
    except Exception as e:
        logger.error(f"Error getting issue {issue_key}: {e}")
        return {
            "status": "error",
            "message": f"Failed to get issue {issue_key}: {str(e)}"
        }


@mcp.tool()
def create_issue(
    project_key: str,
    summary: str,
    description: str = "",
    issue_type: str = "Task"
) -> dict[str, Any]:
    """
    Create a new Jira issue.
    
    Args:
        project_key: The project key where the issue will be created
        summary: Brief summary of the issue
        description: Detailed description of the issue
        issue_type: Type of issue (Task, Bug, Story, etc.)
    
    Returns:
        Dictionary containing created issue information or error details
    """
    try:
        if not jira_client:
            return {
                "status": "error",
                "message": "Jira client not initialized. Check configuration."
            }
        
        issue_dict = {
            'project': {'key': project_key},
            'summary': summary,
            'description': description,
            'issuetype': {'name': issue_type}
        }
        
        new_issue = jira_client.create_issue(fields=issue_dict)
        
        return {
            "status": "success",
            "issue": {
                "key": new_issue.key,
                "summary": summary,
                "description": description,
                "project": project_key,
                "issueType": issue_type,
                "status": "Open"
            }
        }
    
    except Exception as e:
        logger.error(f"Error creating issue: {e}")
        return {
            "status": "error",
            "message": f"Failed to create issue: {str(e)}"
        }


# Run the FastMCP server
mcp.run(transport="streamable-http")
