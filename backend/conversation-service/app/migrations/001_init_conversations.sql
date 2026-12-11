CREATE SCHEMA IF NOT EXISTS conversations;

CREATE TABLE IF NOT EXISTS conversations.schema_migrations (
    filename TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS conversations.conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL,
    title TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_conversations_user_updated ON conversations.conversations(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS conversations.messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations.conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    text TEXT,
    grounded BOOLEAN NOT NULL DEFAULT FALSE,
    badge_label TEXT,
    lead TEXT,
    summary TEXT,
    bullets JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_messages_conv_created ON conversations.messages(conversation_id, created_at ASC);

CREATE TABLE IF NOT EXISTS conversations.citations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id UUID NOT NULL REFERENCES conversations.messages(id) ON DELETE CASCADE,
    document_id UUID NOT NULL,
    doc_title TEXT NOT NULL,
    location TEXT NOT NULL,
    preview TEXT NOT NULL,
    excerpt TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_citations_message_id ON conversations.citations(message_id);

CREATE TABLE IF NOT EXISTS conversations.feedback (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id UUID NOT NULL UNIQUE REFERENCES conversations.messages(id) ON DELETE CASCADE,
    user_id UUID NOT NULL,
    rating TEXT NOT NULL CHECK (rating IN ('up', 'down')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
