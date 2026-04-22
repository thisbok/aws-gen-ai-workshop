#!/usr/bin/env python3
"""
GitHub MCP Server

This MCP server provides comprehensive GitHub integration capabilities:
- Repository statistics and information
- Code analysis and metrics
- Commit history and contributor data
- Issue and pull request management
- Branch and release information
- Repository insights and analytics

The server integrates directly with GitHub REST API and provides
intelligent repository management and code analysis capabilities.
"""

import asyncio
import json
import logging
import os
import sys
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import boto3
import requests
from mcp.server.fastmcp import FastMCP


# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastMCP server
mcp = FastMCP(host="0.0.0.0", stateless_http=True)

# Initialize AWS SSM client for parameter store
ssm_client = boto3.client('ssm')

def get_github_config():
    """Get GitHub configuration from Parameter Store"""
    try:
        tool_name = os.environ.get('TOOL_NAME', 'github_mcp')
        
        response = ssm_client.get_parameters(
            Names=[
                f'/{tool_name}/config/github_token',
                f'/{tool_name}/config/github_username'
            ],
            WithDecryption=True
        )
        
        config = {}
        for param in response['Parameters']:
            name = param['Name'].split('/')[-1]
            config[name] = param['Value']
            
        return config
    except Exception as e:
        logger.error(f"Error getting GitHub config from Parameter Store: {e}")
        return {}

# Get GitHub configuration
github_config = get_github_config()

# Initialize GitHub API session
session = requests.Session()
if github_config.get('github_token'):
    session.headers.update({
        'Authorization': f"token {github_config.get('github_token')}",
        'Accept': 'application/vnd.github.v3+json'
    })
    logger.info("✅ Successfully initialized GitHub API client")
else:
    logger.warning("⚠️ GitHub token not configured, using unauthenticated requests")


@mcp.tool()
def get_repository_info(owner: str, repo: str) -> dict[str, Any]:
    """
    Get detailed information about a GitHub repository.
    
    Args:
        owner: Repository owner (username or organization)
        repo: Repository name
    
    Returns:
        Dictionary containing repository information or error details
    """
    try:
        url = f"https://api.github.com/repos/{owner}/{repo}"
        response = session.get(url)
        
        if response.status_code != 200:
            return {
                "status": "error",
                "message": f"Failed to fetch repository: {response.status_code}"
            }
        
        data = response.json()
        
        return {
            "status": "success",
            "repository": {
                "name": data["name"],
                "full_name": data["full_name"],
                "description": data.get("description", ""),
                "language": data.get("language", ""),
                "stars": data["stargazers_count"],
                "forks": data["forks_count"],
                "watchers": data["watchers_count"],
                "open_issues": data["open_issues_count"],
                "size": data["size"],
                "created_at": data["created_at"],
                "updated_at": data["updated_at"],
                "pushed_at": data["pushed_at"],
                "default_branch": data["default_branch"],
                "topics": data.get("topics", []),
                "license": data["license"]["name"] if data.get("license") else None,
                "private": data["private"]
            }
        }
    
    except Exception as e:
        logger.error(f"Error getting repository info: {e}")
        return {
            "status": "error",
            "message": f"Failed to get repository info: {str(e)}"
        }


@mcp.tool()
def get_repository_statistics(owner: str, repo: str) -> dict[str, Any]:
    """
    Get comprehensive statistics for a GitHub repository.
    
    Args:
        owner: Repository owner (username or organization)
        repo: Repository name
    
    Returns:
        Dictionary containing repository statistics or error details
    """
    try:
        # Get languages
        lang_url = f"https://api.github.com/repos/{owner}/{repo}/languages"
        lang_response = session.get(lang_url)
        languages = lang_response.json() if lang_response.status_code == 200 else {}
        
        # Get contributors
        contrib_url = f"https://api.github.com/repos/{owner}/{repo}/contributors"
        contrib_response = session.get(contrib_url)
        contributors = contrib_response.json() if contrib_response.status_code == 200 else []
        
        # Get commit activity
        activity_url = f"https://api.github.com/repos/{owner}/{repo}/stats/commit_activity"
        activity_response = session.get(activity_url)
        commit_activity = activity_response.json() if activity_response.status_code == 200 else []
        
        return {
            "status": "success",
            "statistics": {
                "languages": languages,
                "total_contributors": len(contributors),
                "top_contributors": [
                    {
                        "login": c["login"],
                        "contributions": c["contributions"]
                    } for c in contributors[:10]
                ],
                "commit_activity": commit_activity,
                "total_commits": sum(week["total"] for week in commit_activity) if commit_activity else 0
            }
        }
    
    except Exception as e:
        logger.error(f"Error getting repository statistics: {e}")
        return {
            "status": "error",
            "message": f"Failed to get repository statistics: {str(e)}"
        }


