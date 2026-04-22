"""
Embedding Pipeline Lambda Handler (v2)

Triggered by S3 object creation events. Reads documents (PDF, PPTX, DOCX,
XLSX, TXT, MD, HTML, JSON, CSV), chunks text with a recursive splitter,
generates embeddings via Amazon Bedrock Titan Embed V2, and indexes
into OpenSearch Serverless.

Optimized for large documents with concurrent embedding + batch indexing.
"""

import io
import json
import os
import re
import boto3
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from urllib.parse import unquote_plus

import fitz  # PyMuPDF
from pptx import Presentation
from docx import Document as DocxDocument
from openpyxl import load_workbook
from opensearchpy import OpenSearch, RequestsHttpConnection
from requests_aws4auth import AWS4Auth


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
OPENSEARCH_ENDPOINT = os.environ.get("OPENSEARCH_ENDPOINT", "")
OPENSEARCH_INDEX = os.environ.get("OPENSEARCH_INDEX", "documents")
EMBEDDING_MODEL_ID = os.environ.get("EMBEDDING_MODEL_ID", "amazon.titan-embed-text-v2:0")
DOCUMENTS_BUCKET = os.environ.get("DOCUMENTS_BUCKET", "")
EMBEDDING_MODE = os.environ.get("EMBEDDING_MODE", "text")  # "text" or "multimodal"
VISION_MODEL_ID = os.environ.get("VISION_MODEL_ID", "global.anthropic.claude-sonnet-4-6")

# Default chunking parameters (overridden per file type)
DEFAULT_CHUNK_SIZE = 800
DEFAULT_CHUNK_OVERLAP = 200

MAX_WORKERS = 10       # concurrent Bedrock API calls
BULK_SIZE = 50         # OpenSearch bulk index batch size
PROGRESS_LOG_INTERVAL = 100  # log every N chunks
MAX_FILE_SIZE_BYTES = 100 * 1024 * 1024  # 100 MB limit

# Per-file-type chunking defaults
FILE_TYPE_CHUNK_SETTINGS: dict[str, dict[str, int]] = {
    ".pdf":  {"chunk_size": 1000, "overlap": 250},
    ".pptx": {"chunk_size": 2000, "overlap": 0},
    ".docx": {"chunk_size": 1000, "overlap": 200},
    ".xlsx": {"chunk_size": 1500, "overlap": 0},
    ".html": {"chunk_size": 800,  "overlap": 200},
    ".md":   {"chunk_size": 800,  "overlap": 200},
    ".txt":  {"chunk_size": 800,  "overlap": 200},
    ".csv":  {"chunk_size": 1000, "overlap": 100},
    ".json": {"chunk_size": 1000, "overlap": 100},
}

# Hierarchical separators for recursive text splitting
SEPARATORS = [
    "\n\n\n",       # triple newline (section breaks)
    "\n\n",         # double newline (paragraphs)
    "\n",           # single newline
    "\ub2e4. ",     # Korean sentence ending: 다.
    "\uc694. ",     # Korean sentence ending: 요.
    "\uae4c? ",     # Korean sentence ending: 까?
    ". ",           # English sentence ending
    " ",            # word boundary
    "",             # character-level (last resort)
]


def get_opensearch_client():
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
    host = OPENSEARCH_ENDPOINT.replace("https://", "").replace("http://", "").rstrip("/")
    return OpenSearch(
        hosts=[{"host": host, "port": 443}],
        http_auth=aws_auth,
        use_ssl=True,
        verify_certs=True,
        connection_class=RequestsHttpConnection,
        timeout=60,
    )


# ---------------------------------------------------------------------------
# Text Extraction
# ---------------------------------------------------------------------------
def _strip_html_tags(text: str) -> str:
    """Remove HTML tags using regex."""
    text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"&[a-zA-Z]+;", " ", text)
    # Collapse multiple whitespace
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_page_with_vision(page_pixmap, page_num: int, bedrock_client) -> str:
    """Extract text from a PDF page image using Claude Vision."""
    import base64
    png_bytes = page_pixmap.tobytes("png")
    b64_image = base64.b64encode(png_bytes).decode("utf-8")

    response = bedrock_client.invoke_model(
        modelId=VISION_MODEL_ID,
        contentType="application/json",
        accept="application/json",
        body=json.dumps({
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 4096,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64_image}},
                    {"type": "text", "text": "Extract all text from this document page. Preserve the structure (headings, lists, tables). Output only the extracted text, no commentary."}
                ]
            }]
        }),
    )
    result = json.loads(response["body"].read())
    return result["content"][0]["text"].strip()


