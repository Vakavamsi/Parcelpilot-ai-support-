"""Vector store for document retrieval using ChromaDB.

Simple but effective: in-memory ChromaDB with sentence-transformer embeddings.
For 6 PDFs (~20 chunks), this is fast and requires no external infrastructure.
"""

from __future__ import annotations

from typing import Optional

import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

from app.retrieval.pdf_processor import DocumentChunk, process_all_documents


# ── Embedding function ──────────────────────────────────────────────────────
# Using all-MiniLM-L6-v2: good quality, small (80MB), runs locally, free
EMBEDDING_MODEL = "all-MiniLM-L6-v2"


class DocumentVectorStore:
    """In-memory vector store for document search.

    Indexes all supplied PDFs with metadata for filtered semantic search.
    """

    def __init__(self, chunks: Optional[list[DocumentChunk]] = None):
        self._ef = SentenceTransformerEmbeddingFunction(model_name=EMBEDDING_MODEL)
        self._client = chromadb.Client()  # In-memory
        self._collection = self._client.get_or_create_collection(
            name="parcelpilot_docs",
            embedding_function=self._ef,
            metadata={"hnsw:space": "cosine"},
        )

        if chunks is None:
            chunks = process_all_documents()

        if chunks and self._collection.count() == 0:
            self._index_chunks(chunks)

    def _index_chunks(self, chunks: list[DocumentChunk]) -> None:
        """Index all document chunks into ChromaDB."""
        ids = []
        documents = []
        metadatas = []

        for i, chunk in enumerate(chunks):
            chunk_id = chunk.chunk_id or f"chunk_{i}"
            ids.append(chunk_id)
            documents.append(chunk.text)
            meta = chunk.to_dict()
            meta.pop("text", None)
            meta.pop("chunk_id", None)
            # ChromaDB requires str/int/float/bool — no None values
            cleaned = {}
            for k, v in meta.items():
                if v is None:
                    cleaned[k] = ""
                elif isinstance(v, (str, int, float, bool)):
                    cleaned[k] = v
                else:
                    cleaned[k] = str(v)
            metadatas.append(cleaned)

        self._collection.add(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
        )

    def search(
        self,
        query: str,
        n_results: int = 5,
        doc_type: Optional[str] = None,
        customer_account: Optional[str] = None,
        include_deprecated: bool = False,
    ) -> list[dict]:
        """Search documents with optional metadata filtering.

        Args:
            query: Natural language search query
            n_results: Number of results to return
            doc_type: Filter by document type (policy, sop, customer_agreement, etc.)
            customer_account: Filter by customer account ID
            include_deprecated: Whether to include deprecated documents

        Returns:
            List of search results with text, metadata, and relevance score
        """
        where_filters = []

        if not include_deprecated:
            where_filters.append({"status": {"$ne": "DEPRECATED"}})

        if doc_type:
            where_filters.append({"doc_type": doc_type})

        if customer_account:
            # Return docs for this customer OR general (non-customer-specific) docs
            where_filters.append({
                "$or": [
                    {"customer_account": customer_account},
                    {"customer_account": ""},
                ]
            })

        where = None
        if len(where_filters) == 1:
            where = where_filters[0]
        elif len(where_filters) > 1:
            where = {"$and": where_filters}

        results = self._collection.query(
            query_texts=[query],
            n_results=n_results,
            where=where,
        )

        # Format results
        formatted = []
        for i in range(len(results["ids"][0])):
            meta = results["metadatas"][0][i]
            distance = results["distances"][0][i] if results.get("distances") else None

            formatted.append({
                "text": results["documents"][0][i],
                "source_file": meta.get("source_file", ""),
                "doc_type": meta.get("doc_type", ""),
                "version": meta.get("version", ""),
                "status": meta.get("status", ""),
                "customer_account": meta.get("customer_account", ""),
                "customer_name": meta.get("customer_name", ""),
                "effective_date": meta.get("effective_date", ""),
                "authority_level": meta.get("authority_level", 5),
                "section": meta.get("section", ""),
                "relevance_score": round(1 - distance, 4) if distance is not None else None,
            })

        # Sort by authority level (lower = higher authority), then by relevance
        formatted.sort(key=lambda x: (
            x["authority_level"],
            -(x["relevance_score"] or 0),
        ))

        return formatted

    def count(self) -> int:
        """Return the number of indexed chunks."""
        return self._collection.count()