@mcp.tool()
def get_recent_commits(owner: str, repo: str, limit: int = 10) -> dict[str, Any]:
    """
    Get recent commits from a GitHub repository.
    
    Args:
        owner: Repository owner (username or organization)
        repo: Repository name
        limit: Maximum number of commits to return (default: 10)
    
    Returns:
        Dictionary containing recent commits or error details
    """
    try:
        url = f"https://api.github.com/repos/{owner}/{repo}/commits"
        params = {"per_page": limit}
        response = session.get(url, params=params)
        
        if response.status_code != 200:
            return {
                "status": "error",
                "message": f"Failed to fetch commits: {response.status_code}"
            }
        
        commits = response.json()
        
        commit_list = []
        for commit in commits:
            commit_list.append({
                "sha": commit["sha"][:7],
                "message": commit["commit"]["message"].split('\n')[0],
                "author": commit["commit"]["author"]["name"],
                "date": commit["commit"]["author"]["date"],
                "url": commit["html_url"]
            })
        
        return {
            "status": "success",
            "commits": commit_list,
            "count": len(commit_list)
        }
    
    except Exception as e:
        logger.error(f"Error getting recent commits: {e}")
        return {
            "status": "error",
            "message": f"Failed to get recent commits: {str(e)}"
        }


@mcp.tool()
def get_repository_issues(owner: str, repo: str, state: str = "open", limit: int = 10) -> dict[str, Any]:
    """
    Get issues from a GitHub repository.
    
    Args:
        owner: Repository owner (username or organization)
        repo: Repository name
        state: Issue state (open, closed, all)
        limit: Maximum number of issues to return (default: 10)
    
    Returns:
        Dictionary containing repository issues or error details
    """
    try:
        url = f"https://api.github.com/repos/{owner}/{repo}/issues"
        params = {"state": state, "per_page": limit}
        response = session.get(url, params=params)
        
        if response.status_code != 200:
            return {
                "status": "error",
                "message": f"Failed to fetch issues: {response.status_code}"
            }
        
        issues = response.json()
        
        issue_list = []
        for issue in issues:
            # Skip pull requests (they appear in issues API)
            if "pull_request" in issue:
                continue
                
            issue_list.append({
                "number": issue["number"],
                "title": issue["title"],
                "state": issue["state"],
                "author": issue["user"]["login"],
                "created_at": issue["created_at"],
                "updated_at": issue["updated_at"],
                "labels": [label["name"] for label in issue["labels"]],
                "assignees": [assignee["login"] for assignee in issue["assignees"]],
                "url": issue["html_url"]
            })
        
        return {
            "status": "success",
            "issues": issue_list,
            "count": len(issue_list),
            "state": state
        }
    
    except Exception as e:
        logger.error(f"Error getting repository issues: {e}")
        return {
            "status": "error",
            "message": f"Failed to get repository issues: {str(e)}"
        }


@mcp.tool()
def get_pull_requests(owner: str, repo: str, state: str = "open", limit: int = 10) -> dict[str, Any]:
    """
    Get pull requests from a GitHub repository.
    
    Args:
        owner: Repository owner (username or organization)
        repo: Repository name
        state: PR state (open, closed, all)
        limit: Maximum number of PRs to return (default: 10)
    
    Returns:
        Dictionary containing pull requests or error details
    """
    try:
        url = f"https://api.github.com/repos/{owner}/{repo}/pulls"
        params = {"state": state, "per_page": limit}
        response = session.get(url, params=params)
        
        if response.status_code != 200:
            return {
                "status": "error",
                "message": f"Failed to fetch pull requests: {response.status_code}"
            }
        
        prs = response.json()
        
        pr_list = []
        for pr in prs:
            pr_list.append({
                "number": pr["number"],
                "title": pr["title"],
                "state": pr["state"],
                "author": pr["user"]["login"],
                "created_at": pr["created_at"],
                "updated_at": pr["updated_at"],
                "merged_at": pr.get("merged_at"),
                "base_branch": pr["base"]["ref"],
                "head_branch": pr["head"]["ref"],
                "url": pr["html_url"]
            })
        
        return {
            "status": "success",
            "pull_requests": pr_list,
            "count": len(pr_list),
            "state": state
        }
    
    except Exception as e:
        logger.error(f"Error getting pull requests: {e}")
        return {
            "status": "error",
            "message": f"Failed to get pull requests: {str(e)}"
        }


@mcp.tool()
def search_repositories(query: str, sort: str = "stars", limit: int = 10) -> dict[str, Any]:
    """
    Search GitHub repositories.
    
    Args:
        query: Search query
        sort: Sort by (stars, forks, help-wanted-issues, updated)
        limit: Maximum number of repositories to return (default: 10)
    
    Returns:
        Dictionary containing search results or error details
    """
    try:
        url = "https://api.github.com/search/repositories"
        params = {"q": query, "sort": sort, "per_page": limit}
        response = session.get(url, params=params)
        
        if response.status_code != 200:
            return {
                "status": "error",
                "message": f"Failed to search repositories: {response.status_code}"
            }
        
        data = response.json()
        
        repo_list = []
        for repo in data["items"]:
            repo_list.append({
                "name": repo["name"],
                "full_name": repo["full_name"],
                "description": repo.get("description", ""),
                "language": repo.get("language", ""),
                "stars": repo["stargazers_count"],
                "forks": repo["forks_count"],
                "updated_at": repo["updated_at"],
                "url": repo["html_url"]
            })
        
        return {
            "status": "success",
            "repositories": repo_list,
            "total_count": data["total_count"],
            "count": len(repo_list),
            "query": query
        }
    
    except Exception as e:
        logger.error(f"Error searching repositories: {e}")
        return {
            "status": "error",
            "message": f"Failed to search repositories: {str(e)}"
        }


# Run the FastMCP server
mcp.run(transport="streamable-http")
