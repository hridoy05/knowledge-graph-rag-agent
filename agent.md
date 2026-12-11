## Project Overview

This repository contains a Knowledge Graph RAG AI Agent platform.

The application enables users to upload documents, extract entities and relationships, construct knowledge graphs, perform vector and graph retrieval, and interact with an AI agent capable of multi-hop reasoning.

## Mandatory Documentation

Before implementing any feature, consult:

1. `openspec/config.yaml` — OpenSpec project configuration and instructions.
2. `docs/features.md` — Product capabilities and functional requirements.
3. `docs/ui-design.md` — UI/UX guidelines and frontend requirements.
4. `docs/agent-context.md` — Agent architecture, orchestration, context management and streaming.

Do not assume that reading this file alone provides sufficient implementation context.

## Documentation Responsibilities

- `features.md` is the source of truth for product functionality.
- `ui-design.md` is the source of truth for visual and interaction requirements.
- `agent-context.md` is the source of truth for agent behavior and context architecture.
- `config.yaml` defines OpenSpec project context and artifact-generation rules.
- OpenSpec specifications define approved, testable requirements for individual capabilities.

If documents conflict, identify the conflict instead of silently choosing an interpretation.

## Development Workflow

1. Inspect existing code and project structure.
2. Read the relevant documentation.
3. Identify affected OpenSpec capabilities.
4. Create or update an OpenSpec change.
5. Define requirements, technical design and implementation tasks.
6. Implement incrementally.
7. Run relevant tests and validation.
8. Update documentation when approved decisions change.

## Architecture Boundaries

- Next.js owns frontend rendering and UI state.
- FastAPI owns backend API and streaming endpoints.
- LangGraph owns agent orchestration.
- Neo4j owns knowledge graph storage and traversal.
- PostgreSQL owns application data and conversation persistence.
- Vector indexes support semantic retrieval.
- Redis is used where caching or background coordination is needed.

Do not move responsibilities across these boundaries without documenting and approving the architectural change.

## Development Principles

- Prefer modular, maintainable implementations.
- Reuse existing components and utilities.
- Avoid unnecessary dependencies.
- Preserve backward compatibility where practical.
- Never fabricate data, retrieval results or agent execution events.
- Enforce user and conversation data isolation.
- Keep secrets out of frontend code and logs.
- Implement error, loading and empty states.
- Verify changes against OpenSpec requirements.

## UI Requirements

Follow `docs/ui-design.md` for all frontend work.

Use the Vercel Frontend Cloud experience as the visual reference. Do not create a generic admin dashboard or copy Vercel branding.

## Agent Requirements

Follow `docs/agent-context.md` for all AI agent, retrieval, conversation, memory and streaming work.

Do not expose private chain-of-thought. Show safe execution status, tool activity, retrieved evidence and source citations instead.