def _extract_pdf(body_bytes: bytes) -> str:
    """Extract text from PDF. Uses PyMuPDF for text-based pages.
    In multimodal mode, falls back to Claude Vision for pages with no text (scanned/image PDFs)."""
    pages = []
    bedrock_client = boto3.client("bedrock-runtime") if EMBEDDING_MODE == "multimodal" else None

    with fitz.open(stream=body_bytes, filetype="pdf") as doc:
        for page_num, page in enumerate(doc):
            text = page.get_text("text")
            if text and text.strip():
                pages.append(f"[Page {page_num + 1}]\n{text.strip()}")
            elif EMBEDDING_MODE == "multimodal" and bedrock_client:
                # Page has no text layer — use Claude Vision OCR
                try:
                    pixmap = page.get_pixmap(dpi=150)
                    vision_text = _extract_page_with_vision(pixmap, page_num, bedrock_client)
                    if vision_text:
                        pages.append(f"[Page {page_num + 1} (vision)]\n{vision_text}")
                        print(f"  Page {page_num + 1}: extracted via Claude Vision ({len(vision_text)} chars)")
                except Exception as e:
                    print(f"  Page {page_num + 1}: Vision extraction failed: {e}")
    return "\n\n".join(pages)


def _extract_pptx(body_bytes: bytes) -> str:
    """Extract text from PPTX slide-by-slide using python-pptx."""
    prs = Presentation(io.BytesIO(body_bytes))
    slides = []
    for slide_num, slide in enumerate(prs.slides, 1):
        texts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    line = paragraph.text.strip()
                    if line:
                        texts.append(line)
            if shape.has_table:
                table = shape.table
                for row in table.rows:
                    row_text = " | ".join(
                        cell.text.strip() for cell in row.cells if cell.text.strip()
                    )
                    if row_text:
                        texts.append(row_text)
        if texts:
            slides.append(f"[Slide {slide_num}]\n" + "\n".join(texts))
    return "\n\n\n".join(slides)


def _extract_docx(body_bytes: bytes) -> str:
    """Extract text from DOCX preserving heading structure using python-docx."""
    doc = DocxDocument(io.BytesIO(body_bytes))
    parts = []
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style_name = para.style.name if para.style else ""
        if "Heading 1" in style_name:
            parts.append(f"\n\n\n# {text}")
        elif "Heading 2" in style_name:
            parts.append(f"\n\n## {text}")
        elif "Heading 3" in style_name:
            parts.append(f"\n### {text}")
        elif "Heading" in style_name:
            parts.append(f"\n#### {text}")
        else:
            parts.append(text)

    # Also extract text from tables
    for table in doc.tables:
        rows_text = []
        for row in table.rows:
            row_text = " | ".join(
                cell.text.strip() for cell in row.cells if cell.text.strip()
            )
            if row_text:
                rows_text.append(row_text)
        if rows_text:
            parts.append("\n[Table]\n" + "\n".join(rows_text))

    return "\n".join(parts).strip()


def _extract_xlsx(body_bytes: bytes) -> str:
    """Extract text from XLSX sheet-by-sheet, header-aware, using openpyxl."""
    wb = load_workbook(io.BytesIO(body_bytes), read_only=True, data_only=True)
    sheets = []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = []
        headers = None
        for row_idx, row in enumerate(ws.iter_rows(values_only=True)):
            # Filter out completely empty rows
            values = [str(cell) if cell is not None else "" for cell in row]
            if not any(v.strip() for v in values):
                continue
            if row_idx == 0:
                headers = values
                rows.append(" | ".join(headers))
            else:
                if headers:
                    # Format as "header: value" pairs for better context
                    pairs = []
                    for h, v in zip(headers, values):
                        if v.strip():
                            pairs.append(f"{h}: {v}" if h.strip() else v)
                    rows.append(", ".join(pairs) if pairs else " | ".join(values))
                else:
                    rows.append(" | ".join(values))
        if rows:
            sheets.append(f"[Sheet: {sheet_name}]\n" + "\n".join(rows))
    wb.close()
    return "\n\n\n".join(sheets)


