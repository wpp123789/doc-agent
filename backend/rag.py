"""RAG: put PDFs into Supabase (ingest_pdf) and search them (search_documents)."""

import logging
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from langchain_community.document_loaders import PyPDFLoader
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from supabase import Client, create_client

load_dotenv()
logger = logging.getLogger(__name__)

# Sizes are in characters. 1000 (roughly 150-200 English words) is about one or
# two paragraphs: enough context to answer from, small enough to stay on one topic.
# The 150 overlap keeps a sentence cut at a chunk border readable in the next chunk.
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150

EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIM = 768  # must match vector(768) in sql/001_documents.sql
BATCH_SIZE = 100  # Gemini accepts at most 100 texts per embedding request
TOP_K = 4


# Clients are created on first use, so the app still starts without Supabase keys.
@lru_cache
def get_supabase() -> Client:
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SECRET_KEY")
    if not url or not key:
        raise RuntimeError("Set SUPABASE_URL and SUPABASE_SECRET_KEY in backend/.env")
    return create_client(url, key)


@lru_cache
def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    # Uses task type RETRIEVAL_DOCUMENT for chunks and RETRIEVAL_QUERY for questions.
    return GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL, output_dimensionality=EMBEDDING_DIM
    )


def ingest_pdf(path: str, source: str | None = None, max_pages: int | None = None) -> int:
    """Load, split, embed and store a PDF. Returns the number of chunks.

    `source` is the file name used in citations (default: the name in `path`).
    Ingesting the same file name again replaces its old chunks.
    More pages than `max_pages` raise a ValueError.
    """
    source = source or Path(path).name
    if max_pages and (pages := len(PdfReader(path).pages)) > max_pages:
        raise ValueError(f"This PDF has {pages} pages. The limit is {max_pages}.")

    # 1. Load: one LangChain document per page.
    pages = PyPDFLoader(path).load()
    for page in pages:
        page.page_content = page.page_content.replace("\x00", "")  # Postgres rejects NUL

    # 2. Split: each chunk keeps the metadata of its page.
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP
    )
    chunks = splitter.split_documents(pages)
    if not chunks:
        raise ValueError("No text found in this PDF (is it a scan?)")

    # 3. Embed, in batches.
    vectors = get_embeddings().embed_documents(
        [chunk.page_content for chunk in chunks], batch_size=BATCH_SIZE
    )
    rows = [
        {
            "content": chunk.page_content,
            "metadata": {
                "source": source,
                "page": chunk.metadata["page"] + 1,  # PyPDFLoader counts from 0
                "chunk_index": i,
            },
            "embedding": vector,
        }
        for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
    ]

    # 4. Store: drop old chunks of this file, then insert the new ones.
    table = get_supabase().table("document_chunks")
    table.delete().eq("metadata->>source", source).execute()
    for i in range(0, len(rows), BATCH_SIZE):
        table.insert(rows[i : i + BATCH_SIZE], returning="minimal").execute()
    return len(rows)


def search_documents(query: str) -> dict:
    """Search the uploaded documents for passages relevant to a question.

    Args:
        query: What to look for, as a self-contained question or phrase.

    Returns:
        A dict with "status" and either "results" (a list of chunks with "text",
        "source", "page" and "similarity", best match first) or an "error_message".
    """
    try:
        rows = (
            get_supabase()
            .rpc(
                "match_document_chunks",
                {
                    "query_embedding": get_embeddings().embed_query(query),
                    "match_count": TOP_K,
                },
            )
            .execute()
            .data
        )
    except Exception as e:
        # Tell the agent the search failed instead of crashing the chat.
        logger.exception("search_documents failed")
        return {"status": "error", "error_message": f"Document search failed: {e}"}
    return {
        "status": "success",
        "results": [
            {
                "text": row["content"],
                "source": row["metadata"]["source"],
                "page": row["metadata"]["page"],
                "similarity": round(row["similarity"], 3),
            }
            for row in rows
        ],
    }
