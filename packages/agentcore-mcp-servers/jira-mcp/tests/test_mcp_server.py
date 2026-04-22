"""
Test suite for the CloudWatch Logs Analysis MCP Server

This module contains comprehensive tests for all CloudWatch Logs analysis functionality including:
- Log group and stream listing
- Log event retrieval
- CloudWatch Insights queries
- Log search and filtering
- Metric extraction
- Error pattern analysis

Tests cover both successful operations and error handling scenarios.
"""

import json
import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime

# Import the server components
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from log_analysis_mcp import mcp


class TestCloudWatchLogsMCP:
    """Test class for CloudWatch Logs Analysis MCP Server functionality."""

    @pytest.fixture
    def mock_cloudwatch_logs(self):
        """Create a mock CloudWatch Logs client for testing."""
        with patch('log_analysis_mcp.cloudwatch_logs') as mock_client:
            yield mock_client

    @pytest.fixture
    def mock_cloudwatch(self):
        """Create a mock CloudWatch client for testing."""
        with patch('log_analysis_mcp.cloudwatch') as mock_client:
            yield mock_client

    def test_list_log_groups_success(self, mock_cloudwatch_logs):
        """Test successful log groups listing."""
        # Mock the AWS response
        mock_response = {
            "logGroups": [
                {
                    "logGroupName": "/aws/lambda/test-function",
                    "creationTime": 1642248000000,  # 2022-01-15 10:00:00
                    "retentionInDays": 14,
                    "storedBytes": 1024000,
                    "metricFilterCount": 2
                },
                {
                    "logGroupName": "/aws/apigateway/test-api",
                    "creationTime": 1642248000000,
                    "storedBytes": 512000,
                    "metricFilterCount": 1
                }
            ]
        }
        mock_cloudwatch_logs.describe_log_groups.return_value = mock_response

        # Test the tool call
        result = mcp.list_log_groups(prefix="/aws/lambda", limit=10)

        assert result["status"] == "success"
        assert len(result["logGroups"]) == 2
        assert result["logGroups"][0]["logGroupName"] == "/aws/lambda/test-function"
        assert result["totalCount"] == 2

    def test_list_log_streams_success(self, mock_cloudwatch_logs):
        """Test successful log streams listing."""
        mock_response = {
            "logStreams": [
                {
                    "logStreamName": "2024/01/15/[$LATEST]abc123",
                    "creationTime": 1642248000000,
                    "lastEventTime": 1642251600000,
                    "lastIngestionTime": 1642251600000,
                    "storedBytes": 2048
                }
            ]
        }
        mock_cloudwatch_logs.describe_log_streams.return_value = mock_response

        result = mcp.list_log_streams(
            log_group_name="/aws/lambda/test-function",
            limit=50
        )

        assert result["status"] == "success"
        assert len(result["logStreams"]) == 1
        assert result["logStreams"][0]["logStreamName"] == "2024/01/15/[$LATEST]abc123"

    def test_get_log_events_success(self, mock_cloudwatch_logs):
        """Test successful log events retrieval."""
        mock_response = {
            "events": [
                {
                    "timestamp": 1642248000000,
                    "message": "START RequestId: abc123 Version: $LATEST",
                    "ingestionTime": 1642248001000
                },
                {
                    "timestamp": 1642248001000,
                    "message": "ERROR Database connection failed",
                    "ingestionTime": 1642248002000
                }
            ],
            "nextForwardToken": "token123",
            "nextBackwardToken": "token456"
        }
        mock_cloudwatch_logs.get_log_events.return_value = mock_response

        result = mcp.get_log_events(
            log_group_name="/aws/lambda/test-function",
            log_stream_name="2024/01/15/[$LATEST]abc123",
            start_time="1h",
            limit=100
        )

        assert result["status"] == "success"
        assert len(result["events"]) == 2
        assert "ERROR Database connection failed" in result["events"][1]["message"]

    def test_search_logs_success(self, mock_cloudwatch_logs):
        """Test successful log search."""
        mock_response = {
            "events": [
                {
                    "logGroupName": "/aws/lambda/test-function",
                    "logStreamName": "2024/01/15/[$LATEST]abc123",
                    "timestamp": 1642248000000,
                    "message": "ERROR Database connection timeout",
                    "ingestionTime": 1642248001000,
                    "eventId": "event123"
                }
            ],
            "searchedLogStreams": [
                {
                    "logStreamName": "2024/01/15/[$LATEST]abc123",
                    "searchedCompletely": True
                }
            ]
        }
        mock_cloudwatch_logs.filter_log_events.return_value = mock_response

        result = mcp.search_logs(
            log_group_names=["/aws/lambda/test-function"],
            filter_pattern="ERROR",
            start_time="1h",
            limit=100
        )

        assert result["status"] == "success"
        assert len(result["events"]) == 1
        assert "ERROR Database connection timeout" in result["events"][0]["message"]

    def test_insights_query_success(self, mock_cloudwatch_logs):
        """Test successful CloudWatch Insights query."""
        # Mock start_query response
        mock_start_response = {"queryId": "query123"}
        mock_cloudwatch_logs.start_query.return_value = mock_start_response

        # Mock get_query_results response
        mock_results_response = {
            "status": "Complete",
            "results": [
                [
                    {"field": "@timestamp", "value": "2024-01-15 10:00:00.000"},
                    {"field": "@message", "value": "ERROR Database connection failed"},
                    {"field": "@logStream", "value": "2024/01/15/[$LATEST]abc123"}
                ]
            ],
            "statistics": {
                "recordsMatched": 1,
                "recordsScanned": 1000,
                "bytesScanned": 1024000
            }
        }
        mock_cloudwatch_logs.get_query_results.return_value = mock_results_response

        result = mcp.insights_query(
            log_group_names=["/aws/lambda/test-function"],
            query="fields @timestamp, @message | filter @message like /ERROR/ | sort @timestamp desc",
            start_time="1h",
            limit=1000
        )

        assert result["status"] == "success"
        assert len(result["results"]) == 1
        assert result["results"][0]["@message"] == "ERROR Database connection failed"

    def test_get_log_metrics_success(self, mock_cloudwatch):
        """Test successful log metrics retrieval."""
        mock_response = {
            "Datapoints": [
                {
                    "Timestamp": datetime(2024, 1, 15, 10, 0, 0),
                    "Sum": 150.0,
                    "Average": 15.0,
                    "Maximum": 25.0,
                    "Minimum": 5.0,
                    "Unit": "Count"
                }
            ]
        }
        mock_cloudwatch.get_metric_statistics.return_value = mock_response

        result = mcp.get_log_metrics(
            log_group_name="/aws/lambda/test-function",
            metric_name="IncomingLogEvents",
            start_time="1h",
            period=300
        )

        assert result["status"] == "success"
        assert len(result["datapoints"]) == 1
        assert result["datapoints"][0]["sum"] == 150.0

    def test_create_metric_filter_success(self, mock_cloudwatch_logs):
        """Test successful metric filter creation."""
        # Mock successful put_metric_filter (no return value expected)
        mock_cloudwatch_logs.put_metric_filter.return_value = None

        result = mcp.create_metric_filter(
            log_group_name="/aws/lambda/test-function",
            filter_name="ErrorCount",
            filter_pattern="ERROR",
            metric_name="ErrorCount",
            metric_namespace="MyApp/Logs",
            metric_value="1"
        )

        assert result["status"] == "success"
        assert result["filterName"] == "ErrorCount"
        assert result["metricName"] == "ErrorCount"

    def test_analyze_error_patterns_success(self, mock_cloudwatch_logs):
        """Test successful error pattern analysis."""
        # Mock the insights query calls
        mock_start_response = {"queryId": "query123"}
        mock_cloudwatch_logs.start_query.return_value = mock_start_response

        mock_results_response = {
            "status": "Complete",
            "results": [
                [
                    {"field": "@timestamp", "value": "2024-01-15 10:00:00.000"},
                    {"field": "count", "value": "5"}
                ]
            ]
        }
        mock_cloudwatch_logs.get_query_results.return_value = mock_results_response

        result = mcp.analyze_error_patterns(
            log_group_names=["/aws/lambda/test-function"],
            time_range="1h",
            error_keywords=["ERROR", "FATAL"]
        )

        assert result["status"] == "success"
        assert "errorTrends" in result
        assert "sampleErrors" in result
        assert result["timeRange"] == "1h"

    def test_aws_client_error_handling(self, mock_cloudwatch_logs):
        """Test handling of AWS client errors."""
        from botocore.exceptions import ClientError
        
        # Mock a ClientError
        error_response = {
            'Error': {
                'Code': 'ResourceNotFoundException',
                'Message': 'Log group does not exist'
            }
        }
        mock_cloudwatch_logs.describe_log_groups.side_effect = ClientError(
            error_response, 'DescribeLogGroups'
        )

        result = mcp.list_log_groups()

        assert result["status"] == "error"
        assert "Log group does not exist" in result["message"]

    def test_missing_aws_credentials(self):
        """Test handling when AWS credentials are not available."""
        with patch('log_analysis_mcp.cloudwatch_logs', None):
            result = mcp.list_log_groups()

            assert result["status"] == "error"
            assert "AWS CloudWatch clients not initialized" in result["message"]

    def test_parse_time_range_function(self):
        """Test the time range parsing utility function."""
        from log_analysis_mcp import parse_time_range
        
        # Test different time formats
        start, end = parse_time_range("1h")
        assert (end - start).total_seconds() == 3600  # 1 hour
        
        start, end = parse_time_range("30m")
        assert (end - start).total_seconds() == 1800  # 30 minutes
        
        start, end = parse_time_range("2d")
        assert (end - start).total_seconds() == 172800  # 2 days

    def test_insights_query_timeout(self, mock_cloudwatch_logs):
        """Test handling of CloudWatch Insights query timeout."""
        mock_start_response = {"queryId": "query123"}
        mock_cloudwatch_logs.start_query.return_value = mock_start_response

        # Mock a running query that doesn't complete
        mock_results_response = {"status": "Running"}
        mock_cloudwatch_logs.get_query_results.return_value = mock_results_response

        result = mcp.insights_query(
            log_group_names=["/aws/lambda/test-function"],
            query="fields @timestamp, @message",
            start_time="1h"
        )

        # Should return running status after a few attempts
        assert result["status"] == "running"
        assert "still running" in result["message"]

    def test_insights_query_failed(self, mock_cloudwatch_logs):
        """Test handling of failed CloudWatch Insights query."""
        mock_start_response = {"queryId": "query123"}
        mock_cloudwatch_logs.start_query.return_value = mock_start_response

        mock_results_response = {"status": "Failed"}
        mock_cloudwatch_logs.get_query_results.return_value = mock_results_response

        result = mcp.insights_query(
            log_group_names=["/aws/lambda/test-function"],
            query="invalid query syntax",
            start_time="1h"
        )

        assert result["status"] == "error"
        assert "Query failed" in result["message"]


# Integration test class for real AWS testing (optional)
class TestCloudWatchLogsIntegration:
    """Integration tests that can be run against real AWS CloudWatch Logs (optional)."""
    
    @pytest.mark.integration
    def test_real_aws_list_log_groups(self):
        """Test against real AWS (requires AWS credentials and log groups)."""
        # This test is marked as integration and won't run by default
        # To run: pytest -m integration
        try:
            import boto3
            # This will use real AWS credentials
            real_client = boto3.client('logs')
            
            # Test with a small limit to avoid large responses
            response = real_client.describe_log_groups(limit=5)
            
            # Basic validation that we got a response
            assert "logGroups" in response
            print(f"Found {len(response['logGroups'])} log groups in real AWS")
            
        except Exception as e:
            pytest.skip(f"Integration test skipped: {e}")


if __name__ == "__main__":
    # Run the tests
    pytest.main([__file__, "-v"])