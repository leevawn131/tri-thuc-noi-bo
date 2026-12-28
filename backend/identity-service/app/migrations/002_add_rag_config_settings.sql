ALTER TABLE identity.system_settings
    ADD COLUMN IF NOT EXISTS retrieval_top_k INTEGER NOT NULL DEFAULT 5 CHECK (retrieval_top_k BETWEEN 1 AND 20),
    ADD COLUMN IF NOT EXISTS retrieval_score_threshold DOUBLE PRECISION NOT NULL DEFAULT 0.30 CHECK (retrieval_score_threshold >= 0.0 AND retrieval_score_threshold <= 0.95),
    ADD COLUMN IF NOT EXISTS relative_score_ratio DOUBLE PRECISION NOT NULL DEFAULT 0.72 CHECK (relative_score_ratio >= 0.0 AND relative_score_ratio <= 1.0),
    ADD COLUMN IF NOT EXISTS max_context_chunks INTEGER NOT NULL DEFAULT 3 CHECK (max_context_chunks BETWEEN 1 AND 10),
    ADD COLUMN IF NOT EXISTS max_citations INTEGER NOT NULL DEFAULT 3 CHECK (max_citations BETWEEN 1 AND 10),
    ADD COLUMN IF NOT EXISTS llm_temperature DOUBLE PRECISION NOT NULL DEFAULT 0.10 CHECK (llm_temperature >= 0.0 AND llm_temperature <= 1.0),
    ADD COLUMN IF NOT EXISTS llm_top_p DOUBLE PRECISION NOT NULL DEFAULT 0.90 CHECK (llm_top_p >= 0.1 AND llm_top_p <= 1.0),
    ADD COLUMN IF NOT EXISTS llm_num_ctx INTEGER NOT NULL DEFAULT 4096 CHECK (llm_num_ctx BETWEEN 1024 AND 32768),
    ADD COLUMN IF NOT EXISTS max_bullets INTEGER NOT NULL DEFAULT 6 CHECK (max_bullets BETWEEN 1 AND 12),
    ADD COLUMN IF NOT EXISTS chunk_max_chars INTEGER NOT NULL DEFAULT 700 CHECK (chunk_max_chars BETWEEN 200 AND 3000),
    ADD COLUMN IF NOT EXISTS chunk_overlap_chars INTEGER NOT NULL DEFAULT 120 CHECK (chunk_overlap_chars >= 0 AND chunk_overlap_chars <= 1000),
    ADD COLUMN IF NOT EXISTS ocr_pdf_dpi INTEGER NOT NULL DEFAULT 200 CHECK (ocr_pdf_dpi BETWEEN 100 AND 400);
