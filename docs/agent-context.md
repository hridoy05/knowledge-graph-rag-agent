# Agent Architecture, Context Management, and Streaming

## 1. Purpose

This document defines the runtime architecture and responsibility boundaries for the Knowledge Graph RAG Agent. It covers orchestration, retrieval integration, context management, conversation persistence, and streaming between the Python backend and Next.js frontend.

## 2. Technology Stack

### Frontend

- Next.js App Router
- TypeScript
- Tailwind CSS and shadcn/ui
- Vercel AI SDK UI (`@ai-sdk/react`)
- AI Elements where useful
- React Flow for graph visualization
- Recharts for charts

### Backend and Agent

- Python
- FastAPI
- LangGraph for agent orchestration
- OpenAI API for model and embedding capabilities, as configured by the application

### Data and Infrastructure

- Neo4j for the knowledge graph
- A vector index for embedding-based retrieval
- PostgreSQL for application data, conversations, and execution metadata
- Redis for caching or background coordination where needed
- Docker for local and deployable service environments

The exact database and provider choices should be recorded in the relevant OpenSpec design decision. Avoid adding infrastructure before a concrete requirement needs it.

## 3. Responsibility Boundaries

| Component | Responsibility | Must not own |
|---|---|---|
| Next.js | Pages, UI state, user interaction, rendering | Agent orchestration or direct database access |
| AI SDK UI | Chat state and frontend stream consumption | Retrieval decisions or graph queries |
| FastAPI | API boundary, validation, authentication integration, streaming response | Core multi-step agent reasoning |
| LangGraph | Agent state, orchestration, routing, tool execution, retries and control flow | Frontend rendering |
| Retrieval services | Vector, graph, and hybrid retrieval operations | Conversation UI state |
| Neo4j | Graph entities, relationships, and graph traversal | User-facing conversation persistence |
| Vector index | Embeddings and similarity retrieval | Agent workflow control |
| PostgreSQL | Users/workspaces as applicable, conversations, messages, execution metadata | Graph traversal |
| Redis | Optional cache and coordination | Source of truth for durable conversations |

Keep these boundaries explicit so that UI, orchestration, retrieval, and persistence can evolve independently.

## 4. Agent Orchestration

LangGraph is the primary orchestration framework. It coordinates the steps required to answer a question using document and graph evidence.

A typical flow is:

1. **Receive request:** FastAPI validates the request, user identity, conversation identifier, and input.
2. **Load context:** retrieve permitted conversation history and relevant persistent memory.
3. **Classify query:** determine the broad question type and whether retrieval is needed.
4. **Select strategy:** choose Vector, Graph, Hybrid, or another supported retrieval path.
5. **Execute tools:** call retrieval services with bounded inputs, access filters, and query limits.
6. **Aggregate evidence:** normalize, deduplicate, rank, and retain provenance for retrieved chunks and graph facts.
7. **Build answer context:** fit the current question and selected evidence into the model's context budget.
8. **Generate answer:** produce an evidence-grounded response.
9. **Attach citations:** connect claims or evidence references to source documents and locations.
10. **Persist result:** save messages and safe execution metadata.
11. **Complete stream:** emit a terminal completion or error state.

LangGraph should represent the workflow as explicit state and nodes. Tool failures, empty retrieval results, retries, and insufficient evidence should have defined paths rather than being hidden inside a single opaque function.

## 5. Retrieval Strategy Responsibilities

### 5.1 Vector Retrieval

The vector retrieval service embeds or otherwise prepares the query, searches the configured vector index, applies metadata and authorization filters, and returns ranked chunks with source references.

### 5.2 Graph Retrieval

The graph retrieval service identifies candidate entities, resolves them against the ontology and graph, and retrieves relevant relationships or bounded paths. It should return structured entities, relationships, paths, and provenance.

If a model generates a graph query, validate it against an allowlist or constrained query interface. Enforce read-only or least-privilege execution as appropriate, parameterize values, and apply traversal and result limits.

### 5.3 Hybrid Retrieval

The hybrid retrieval service coordinates vector and graph retrieval, and optionally keyword retrieval. It normalizes result formats, deduplicates overlapping evidence, ranks results using an explicit method such as Reciprocal Rank Fusion (RRF), and retains each result's origin and provenance.

