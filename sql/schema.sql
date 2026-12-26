CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    drive_file_id      TEXT NOT NULL UNIQUE,
    title              TEXT NOT NULL,
    source_uri         TEXT,
    mime_type          TEXT NOT NULL,
    content_hash       TEXT,
    drive_modified_at  TIMESTAMPTZ,

    status             TEXT NOT NULL DEFAULT 'pending'
                       CHECK (status IN ('pending', 'processing', 'ready', 'failed', 'unsupported')),
    error_message      TEXT,

    metadata           JSONB NOT NULL DEFAULT '{}',

    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS parsed_texts (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id    BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    parser         TEXT NOT NULL CHECK (parser IN ('pymupdf', 'llamaparse')),
    text           TEXT NOT NULL,
    page_count     INT,
    parse_seconds  REAL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),

    UNIQUE (document_id, parser)
);

ALTER TABLE parsed_texts ADD COLUMN IF NOT EXISTS cleaned_text TEXT;

CREATE OR REPLACE FUNCTION invalidate_candidate_metadata() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.content_hash IS DISTINCT FROM OLD.content_hash
        OR NEW.drive_modified_at IS DISTINCT FROM OLD.drive_modified_at
        OR NEW.drive_file_id IS DISTINCT FROM OLD.drive_file_id THEN
        NEW.metadata := NEW.metadata - 'candidate';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS documents_invalidate_candidate_metadata ON documents;
CREATE TRIGGER documents_invalidate_candidate_metadata
    BEFORE UPDATE OF content_hash, drive_modified_at, drive_file_id ON documents
    FOR EACH ROW EXECUTE FUNCTION invalidate_candidate_metadata();

CREATE TABLE IF NOT EXISTS chunks (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id    BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    parser         TEXT NOT NULL CHECK (parser IN ('pymupdf', 'llamaparse')),
    strategy       TEXT NOT NULL,
    chunk_index    INT NOT NULL,
    parent_id      BIGINT REFERENCES chunks(id) ON DELETE CASCADE,

    content        TEXT NOT NULL,
    metadata       JSONB NOT NULL DEFAULT '{}',
    token_count    INT,

    content_tsv    TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    embedding      VECTOR(1536),

    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),

    UNIQUE (document_id, parser, strategy, chunk_index)
);
ALTER TABLE chunks DROP CONSTRAINT IF EXISTS chunks_strategy_check;
ALTER TABLE chunks ADD CONSTRAINT chunks_strategy_check
    CHECK (strategy IN ('fixed_size', 'recursive', 'sections', 'whole', 'parent_child'));

CREATE INDEX IF NOT EXISTS chunks_embedding_idx
    ON chunks USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS chunks_content_tsv_idx
    ON chunks USING gin (content_tsv);

CREATE TABLE IF NOT EXISTS conversations (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title                TEXT,
    summary              TEXT,
    summary_upto_message BIGINT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS messages (
    id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id   BIGINT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role              TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content           TEXT NOT NULL,
    standalone_query  TEXT,
    metadata          JSONB NOT NULL DEFAULT '{}',
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS message_results (
    message_id   BIGINT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    rank         INT NOT NULL,
    document_id  BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    score        REAL,
    reason       TEXT,
    PRIMARY KEY (message_id, rank)
);
