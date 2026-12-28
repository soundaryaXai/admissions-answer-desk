from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM settings (server-side only per R8)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    # Retrieval & chunking
    embedding_backend: str = "sentence_transformers"  # sentence_transformers | onnx
    embedding_model: str = "all-MiniLM-L6-v2"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    retrieval_mode: str = "hybrid_rerank"  # vector | hybrid | hybrid_rerank
    rrf_k: int = 60
    rerank_candidates: int = 12
    chunk_size: int = 700
    chunk_overlap: int = 120
    top_k: int = 5

    # Demo protection limits (R8)
    max_upload_mb: int = 5
    max_question_chars: int = 500
    rate_limit_per_minute: int = 15

    # Fictional institute details for refusal fallback (R4)
    institute_name: str = "VidyaPath Academy"
    institute_phone: str = "+91 80-0000-1234 (Demo Front Desk)"
    institute_hours: str = "Mon-Sat, 9:00 AM - 6:00 PM IST"

    # Paths
    base_dir: Path = Path(__file__).resolve().parent.parent
    data_dir: Path = base_dir / "data"
    chroma_dir: Path = base_dir / "data" / "chroma_db"


settings = Settings()