def extract_text(body_bytes: bytes, content_type: str, key: str) -> str:
    """Extract text from file based on extension."""
    ext = os.path.splitext(key)[1].lower()

    if ext == ".pdf":
        return _extract_pdf(body_bytes)
    elif ext == ".pptx":
        return _extract_pptx(body_bytes)
    elif ext == ".docx":
        return _extract_docx(body_bytes)
    elif ext == ".xlsx":
        return _extract_xlsx(body_bytes)
    elif ext == ".html":
        raw = body_bytes.decode("utf-8", errors="replace")
        return _strip_html_tags(raw)
    elif ext in (".txt", ".md"):
        return body_bytes.decode("utf-8", errors="replace")
    elif ext == ".csv":
        return body_bytes.decode("utf-8", errors="replace")
    elif ext == ".json":
        try:
            data = json.loads(body_bytes.decode("utf-8", errors="replace"))
            return json.dumps(data, indent=2, ensure_ascii=False)
        except json.JSONDecodeError:
            return body_bytes.decode("utf-8", errors="replace")
    else:
        return body_bytes.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Recursive Text Splitter
# ---------------------------------------------------------------------------
def _split_text_recursive(
    text: str,
    chunk_size: int,
    overlap: int,
    separators: list[str],
) -> list[str]:
    """Recursively split text using hierarchical separators.

    Tries each separator in order. If a chunk is still too large after
    splitting, recurse with the next separator. Respects sentence boundaries.
    """
    if not text or not text.strip():
        return []

    # Base case: text fits in one chunk
    if len(text) <= chunk_size:
        return [text.strip()] if text.strip() else []

    # Find the best separator (first one that actually splits the text)
    separator = separators[-1]  # fallback: empty string (char-level)
    remaining_separators = [separators[-1]]
    for i, sep in enumerate(separators):
        if sep and sep in text:
            separator = sep
            remaining_separators = separators[i + 1:]
            break
        elif not sep:
            # Empty string separator: character-level split
            separator = sep
            remaining_separators = []
            break

    # Split by the chosen separator
    if separator:
        parts = text.split(separator)
    else:
        # Character-level: split into individual characters
        parts = list(text)

    # Merge parts into chunks respecting chunk_size
    chunks: list[str] = []
    current_chunk = ""

    for part in parts:
        candidate = current_chunk + separator + part if current_chunk else part

        if len(candidate) <= chunk_size:
            current_chunk = candidate
        else:
            # Current chunk is ready
            if current_chunk.strip():
                # If the current chunk itself is too big, recurse
                if len(current_chunk) > chunk_size and remaining_separators:
                    sub_chunks = _split_text_recursive(
                        current_chunk, chunk_size, overlap, remaining_separators
                    )
                    chunks.extend(sub_chunks)
                else:
                    chunks.append(current_chunk.strip())

            # Start new chunk, with overlap from the end of previous chunk
            if overlap > 0 and chunks:
                # Take the last 'overlap' characters from the previous chunk
                prev = chunks[-1]
                overlap_text = prev[-overlap:] if len(prev) > overlap else prev
                current_chunk = overlap_text + separator + part
                # If even this exceeds chunk_size, just use the part
                if len(current_chunk) > chunk_size:
                    current_chunk = part
            else:
                current_chunk = part

    # Flush remaining
    if current_chunk.strip():
        if len(current_chunk) > chunk_size and remaining_separators:
            sub_chunks = _split_text_recursive(
                current_chunk, chunk_size, overlap, remaining_separators
            )
            chunks.extend(sub_chunks)
        else:
            chunks.append(current_chunk.strip())

    return [c for c in chunks if c.strip()]