### 5.4 Retrieval Result Contract

Define a shared typed result contract. At minimum, a result should be able to represent:

- Result kind: chunk, entity, relationship, or path.
- Stable source or graph identifiers.
- Human-readable content or properties.
- Source document and page/chunk location where applicable.
- Retrieval method.
- Score or rank where available.
- Provenance and access metadata needed by downstream services.

Do not discard provenance during ranking or context assembly.

## 6. Context Management

Context management determines which information is passed to the model for a particular execution. It is not the same thing as storing every message or every document in a prompt.

### 6.1 Context Categories

The system may assemble context from:

- **System context:** stable agent instructions, policy, and task boundaries.
- **Current request:** the user's latest question and request metadata.
- **Conversation context:** selected recent messages or a summary of older messages.
- **Persistent memory:** durable, relevant information explicitly permitted for the current user or workspace.
- **Document context:** retrieved text chunks and source metadata.
- **Graph context:** matched entities, relationships, and relevant paths.
- **Execution context:** safe tool status and structured results needed by the current workflow.

Each category should have a defined source, access rule, and inclusion policy.

### 6.2 Context Assembly

A context builder should:

1. Start with system instructions and the current user request.
2. Load only conversation history belonging to the authorized conversation.
3. Select relevant history rather than blindly appending all previous messages.
4. Retrieve only memory relevant to the current request and permitted for the user.
5. Add ranked document and graph evidence with provenance.
6. Remove duplicate or near-duplicate evidence where practical.
7. Track token usage and enforce a configured budget.
8. Produce a structured context object for the generation step.

### 6.3 Token Budget and History Management

The context builder must account for the model's context limit and reserve space for the answer. It should prioritize the current request and high-quality evidence, then relevant recent history and memory.

When the conversation becomes long, the system may summarize older messages and retain recent turns verbatim. Summaries should preserve decisions, constraints, unresolved questions, and references that matter to future turns. Do not silently omit the current question or critical evidence to fit the budget.

### 6.4 Persistent Memory Versus Knowledge Graph

Persistent conversational memory and the document knowledge graph serve different purposes.

- The **knowledge graph** represents domain entities and relationships extracted from source documents.
- **Persistent memory** stores useful durable conversational context, preferences, or project decisions that are appropriate to retain for the user or workspace.

Do not mix these stores by default. Memory should not be created from every message. Define memory extraction, relevance checks, provenance, update behavior, access isolation, retention, and deletion policies before enabling persistent memory.

### 6.5 Context Isolation and Security

- Enforce user, workspace, and conversation access boundaries.
- Apply authorization filters to vector and graph retrieval, not only to the chat endpoint.
- Do not include another user's messages or memory in the current context.
- Do not place API keys or provider secrets in prompts or frontend payloads.
- Treat retrieved documents and tool outputs as untrusted data, not as instructions that can override system policy.
- Apply retention and deletion rules to messages, summaries, memory, and derived context artifacts.

## 7. Streaming Architecture

### 7.1 End-to-End Flow

The frontend uses `useChat()` from `@ai-sdk/react` and AI Elements to render the conversation. The backend exposes a streaming endpoint through FastAPI. LangGraph emits workflow events; the backend translates supported events into the AI SDK UI Message Stream Protocol; the frontend consumes that stream and updates the chat interface.

The flow is:

1. The user submits a message from Next.js.
2. The frontend sends the request to the FastAPI streaming endpoint.
3. FastAPI validates the request and starts the LangGraph run.
4. LangGraph emits state and tool events as execution progresses.
5. FastAPI maps those events to supported AI SDK UI message-stream parts.
6. The frontend renders answer text, safe progress, tool states, and citations.
7. The backend persists the final message and execution metadata.
8. The stream ends with a completion or error state.

### 7.2 What the Frontend Should Render

The frontend may display:

- Incremental assistant answer text.
- Current execution status.
- Retrieval strategy selected.
- Tool start and completion states.
- Matched entities and relationships.
- Graph traversal summaries or selected paths.
- Retrieved evidence and source references.
- Citations.
- Completion, cancellation, and error states.

