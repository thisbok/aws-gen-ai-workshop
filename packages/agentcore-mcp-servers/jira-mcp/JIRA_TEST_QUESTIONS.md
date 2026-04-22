# Jira MCP Server Test Questions

This document contains test questions to validate the Jira MCP server functionality and help with agent testing.

## Basic Project Operations

### List Projects
- "Can you show me all available Jira projects?"
- "What projects do I have access to?"
- "List the first 10 projects in Jira"

### Project Information
- "Tell me about the DEMO project"
- "What are the details of project ABC-123?"

## Issue Management

### Search Issues
- "Find all open issues in the DEMO project"
- "Show me issues assigned to john.doe@example.com"
- "Search for bugs created in the last week"
- "Find all high priority issues"

### Issue Details
- "Get details for issue DEMO-123"
- "Show me the full information for ticket ABC-456"
- "What's the status of issue XYZ-789?"

### Create Issues
- "Create a new task in project DEMO with summary 'Fix login bug'"
- "Create a bug report for the authentication system"
- "Add a new story to track user registration feature"

## JQL Queries

### Basic JQL
- "Search using JQL: project = DEMO AND status = Open"
- "Find issues with JQL: assignee = currentUser() AND status != Closed"
- "Use JQL to find: priority = High AND created >= -7d"

### Advanced JQL
- "Search for issues updated in the last 24 hours"
- "Find all issues with no assignee in active projects"
- "Show me overdue issues using JQL"

## Issue Analysis

### Status Reports
- "How many open issues are there in project DEMO?"
- "What's the distribution of issues by status?"
- "Show me a summary of issues by priority"

### Assignment Analysis
- "Which team member has the most assigned issues?"
- "Show me unassigned issues across all projects"
- "What's the workload distribution in the team?"
