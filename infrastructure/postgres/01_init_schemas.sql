-- KnowDesk AI PostgreSQL Initialization Script
-- Creates isolated schemas owned by respective microservices.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE SCHEMA IF NOT EXISTS identity;
CREATE SCHEMA IF NOT EXISTS documents;
CREATE SCHEMA IF NOT EXISTS conversations;
