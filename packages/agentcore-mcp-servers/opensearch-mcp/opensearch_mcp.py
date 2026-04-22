#!/usr/bin/env python3
"""
OpenSearch MCP Server

Provides document search and listing capabilities over an OpenSearch
Serverless (AOSS) vector index populated by the embedding pipeline.

Tools:
- search_documents: semantic vector search using Titan Embed V2
- list_indexed_documents: aggregation of indexed filenames with chunk counts
"""

import json
import logging
import os
from typing import Any

import boto3
from mcp.server.fastmcp import FastMCP
from opensearchpy import OpenSearch, RequestsHttpConnection
from requests_aws4auth import AWS4Auth


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

mcp = FastMCP(host="0.0.0.0", stateless_http=True)

ssm_client = boto3.client("ssm")
bedrock_client = boto3.client("bedrock-runtime")


def get_config() -> dict[str, str]:
    """Get OpenSearch configuration from Parameter Store."""
    tool_name = os.environ.get("TOOL_NAME", "opensearch_mcp")
    try:
        response = ssm_client.get_parameters(
            Names=[
                f"/{tool_name}/config/opensearch_endpoint",
                f"/{tool_name}/config/opensearch_index",
                f"/{tool_name}/config/embedding_model_id",
            ],
            WithDecryption=True,
        )
        config = {}
        for param in response["Parameters"]:
            name = param["Name"].split("/")[-1]
            config[name] = param["Value"]
        return config
    except Exception as e:
        logger.error(f"Error getting config from Parameter Store: {e}")
        return {}


def get_opensearch_client(endpoint: str) -> OpenSearch:
    """Create OpenSearch client with SigV4 auth for AOSS."""
    region = os.environ.get("AWS_REGION", "ap-northeast-2")
    credentials = boto3.Session().get_credentials()
    aws_auth = AWS4Auth(
        credentials.access_key,
        credentials.secret_key,
        region,
        "aoss",
        session_token=credentials.token,
    )
    host = endpoint.replace("https://", "").replace("http://", "").rstrip("/")
    return OpenSearch(
        hosts=[{"host": host, "port": 443}],
        http_auth=aws_auth,
        use_ssl=True,
        verify_certs=True,
        connection_class=RequestsHttpConnection,
        timeout=30,
    )


def get_embedding(text: str, model_id: str) -> list[float]:
    """Generate embedding vector using Bedrock Titan Embed V2."""
    response = bedrock_client.invoke_model(
        modelId=model_id,
        contentType="application/json",
        accept="application/json",
        body=json.dumps({"inputText": text[:8000], "dimensions": 1024, "normalize": True}),
    )
    result = json.loads(response["body"].read())
    return result["embedding"]


# Load config at startup
_config = get_config()
OPENSEARCH_ENDPOINT = os.environ.get("OPENSEARCH_ENDPOINT") or _config.get("opensearch_endpoint", "")
OPENSEARCH_INDEX = os.environ.get("OPENSEARCH_INDEX") or _config.get("opensearch_index", "documents")
EMBEDDING_MODEL_ID = os.environ.get("EMBEDDING_MODEL_ID") or _config.get("embedding_model_id", "amazon.titan-embed-text-v2:0")

_os_client = None
if OPENSEARCH_ENDPOINT:
    try:
        _os_client = get_opensearch_client(OPENSEARCH_ENDPOINT)
        logger.info(f"Connected to OpenSearch: {OPENSEARCH_ENDPOINT}")
    except Exception as e:
        logger.error(f"Failed to connect to OpenSearch: {e}")
else:
    logger.warning("OPENSEARCH_ENDPOINT not configured")


@mcp.tool()
def search_documents(query: str, max_results: int = 5) -> dict[str, Any]:
    """
    Search indexed documents using semantic vector search.

    Converts the query to an embedding vector and performs k-NN search
    against the OpenSearch index to find relevant document chunks.

    Args:
        query: Natural language search query
        max_results: Maximum number of results to return (default: 5)

    Returns:
        Dictionary containing search results with text, filename, score
    """
    if not _os_client:
        return {"status": "error", "message": "OpenSearch not configured"}

    try:
        query_embedding = get_embedding(query, EMBEDDING_MODEL_ID)

        search_body = {
            "size": max_results,
            "query": {
                "knn": {
                    "embedding": {
                        "vector": query_embedding,
                        "k": max_results,
                    }
                }
            },
            "_source": ["text", "filename", "s3_key", "chunk_index", "total_chunks"],
        }

        response = _os_client.search(index=OPENSEARCH_INDEX, body=search_body)

        results = []
        for hit in response["hits"]["hits"]:
            source = hit["_source"]
            results.append({
                "text": source.get("text", ""),
                "filename": source.get("filename", ""),
                "s3_key": source.get("s3_key", ""),
                "chunk_index": source.get("chunk_index"),
                "total_chunks": source.get("total_chunks"),
                "score": hit.get("_score", 0),
            })

        return {
            "status": "success",
            "results": results,
            "count": len(results),
            "query": query,
        }

    except Exception as e:
        logger.error(f"Error searching documents: {e}")
        return {"status": "error", "message": f"Search failed: {str(e)}"}


@mcp.tool()
def list_indexed_documents() -> dict[str, Any]:
    """
    List all documents indexed in OpenSearch with chunk counts.

    Returns a deduplicated list of filenames and how many chunks
    each document has been split into.

    Returns:
        Dictionary containing document list with filenames and chunk counts
    """
    if not _os_client:
        return {"status": "error", "message": "OpenSearch not configured"}

    try:
        agg_body = {
            "size": 0,
            "aggs": {
                "documents": {
                    "terms": {"field": "filename", "size": 500},
                    "aggs": {
                        "max_chunk": {"max": {"field": "total_chunks"}},
                    },
                }
            },
        }

        response = _os_client.search(index=OPENSEARCH_INDEX, body=agg_body)

        documents = []
        for bucket in response["aggregations"]["documents"]["buckets"]:
            documents.append({
                "filename": bucket["key"],
                "chunk_count": bucket["doc_count"],
                "total_chunks": int(bucket["max_chunk"]["value"] or 0),
            })

        total_docs = response["hits"]["total"]["value"]

        return {
            "status": "success",
            "documents": documents,
            "unique_files": len(documents),
            "total_chunks": total_docs,
        }

    except Exception as e:
        logger.error(f"Error listing documents: {e}")
        return {"status": "error", "message": f"List failed: {str(e)}"}


mcp.run(transport="streamable-http")
