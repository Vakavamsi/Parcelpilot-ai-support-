"""PDF processing and document ingestion for retrieval.

Extracts text from supplied PDFs, chunks by section with metadata,
and indexes into a vector store for semantic search.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import pymupdf

from app.core.config import DATA_DIR


# ── Document metadata ───────────────────────────────────────────────────────

@dataclass
class DocumentMetadata:
    """Metadata attached to every document chunk."""
    source_file: str
    doc_type: str  # policy, sop, product_guide, customer_agreement, deprecated_policy
    version: Optional[str] = None
    status: str = "CURRENT"  # CURRENT, DEPRECATED, ACTIVE
    customer_account: Optional[str] = None  # e.g., "ACCT-001" if customer-specific
    customer_name: Optional[str] = None
    effective_date: Optional[str] = None
    authority_level: int = 3  # 1=highest (customer agreement), 5=lowest (deprecated)
    page: int = 1
    section: Optional[str] = None


@dataclass
class DocumentChunk:
    """A chunk of document text with its metadata."""
    text: str
    metadata: DocumentMetadata
    chunk_id: str = ""

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "source_file": self.metadata.source_file,
            "doc_type": self.metadata.doc_type,
            "version": self.metadata.version,
            "status": self.metadata.status,
            "customer_account": self.metadata.customer_account or "",
            "customer_name": self.metadata.customer_name or "",
            "effective_date": self.metadata.effective_date or "",
            "authority_level": self.metadata.authority_level,
            "page": self.metadata.page,
            "section": self.metadata.section or "",
            "chunk_id": self.chunk_id,
        }


# ── Document registry ──────────────────────────────────────────────────────
# Maps each known PDF to its metadata. Derived from actual inspection of the files.

DOCUMENT_REGISTRY: dict[str, dict] = {
    "01_Support_Policy_v3_CURRENT.pdf": {
        "doc_type": "policy",
        "version": "v3",
        "status": "CURRENT",
        "effective_date": "1 May 2026",
        "authority_level": 2,
        "description": "Current support policy with severity definitions and SLA targets",
    },
    "02_Support_Policy_v2_DEPRECATED.pdf": {
        "doc_type": "deprecated_policy",
        "version": "v2",
        "status": "DEPRECATED",
        "effective_date": "1 January 2025",
        "authority_level": 5,
        "description": "Deprecated support policy — DO NOT use for current requests",
    },
    "03_Cancellation_and_Service_Credit_SOP_v4.pdf": {
        "doc_type": "sop",
        "version": "v4",
        "status": "CURRENT",
        "effective_date": "15 June 2026",
        "authority_level": 2,
        "description": "Current cancellation and service credit standard operating procedure",
    },
    "04_Product_Operations_Guide_and_Known_Issues.pdf": {
        "doc_type": "product_guide",
        "version": None,
        "status": "CURRENT",
        "effective_date": "14 August 2026",
        "authority_level": 3,
        "description": "Product capabilities, known issues, and operational guidance",
    },
    "05_Northstar_Logistics_Enterprise_Agreement.pdf": {
        "doc_type": "customer_agreement",
        "version": None,
        "status": "ACTIVE",
        "effective_date": "1 January 2026",
        "customer_account": "ACCT-001",
        "customer_name": "Northstar Logistics",
        "authority_level": 1,
        "description": "Northstar Logistics custom enterprise agreement — overrides defaults",
    },
    "06_LumenWorks_Service_Agreement.pdf": {
        "doc_type": "customer_agreement",
        "version": None,
        "status": "ACTIVE",
        "effective_date": "1 March 2026",
        "customer_account": "ACCT-002",
        "customer_name": "LumenWorks",
        "authority_level": 1,
        "description": "LumenWorks custom service agreement — overrides defaults",
    },
}


def extract_pdf_text(filepath: Path) -> list[tuple[int, str]]:
    """Extract text from a PDF, returning (page_number, text) tuples."""
    doc = pymupdf.open(str(filepath))
    pages = []
    for i, page in enumerate(doc):
        text = page.get_text().strip()
        if text:
            pages.append((i + 1, text))
    doc.close()
    return pages


def chunk_document(
    text: str,
    metadata: DocumentMetadata,
    max_chunk_size: int = 800,
    overlap: int = 100,
) -> list[DocumentChunk]:
    """Split document text into chunks, preserving section boundaries.

    For our small corpus (6 docs, each 1 page), we use section-based splitting
    with a fallback to character-based splitting for large sections.
    """
    # Try to split by numbered sections (e.g., "1. ", "2. ")
    section_pattern = r'(?=\d+\.\s+[A-Z])'
    sections = re.split(section_pattern, text)
    sections = [s.strip() for s in sections if s.strip()]

    chunks = []
    for i, section in enumerate(sections):
        # Extract section title if present
        title_match = re.match(r'(\d+\.\s+[^\n]+)', section)
        section_title = title_match.group(1).strip() if title_match else None

        if len(section) <= max_chunk_size:
            meta = DocumentMetadata(**{
                **metadata.__dict__,
                "section": section_title,
            })
            chunks.append(DocumentChunk(
                text=section,
                metadata=meta,
                chunk_id=f"{metadata.source_file}:s{i}",
            ))
        else:
            # Split large sections with overlap
            for j in range(0, len(section), max_chunk_size - overlap):
                chunk_text = section[j:j + max_chunk_size]
                if chunk_text.strip():
                    meta = DocumentMetadata(**{
                        **metadata.__dict__,
                        "section": section_title,
                    })
                    chunks.append(DocumentChunk(
                        text=chunk_text,
                        metadata=meta,
                        chunk_id=f"{metadata.source_file}:s{i}:c{j}",
                    ))

    # If no sections were found, treat the whole text as one chunk
    if not chunks and text.strip():
        chunks.append(DocumentChunk(
            text=text,
            metadata=metadata,
            chunk_id=f"{metadata.source_file}:full",
        ))

    return chunks


def process_all_documents(data_dir: Path = DATA_DIR) -> list[DocumentChunk]:
    """Process all registered PDFs and return chunked documents with metadata."""
    all_chunks: list[DocumentChunk] = []

    for filename, info in DOCUMENT_REGISTRY.items():
        filepath = data_dir / filename
        if not filepath.exists():
            print(f"Warning: {filepath} not found, skipping")
            continue

        pages = extract_pdf_text(filepath)

        for page_num, page_text in pages:
            metadata = DocumentMetadata(
                source_file=filename,
                doc_type=info["doc_type"],
                version=info.get("version"),
                status=info["status"],
                customer_account=info.get("customer_account"),
                customer_name=info.get("customer_name"),
                effective_date=info.get("effective_date"),
                authority_level=info["authority_level"],
                page=page_num,
            )
            chunks = chunk_document(page_text, metadata)
            all_chunks.extend(chunks)

    return all_chunks