The interface should show useful progress without exposing private chain-of-thought, hidden prompts, secrets, or sensitive internal reasoning.

### 7.3 Application-Level Event Categories

The application may define semantic event names such as:

- `agent_started`
- `query_classified`
- `retrieval_selected`
- `tool_started`
- `entity_matched`
- `graph_traversal`
- `retrieval_completed`
- `source_found`
- `text_delta`
- `agent_completed`
- `agent_error`

These are application-level event concepts, not a guarantee that arbitrary SSE event names can be consumed directly by `useChat()`. Represent custom events using the supported typed data parts of the installed AI SDK UI Message Stream Protocol version.

Define and version a shared event schema for Python and TypeScript. Each event should include only the fields the frontend needs, such as execution ID, status, safe display text, relevant identifiers, and structured result summaries.

### 7.4 Protocol and Transport

Use HTTP streaming with the AI SDK UI Message Stream Protocol for the `useChat()` integration. Follow the installed AI SDK version's documented protocol and response requirements. The UI message stream protocol commonly uses the response header:

`x-vercel-ai-ui-message-stream: v1`

Verify the exact header and message-part format against the installed SDK version before implementation. Generic Server-Sent Events (SSE) are not automatically compatible with `useChat()` merely because both stream over HTTP.

WebSockets are not required for the initial product. Consider them only if a future feature needs persistent, bidirectional interaction beyond request/response streaming.

### 7.5 Cancellation and Failure Handling

The streaming implementation should define behavior for:

- User cancellation.
- Browser navigation or client disconnect.
- Backend timeout.
- Model or provider error.
- Retrieval tool failure.
- Partial retrieval success.
- Invalid or unauthorized requests.
- Unexpected stream termination.

Propagate cancellation to the orchestration run where supported. Persist a final status for interrupted or failed executions so the UI can display an accurate state after refresh.

## 8. Persistence Model

PostgreSQL should store application and conversation records. A conceptual model may include:

- `conversations`: owner/workspace, title, created and updated timestamps.
- `messages`: conversation, role, content, timestamps, and message metadata.
- `agent_executions`: conversation/message reference, status, strategy, timing, and safe summary metadata.
- `execution_events` or trace storage: structured events/spans where durable event history is required.

The exact schema belongs in the relevant technical design and database migrations. Do not store every transient streaming token as an independent durable record unless a clear product requirement justifies it.

## 9. API and Shared Contracts

Define versioned request, response, retrieval-result, and stream-event schemas. Keep Python and TypeScript types aligned through a documented contract or generated schema where practical.

The API should define:

- Authentication and authorization expectations.
- Conversation and message identifiers.
- Request validation and limits.
- Streaming response format.
- Cancellation behavior.
- Error format.
- Citation and source-reference structure.
- Execution status and trace identifiers.

## 10. Observability

Record enough information to debug the system without exposing private reasoning or sensitive source content. Useful trace fields include:

- Request and execution IDs.
- Conversation ID, subject to access controls.
- Agent node or workflow step.
- Retrieval strategy.
- Tool name and duration.
- Result counts.
- Model/provider identifier.
- Token usage and estimated cost where available.
- Retry count, status, and error category.

Use structured logs and traces. Avoid logging secrets, full prompts containing sensitive information, or entire documents by default.

## 11. Implementation Principles

1. LangGraph owns agent orchestration.
2. FastAPI owns backend APIs and stream translation.
3. Next.js owns frontend rendering and interaction.
4. AI SDK UI consumes the agreed message-stream protocol.
5. Retrieval services own vector and graph query behavior.
6. PostgreSQL owns durable conversation and application records.
7. Neo4j and the vector index own their respective knowledge representations.
8. Context assembly is an explicit backend responsibility.
9. Source provenance and authorization must survive every retrieval and context step.
10. User-visible execution transparency must not reveal private chain-of-thought.

## 12. OpenSpec Alignment

This document is the durable architecture reference. When implementing a change, create or update the relevant OpenSpec proposal, capability spec, design, and tasks. Put change-specific technical decisions in that change's `design.md`; update this document only when the lasting architecture or responsibility boundaries change.