def chunk_text(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Split text into overlapping chunks using the recursive text splitter."""
    if not text or not text.strip():
        return []
    return _split_text_recursive(text, chunk_size, overlap, SEPARATORS)


def get_chunk_settings(ext: str) -> dict[str, int]:
    """Return chunk_size and overlap for a given file extension."""
    settings = FILE_TYPE_CHUNK_SETTINGS.get(ext, {})
    return {
        "chunk_size": settings.get("chunk_size", DEFAULT_CHUNK_SIZE),
        "overlap": settings.get("overlap", DEFAULT_CHUNK_OVERLAP),
    }


# ---------------------------------------------------------------------------
# Embedding
# ---------------------------------------------------------------------------
def get_embedding(text: str, bedrock_client) -> list[float]:
    """Generate embedding vector using Bedrock Titan Embed V2."""
    response = bedrock_client.invoke_model(
        modelId=EMBEDDING_MODEL_ID,
        contentType="application/json",
        accept="application/json",
        body=json.dumps({
            "inputText": text[:8000],
            "dimensions": 1024,
            "normalize": True,
        }),
    )
    result = json.loads(response["body"].read())
    return result["embedding"]


def embed_chunk(args):
    """Worker function for concurrent embedding. Returns (index, embedding) or (index, None)."""
    chunk_index, chunk, bedrock_client = args
    try:
        embedding = get_embedding(chunk, bedrock_client)
        return chunk_index, embedding
    except Exception as e:
        print(f"  Embedding error chunk {chunk_index}: {e}")
        return chunk_index, None


# ---------------------------------------------------------------------------
# OpenSearch Indexing
# ---------------------------------------------------------------------------
def ensure_index_mapping(os_client) -> None:
    """Create index with proper mapping if it does not exist."""
    try:
        if os_client.indices.exists(index=OPENSEARCH_INDEX):
            return
    except Exception:
        pass

    mapping = {
        "settings": {
            "index": {"knn": True}
        },
        "mappings": {
            "properties": {
                "embedding": {"type": "knn_vector", "dimension": 1024, "method": {"engine": "faiss", "name": "hnsw", "space_type": "l2"}},
                "text": {"type": "text"},
                "filename": {"type": "keyword"},
                "s3_key": {"type": "keyword"},
                "s3_bucket": {"type": "keyword"},
                "file_extension": {"type": "keyword"},
                "content_type": {"type": "keyword"},
                "chunk_index": {"type": "integer"},
                "total_chunks": {"type": "integer"},
                "chunk_size": {"type": "integer"},
                "indexed_at": {"type": "date"},
            }
        },
    }
    try:
        os_client.indices.create(index=OPENSEARCH_INDEX, body=mapping)
        print(f"Created index '{OPENSEARCH_INDEX}' with explicit mapping")
    except Exception as e:
        print(f"Index creation skipped: {e}")


def delete_existing_chunks(os_client, s3_key: str) -> int:
    """Delete all existing chunks for a given S3 key to prevent duplicates."""
    deleted = 0
    try:
        resp = os_client.search(
            index=OPENSEARCH_INDEX,
            body={"query": {"term": {"s3_key": s3_key}}, "_source": False, "size": 10000},
        )
        doc_ids = [hit["_id"] for hit in resp["hits"]["hits"]]
        for doc_id in doc_ids:
            try:
                os_client.delete(index=OPENSEARCH_INDEX, id=doc_id)
                deleted += 1
            except Exception:
                pass
        if deleted:
            print(f"  Deleted {deleted} existing chunks for {s3_key}")
    except Exception as e:
        # Index may not exist yet on first run
        print(f"  Skip dedup check: {e}")
    return deleted


def batch_index_to_opensearch(os_client, documents: list[dict], log_first: bool = False) -> tuple[int, int]:
    """Index documents to OpenSearch Serverless using bulk API."""
    if not documents:
        return 0, 0

    actions = []
    for doc in documents:
        actions.append({"index": {"_index": OPENSEARCH_INDEX}})
        actions.append(doc)

    try:
        resp = os_client.bulk(body=actions)
        ok = 0
        err = 0
        for item in resp.get("items", []):
            action_result = item.get("index", {})
            if action_result.get("status") in (200, 201):
                ok += 1
            else:
                err += 1
                if err <= 3:
                    print(f"  Bulk index error: {action_result.get('error', {})}", flush=True)
        if log_first:
            print(f"  Bulk indexed {ok} docs, {err} errors", flush=True)
        return ok, err
    except Exception as e:
        print(f"  Bulk request failed: {type(e).__name__}: {e}", flush=True)
        # Fallback to one-by-one on bulk failure
        ok = 0
        err = 0
        for doc in documents:
            try:
                os_client.index(index=OPENSEARCH_INDEX, body=doc)
                ok += 1
            except Exception:
                err += 1
        return ok, err


# ---------------------------------------------------------------------------
# Lambda Handler
# ---------------------------------------------------------------------------
def handler(event, context):
    """Lambda handler - optimized for large documents with concurrent processing."""
    s3_client = boto3.client("s3")
    bedrock_client = boto3.client("bedrock-runtime")
    os_client = get_opensearch_client()
    ensure_index_mapping(os_client)

    total_processed = 0
    total_errors = 0

    for record in event.get("Records", []):
        bucket = record["s3"]["bucket"]["name"]
        key = unquote_plus(record["s3"]["object"]["key"])
        print(f"Processing s3://{bucket}/{key}")
        start_time = time.time()

        try:
            # Check file size before reading
            head = s3_client.head_object(Bucket=bucket, Key=key)
            file_size = head.get("ContentLength", 0)
            if file_size > MAX_FILE_SIZE_BYTES:
                print(f"Skipping {key}: file size {file_size} bytes exceeds limit {MAX_FILE_SIZE_BYTES}")
                continue

            # Read from S3
            response = s3_client.get_object(Bucket=bucket, Key=key)
            body_bytes = response["Body"].read()
            content_type = response.get("ContentType", "application/octet-stream")
            filename = os.path.basename(key)
            ext = os.path.splitext(key)[1].lower()

            # Remove existing chunks for this file (prevent duplicates on re-upload)
            delete_existing_chunks(os_client, key)

            # Extract text
            text = extract_text(body_bytes, content_type, key)
            if not text.strip():
                print(f"No text extracted from {key}, skipping.")
                continue

            print(f"Extracted {len(text)} chars from {key} (type={ext})")

            # Get file-type specific chunk settings
            settings = get_chunk_settings(ext)
            chunk_size = settings["chunk_size"]
            overlap = settings["overlap"]

            # Chunk with recursive splitter
            chunks = chunk_text(text, chunk_size, overlap)
            total_chunks = len(chunks)
            print(
                f"Split {key} into {total_chunks} chunks "
                f"(chunk_size={chunk_size}, overlap={overlap}). "
                f"Starting concurrent embedding (workers={MAX_WORKERS})..."
            )

            # Phase 1: Concurrent embedding generation
            embeddings = [None] * total_chunks
            embed_errors = 0

            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                futures = {
                    executor.submit(embed_chunk, (i, chunks[i], bedrock_client)): i
                    for i in range(total_chunks)
                }
                completed = 0
                for future in as_completed(futures):
                    chunk_index, embedding = future.result()
                    embeddings[chunk_index] = embedding
                    completed += 1
                    if embedding is None:
                        embed_errors += 1
                    if completed % PROGRESS_LOG_INTERVAL == 0:
                        elapsed = time.time() - start_time
                        rate = completed / elapsed
                        eta = (total_chunks - completed) / rate if rate > 0 else 0
                        print(f"  Embedded {completed}/{total_chunks} ({rate:.1f}/s, ETA {eta:.0f}s)")

            print(f"Embedding complete: {total_chunks - embed_errors} ok, {embed_errors} errors, {time.time()-start_time:.1f}s")

            # Phase 2: Bulk index to OpenSearch
            batch = []
            batch_count = 0
            for i, chunk in enumerate(chunks):
                if embeddings[i] is None:
                    continue
                doc = {
                    "text": chunk,
                    "embedding": embeddings[i],
                    "s3_bucket": bucket,
                    "s3_key": key,
                    "filename": filename,
                    "file_extension": ext,
                    "chunk_index": i,
                    "total_chunks": total_chunks,
                    "chunk_size": chunk_size,
                    "content_type": content_type,
                    "indexed_at": datetime.now(timezone.utc).isoformat(),
                }
                batch.append(doc)

                if len(batch) >= BULK_SIZE:
                    ok, err = batch_index_to_opensearch(os_client, batch, log_first=(batch_count == 0))
                    total_processed += ok
                    total_errors += err
                    batch_count += 1
                    batch = []
                    if batch_count % 5 == 0:
                        print(f"  Indexed batch {batch_count}, total {total_processed} docs")

            # Flush remaining
            if batch:
                ok, err = batch_index_to_opensearch(os_client, batch, log_first=(batch_count == 0))
                total_processed += ok
                total_errors += err

            elapsed = time.time() - start_time
            print(f"Complete: {total_processed} indexed, {total_errors} errors, {elapsed:.1f}s total ({total_chunks/elapsed:.1f} chunks/s)")

        except Exception as e:
            print(f"Error processing {key}: {e}")
            import traceback
            traceback.print_exc()
            total_errors += 1

    result = {
        "statusCode": 200,
        "body": json.dumps({
            "message": "Embedding pipeline complete",
            "processed_chunks": total_processed,
            "errors": total_errors,
        }),
    }
    print(f"Result: {result}")
    return result
