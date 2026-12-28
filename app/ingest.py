from pathlib import Path

from app.chunker import chunk_pages
from app.config import settings
from app.extract import extract_faq_text, extract_pdf_bytes
from app.models import Chunk
from app.vector_store import VectorStore

DEFAULT_DEMO_DOCS_DIR = settings.data_dir / "demo_docs"


def load_chunks_from_directory(directory: Path = DEFAULT_DEMO_DOCS_DIR) -> list[Chunk]:
    """Extract and chunk all .pdf and .txt files from a directory in deterministic order."""
    if not directory.exists():
        return []

    all_chunks: list[Chunk] = []
    for path in sorted(directory.iterdir()):
        if not path.is_file():
            continue
        ext = path.suffix.lower()
        if ext == ".pdf":
            pages = extract_pdf_bytes(path.read_bytes(), source_file=path.name)
            all_chunks.extend(chunk_pages(pages))
        elif ext == ".txt":
            pages = extract_faq_text(path.read_text(encoding="utf-8"), source_file=path.name)
            all_chunks.extend(chunk_pages(pages))
    return all_chunks


def ingest_demo_documents(
    vector_store: VectorStore,
    directory: Path = DEFAULT_DEMO_DOCS_DIR,
) -> int:
    """Index all preloaded demo documents into the shared vector store collection."""
    chunks = load_chunks_from_directory(directory)
    if not chunks:
        return 0
    return vector_store.index_shared_chunks(chunks)
