"""
CloudWatch Logs Analysis Support Module

This module provides utility functions and helpers for CloudWatch Logs analysis operations.
Since the main MCP server now connects directly to AWS CloudWatch Logs, this module
contains shared utilities, constants, and helper functions.
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class CloudWatchLogsHelper:
    """Helper class for CloudWatch Logs operations and utilities."""
    
    # Common CloudWatch Insights query templates
    QUERY_TEMPLATES = {
        "error_analysis": """
            fields @timestamp, @message, @logStream
            | filter @message like /ERROR/ or @message like /FATAL/ or @message like /Exception/
            | sort @timestamp desc
            | limit {limit}
        """,
        
        "performance_analysis": """
            fields @timestamp, @message
            | filter @message like /response_time/ or @message like /duration/
            | parse @message /response_time: (?<response_time>\d+)/
            | stats avg(response_time), max(response_time), min(response_time) by bin(5m)
            | sort @timestamp desc
        """,
        
        "traffic_analysis": """
            fields @timestamp, @message
            | filter @type = "REPORT"
            | stats count() by bin(5m)
            | sort @timestamp desc
        """,
        
        "error_trends": """
            fields @timestamp, @message
            | filter @message like /{error_pattern}/
            | stats count() by bin({time_bin})
            | sort @timestamp desc
        """,
        
        "top_errors": """
            fields @timestamp, @message
            | filter @message like /ERROR/ or @message like /FATAL/
            | parse @message /(?<error_type>\w+Error|\w+Exception)/
            | stats count() by error_type
            | sort count desc
            | limit 10
        """
    }
    
    # Common filter patterns for CloudWatch Logs
    FILTER_PATTERNS = {
        "errors": '[timestamp, request_id, level="ERROR"]',
        "warnings": '[timestamp, request_id, level="WARN"]',
        "http_errors": '[timestamp, request_id, status_code>=400]',
        "slow_requests": '[timestamp, request_id, duration>1000]',
        "exceptions": 'Exception',
        "timeouts": 'timeout',
        "memory_errors": 'OutOfMemoryError',
        "connection_errors": 'ConnectionError'
    }
    
    @staticmethod
    def parse_time_range(time_range: str) -> Tuple[datetime, datetime]:
        """
        Parse time range string and return start and end datetime objects.
        
        Args:
            time_range: Time range string (e.g., '1h', '24h', '7d')
            
        Returns:
            Tuple of (start_time, end_time) as datetime objects
        """
        now = datetime.utcnow()
        
        if time_range.endswith('m'):
            minutes = int(time_range[:-1])
            start_time = now - timedelta(minutes=minutes)
        elif time_range.endswith('h'):
            hours = int(time_range[:-1])
            start_time = now - timedelta(hours=hours)
        elif time_range.endswith('d'):
            days = int(time_range[:-1])
            start_time = now - timedelta(days=days)
        elif time_range.endswith('w'):
            weeks = int(time_range[:-1])
            start_time = now - timedelta(weeks=weeks)
        else:
            # Default to 1 hour if format not recognized
            start_time = now - timedelta(hours=1)
        
        return start_time, now
    
    @staticmethod
    def format_insights_query(template_name: str, **kwargs) -> str:
        """
        Format a CloudWatch Insights query template with parameters.
        
        Args:
            template_name: Name of the query template
            **kwargs: Parameters to substitute in the template
            
        Returns:
            Formatted query string
        """
        if template_name not in CloudWatchLogsHelper.QUERY_TEMPLATES:
            raise ValueError(f"Unknown query template: {template_name}")
        
        template = CloudWatchLogsHelper.QUERY_TEMPLATES[template_name]
        
        # Set default values
        defaults = {
            "limit": 1000,
            "error_pattern": "ERROR|FATAL|Exception",
            "time_bin": "5m"
        }
        
        # Merge defaults with provided kwargs
        params = {**defaults, **kwargs}
        
        try:
            return template.format(**params)
        except KeyError as e:
            raise ValueError(f"Missing required parameter for template {template_name}: {e}")
    
    @staticmethod
    def get_filter_pattern(pattern_name: str) -> str:
        """
        Get a predefined filter pattern by name.
        
        Args:
            pattern_name: Name of the filter pattern
            
        Returns:
            CloudWatch Logs filter pattern string
        """
        if pattern_name not in CloudWatchLogsHelper.FILTER_PATTERNS:
            raise ValueError(f"Unknown filter pattern: {pattern_name}")
        
        return CloudWatchLogsHelper.FILTER_PATTERNS[pattern_name]
    
    @staticmethod
    def extract_log_level_from_message(message: str) -> Optional[str]:
        """
        Extract log level from a log message.
        
        Args:
            message: Log message string
            
        Returns:
            Extracted log level or None if not found
        """
        levels = ["FATAL", "ERROR", "WARN", "INFO", "DEBUG", "TRACE"]
        
        message_upper = message.upper()
        for level in levels:
            if level in message_upper:
                return level
        
        return None
    
    @staticmethod
    def calculate_error_rate(total_events: int, error_events: int) -> float:
        """
        Calculate error rate percentage.
        
        Args:
            total_events: Total number of events
            error_events: Number of error events
            
        Returns:
            Error rate as a percentage (0-100)
        """
        if total_events == 0:
            return 0.0
        
        return (error_events / total_events) * 100
    
    @staticmethod
    def group_events_by_time(events: List[Dict], time_field: str = "@timestamp", bin_size: str = "5m") -> Dict[str, List]:
        """
        Group events by time bins.
        
        Args:
            events: List of event dictionaries
            time_field: Field name containing timestamp
            bin_size: Size of time bins (e.g., "5m", "1h")
            
        Returns:
            Dictionary with time bins as keys and event lists as values
        """
        grouped = {}
        
        # Parse bin size
        if bin_size.endswith('m'):
            bin_minutes = int(bin_size[:-1])
        elif bin_size.endswith('h'):
            bin_minutes = int(bin_size[:-1]) * 60
        else:
            bin_minutes = 5  # Default to 5 minutes
        
        for event in events:
            if time_field not in event:
                continue
            
            try:
                # Parse timestamp
                if isinstance(event[time_field], str):
                    timestamp = datetime.fromisoformat(event[time_field].replace('Z', '+00:00'))
                else:
                    timestamp = event[time_field]
                
                # Calculate bin
                bin_start = timestamp.replace(
                    minute=(timestamp.minute // bin_minutes) * bin_minutes,
                    second=0,
                    microsecond=0
                )
                
                bin_key = bin_start.isoformat()
                
                if bin_key not in grouped:
                    grouped[bin_key] = []
                
                grouped[bin_key].append(event)
                
            except (ValueError, TypeError) as e:
                logger.warning(f"Failed to parse timestamp in event: {e}")
                continue
        
        return grouped
    
    @staticmethod
    def analyze_log_patterns(messages: List[str]) -> Dict[str, Any]:
        """
        Analyze patterns in log messages.
        
        Args:
            messages: List of log message strings
            
        Returns:
            Dictionary containing pattern analysis results
        """
        if not messages:
            return {
                "total_messages": 0,
                "unique_patterns": 0,
                "common_patterns": [],
                "log_levels": {},
                "keywords": {}
            }
        
        # Count log levels
        log_levels = {}
        keywords = {}
        
        # Common keywords to track
        common_keywords = [
            "error", "exception", "failed", "timeout", "connection",
            "success", "completed", "started", "finished", "warning"
        ]
        
        for message in messages:
            # Extract log level
            level = CloudWatchLogsHelper.extract_log_level_from_message(message)
            if level:
                log_levels[level] = log_levels.get(level, 0) + 1
            
            # Count keywords
            message_lower = message.lower()
            for keyword in common_keywords:
                if keyword in message_lower:
                    keywords[keyword] = keywords.get(keyword, 0) + 1
        
        # Find common patterns (simplified)
        pattern_counts = {}
        for message in messages:
            # Simple pattern: first 50 characters
            pattern = message[:50] + "..." if len(message) > 50 else message
            pattern_counts[pattern] = pattern_counts.get(pattern, 0) + 1
        
        # Sort patterns by frequency
        common_patterns = sorted(
            pattern_counts.items(),
            key=lambda x: x[1],
            reverse=True
        )[:10]  # Top 10 patterns
        
        return {
            "total_messages": len(messages),
            "unique_patterns": len(pattern_counts),
            "common_patterns": [{"pattern": p[0], "count": p[1]} for p in common_patterns],
            "log_levels": log_levels,
            "keywords": keywords
        }
    
    @staticmethod
    def generate_summary_statistics(events: List[Dict]) -> Dict[str, Any]:
        """
        Generate summary statistics for log events.
        
        Args:
            events: List of log event dictionaries
            
        Returns:
            Dictionary containing summary statistics
        """
        if not events:
            return {
                "total_events": 0,
                "time_range": None,
                "event_rate": 0,
                "log_streams": 0,
                "log_groups": 0
            }
        
        # Extract timestamps
        timestamps = []
        log_streams = set()
        log_groups = set()
        
        for event in events:
            if "@timestamp" in event:
                try:
                    if isinstance(event["@timestamp"], str):
                        ts = datetime.fromisoformat(event["@timestamp"].replace('Z', '+00:00'))
                    else:
                        ts = event["@timestamp"]
                    timestamps.append(ts)
                except (ValueError, TypeError):
                    continue
            
            if "logStreamName" in event:
                log_streams.add(event["logStreamName"])
            
            if "logGroupName" in event:
                log_groups.add(event["logGroupName"])
        
        # Calculate statistics
        if timestamps:
            min_time = min(timestamps)
            max_time = max(timestamps)
            time_range_seconds = (max_time - min_time).total_seconds()
            event_rate = len(events) / max(time_range_seconds, 1)  # events per second
            
            time_range = {
                "start": min_time.isoformat(),
                "end": max_time.isoformat(),
                "duration_seconds": time_range_seconds
            }
        else:
            time_range = None
            event_rate = 0
        
        return {
            "total_events": len(events),
            "time_range": time_range,
            "event_rate": event_rate,
            "log_streams": len(log_streams),
            "log_groups": len(log_groups),
            "unique_log_streams": list(log_streams)[:10],  # First 10 for reference
            "unique_log_groups": list(log_groups)
        }