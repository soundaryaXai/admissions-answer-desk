from app.config import settings


def test_default_settings_loaded():
    assert settings.institute_name == "VidyaPath Academy"
    assert settings.max_upload_mb == 5
    assert settings.max_question_chars == 500
    assert settings.chunk_size > settings.chunk_overlap
