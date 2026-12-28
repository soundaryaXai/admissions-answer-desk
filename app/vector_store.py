import re
from pathlib import Path
from typing import Protocol
from uuid import uuid4

import chromadb

from app.config import settings
from app.models import Chunk, RetrievedChunk

SHARED_COLLECTION_NAME = "shared_admissions_docs"
_FAQ_PAGE_SENTINEL = -1


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class SentenceTransformerEmbedder:
    """Lazy-loaded local sentence-transformers embedder."""

    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or settings.embedding_model
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load()
        vectors = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
        return vectors.tolist()


class OnnxMiniLMEmbedder:
    """Lightweight ONNX Runtime embedder (all-MiniLM-L6-v2) with zero PyTorch dependency."""

    def __init__(self):
        self._ef = None

    def _load(self):
        if self._ef is None:
            from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

            self._ef = ONNXMiniLM_L6_V2()
        return self._ef

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        ef = self._load()
        vectors = ef(texts)
        return [[float(x) for x in vec] for vec in vectors]


def build_default_embedder() -> Embedder:
    if settings.embedding_backend == "onnx":
        return OnnxMiniLMEmbedder()
    return SentenceTransformerEmbedder()


def _session_collection_name(session_id: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", session_id).strip("_")[:48]
    if not safe:
        raise ValueError("Invalid session_id.")
    return f"sess_{safe}"


class VectorStore:
    """ChromaDB vector store with persistent shared docs and isolated ephemeral sessions."""

    def __init__(
        self,
        persist_dir: Path | None = None,
        embedder: Embedder | None = None,
        ephemeral_shared: bool = False,
    ):
        self.embedder: Embedder = embedder or build_default_embedder()
        self._namespace = f"ephem_{uuid4().hex[:8]}_" if ephemeral_shared else ""
        if ephemeral_shared:
            self._shared_client = chromadb.EphemeralClient()
        else:
            target_dir = persist_dir or settings.chroma_dir
            target_dir.mkdir(parents=True, exist_ok=True)
            self._shared_client = chromadb.PersistentClient(path=str(target_dir))

        # Visitor uploads live strictly in memory, isolated per session_id
        self._session_client = chromadb.EphemeralClient()

    def _get_shared_collection(self):
        return self._shared_client.get_or_create_collection(
            name=f"{self._namespace}{SHARED_COLLECTION_NAME}",
            metadata={"hnsw:space": "cosine"},
        )

    def _get_session_collection(self, session_id: str, create: bool = True):
        name = f"{self._namespace}{_session_collection_name(session_id)}"
        if create:
            return self._session_client.get_or_create_collection(
                name=name,
                metadata={"hnsw:space": "cosine"},
            )
        try:
            return self._session_client.get_collection(name=name)
        except Exception:
            return None

    def _upsert_chunks(self, collection, chunks: list[Chunk]) -> int:
        if not chunks:
            return 0
        texts = [c.text for c in chunks]
        embeddings = self.embedder.embed(texts)
        metadatas = [
            {
                "source_file": c.source_file,
                "page": c.page if c.page is not None else _FAQ_PAGE_SENTINEL,
                "doc_type": c.doc_type,
                "chunk_index": c.chunk_index,
            }
            for c in chunks
        ]
        collection.upsert(
            ids=[c.chunk_id for c in chunks],
            documents=texts,
            embeddings=embeddings,
            metadatas=metadatas,
        )
        return len(chunks)

    def index_shared_chunks(self, chunks: list[Chunk]) -> int:
        """Index preloaded demo documents into the shared collection."""
        return self._upsert_chunks(self._get_shared_collection(), chunks)

    def index_session_chunks(self, session_id: str, chunks: list[Chunk]) -> int:
        """Index visitor-uploaded documents strictly into their isolated session collection."""
        return self._upsert_chunks(self._get_session_collection(session_id, create=True), chunks)

    def _query_collection(
        self,
        collection,
        query_embedding: list[float],
        top_k: int,
        scope: str,
    ) -> list[RetrievedChunk]:
        count = collection.count()
        if count == 0:
            return []

        n_results = min(top_k, count)
        res = collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            include=["documents", "metadatas", "distances"],
        )

        ids = res["ids"][0] if res.get("ids") else []
        docs = res["documents"][0] if res.get("documents") else []
        metas = res["metadatas"][0] if res.get("metadatas") else []
        dists = res["distances"][0] if res.get("distances") else []

        results: list[RetrievedChunk] = []
        for chunk_id, doc_text, meta, dist in zip(ids, docs, metas, dists):
            raw_page = meta.get("page", _FAQ_PAGE_SENTINEL)
            page = None if raw_page == _FAQ_PAGE_SENTINEL else int(raw_page)
            score = max(0.0, round(1.0 - float(dist), 4))
            results.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    source_file=str(meta["source_file"]),
                    page=page,
                    text=doc_text,
                    score=score,
                    doc_type=meta["doc_type"],
                    scope=scope,  # type: ignore[arg-type]
                )
            )
        return results

    def retrieve(
        self,
        question: str,
        session_id: str | None = None,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        """Retrieve top_k passages across shared docs and (if given) the visitor's session."""
        k = top_k or settings.top_k
        query_embedding = self.embedder.embed([question])[0]

        candidates: list[RetrievedChunk] = []
        shared_col = self._get_shared_collection()
        candidates.extend(self._query_collection(shared_col, query_embedding, k, scope="shared"))

        if session_id:
            sess_col = self._get_session_collection(session_id, create=False)
            if sess_col is not None:
                candidates.extend(
                    self._query_collection(sess_col, query_embedding, k, scope="session")
                )

        candidates.sort(key=lambda item: item.score, reverse=True)
        return candidates[:k]

    def list_sources(self, session_id: str | None = None) -> dict[str, list[str]]:
        """List distinct source filenames in shared and session scopes."""

        def _sources_in(col) -> list[str]:
            if col is None or col.count() == 0:
                return []
            res = col.get(include=["metadatas"])
            metas = res.get("metadatas") or []
            return sorted({str(m["source_file"]) for m in metas if "source_file" in m})

        shared_sources = _sources_in(self._get_shared_collection())
        session_sources = (
            _sources_in(self._get_session_collection(session_id, create=False))
            if session_id
            else []
        )
        return {"shared": shared_sources, "session": session_sources}

    def get_all_passages(self, session_id: str | None = None) -> list[RetrievedChunk]:
        """Return all stored chunks visible to this session (for BM25 keyword search)."""

        def _dump_col(col, scope: str) -> list[RetrievedChunk]:
            if col is None or col.count() == 0:
                return []
            res = col.get(include=["documents", "metadatas"])
            ids = res.get("ids") or []
            docs = res.get("documents") or []
            metas = res.get("metadatas") or []
            items: list[RetrievedChunk] = []
            for chunk_id, doc_text, meta in zip(ids, docs, metas):
                raw_page = meta.get("page", _FAQ_PAGE_SENTINEL)
                page = None if raw_page == _FAQ_PAGE_SENTINEL else int(raw_page)
                items.append(
                    RetrievedChunk(
                        chunk_id=chunk_id,
                        source_file=str(meta["source_file"]),
                        page=page,
                        text=doc_text,
                        score=0.0,
                        doc_type=meta["doc_type"],
                        scope=scope,  # type: ignore[arg-type]
                    )
                )
            return items

        passages = _dump_col(self._get_shared_collection(), scope="shared")
        if session_id:
            passages.extend(
                _dump_col(self._get_session_collection(session_id, create=False), scope="session")
            )
        return passages
