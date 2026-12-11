# UI/UX Design and Frontend Requirements

## 1. Purpose

This document defines the visual direction, information architecture, interaction patterns, and frontend requirements for the Knowledge Graph RAG Agent.

The interface should feel like a professional developer platform inspired by the clarity and restraint of Vercel's developer experience. Use the reference for visual direction only. Do not copy Vercel's logo, branding, or proprietary product layouts.

## 2. Visual Reference

The following screenshot is the primary visual reference for the initial frontend implementation. It contains three screens: the Dashboard (top), Graph Explorer (bottom-left), and AI Playground (bottom-right). Use it as the visual source of truth for layout, hierarchy, spacing, navigation, card styling, and the overall light SaaS aesthetic.

![Knowledge Graph RAG Agent UI reference: Dashboard, Graph Explorer, and AI Playground](./assets/kg-rag-agent-ui-reference.webp)

### How to interpret the reference

- **Dashboard:** follow the dark left sidebar, compact top bar, overview heading, metric cards, knowledge-graph overview, recent activity, and quick actions.
- **Graph Explorer:** follow the searchable/filterable graph workspace, central relationship canvas, and contextual entity details panel. Use React Flow for the interactive graph rather than treating the screenshot as a static image.
- **AI Playground:** follow the chat workspace, retrieval/execution progress panel, and source list. Render live status and answer content from the backend stream; do not hardcode the example content or metrics shown in the screenshot.

Treat the screenshot as a design reference, not as a source of real product data. All counts, names, activity entries, and source labels shown in it are illustrative placeholders. Preserve the design direction while adapting components to real API data and responsive layouts.

## 3. Design Principles

- **Developer-tool aesthetic:** prioritize clarity, precision, and useful technical information.
- **Minimal visual noise:** use restrained colors, subtle borders, and purposeful spacing.
- **Strong hierarchy:** make page titles, primary actions, status, and key data easy to scan.
- **Evidence first:** make source documents, graph relationships, retrieval results, and citations inspectable.
- **Progressive disclosure:** show essential information first and reveal technical detail when requested.
- **Consistent interaction:** reuse patterns for filters, tables, dialogs, status indicators, and detail panels.
- **Responsive behavior:** preserve core workflows on smaller screens, adapting dense graph and data views appropriately.

## 4. Visual Direction

Use a neutral foundation with clear typography and a restrained accent color. Prefer subtle surface contrast over heavy shadows or gradients. Use borders and spacing to distinguish sections. Reserve strong colors for meaningful states such as success, warning, error, or active selection.

The interface should support light and dark themes if practical. Both themes must maintain readable contrast and consistent semantic colors. Avoid decorative charts or metrics that do not help users make a decision.

## 5. Application Layout

### 4.1 Global Shell

Use a persistent application shell with:

- A left navigation sidebar.
- A compact top bar for page context and global actions.
- A main content region.
- Optional contextual detail panels for selected entities, documents, or execution traces.

The sidebar should clearly identify the current section and support a compact or collapsed state where useful.

### 4.2 Primary Navigation

Recommended navigation:

1. Overview
2. Documents
3. Knowledge Graph
4. Ontology
5. AI Playground
6. Retrieval Playground
7. Evaluations
8. Observability
9. Settings

Navigation labels may be adjusted as the product evolves, but avoid creating multiple destinations that expose the same workflow.

## 6. Page Requirements

### 5.1 Overview Dashboard

The dashboard should summarize system activity and health. Useful information includes:

- Total documents and ingestion status.
- Entity and relationship counts.
- Vector index status or size where available.
- Recent ingestion activity.
- Recent agent executions.
- Retrieval latency or success indicators.
- Recent errors and system warnings.

Each metric should have a clear definition and link to a relevant detail view. Avoid showing fabricated or placeholder production metrics as if they were real.

### 5.2 Documents

The documents page should provide:

- Upload action with supported file types and size limits.
- Search, sorting, and filtering.
- Document name, type, upload date, and ingestion status.
- Processing progress and failure details.
- Document detail view with metadata, extracted text/chunks, page references, and related graph entities.
- Safe delete and retry actions with confirmation where destructive.

Use clear empty, loading, partial, and error states.

### 5.3 Knowledge Graph Explorer

The graph explorer should combine a graph canvas with search and inspection controls.

Core interface elements:

- Search for an entity by name or property.
- Filter by entity type and relationship type.
- Interactive graph canvas with pan, zoom, selection, and bounded expansion.
- Selected entity panel showing type, properties, aliases, and source provenance.
- Relationship list showing direction and target entity.
- Path exploration for multi-hop connections.
- Links to source documents and relevant page/chunk references.

The graph should remain usable for larger datasets. Avoid loading the entire graph by default; use focused queries and incremental expansion. Provide a list or tabular alternative for users who need a non-visual view.

### 5.4 Ontology

The ontology page should allow users to inspect entity types, properties, relationship types, constraints, and versions.

The interface should distinguish read-only inspection from editing. Editing should show validation errors and explain the impact of schema changes. Destructive or compatibility-affecting actions require confirmation.

### 5.5 AI Playground

The AI Playground is the primary conversational interface.

It should include:

- Conversation history and a new-conversation action.
- Chat input with submit and cancel controls.
- Incremental answer streaming.
- Visible execution status, such as classifying query, selecting retrieval, searching, traversing graph, and generating answer.
- Tool activity and retrieval summaries.
- Matched entities and relationships when relevant.
- Retrieved evidence and source citations.
- Clear handling for insufficient evidence, errors, and cancelled runs.

Do not display private chain-of-thought. Show concise, user-safe execution events and evidence instead. Keep the final answer visually distinct from diagnostic details.

### 5.6 Retrieval Playground

The Retrieval Playground should help developers understand and compare retrieval behavior.

It should provide:

- Query input.
- Strategy selection: Vector, Graph, Hybrid, and supported optional strategies.
- Shared query settings where applicable, such as top-K and filters.
- Side-by-side or tabbed result comparison.
- Retrieved chunks, entities, relationships, and graph paths.
- Scores, retrieval method, source provenance, and latency where available.
- Empty and failed retrieval states.

Make it clear when a score is not directly comparable across retrieval strategies.

### 5.7 Evaluations

The evaluations page should show datasets, evaluation configurations, run history, metrics, and representative failures.

Users should be able to inspect an individual test case, expected evidence or answer, actual retrieval results, generated answer, citations, and trace. Metric definitions should be available near the metric values.

### 5.8 Observability

The observability area should expose ingestion and agent execution traces.

Useful views include:

- Execution list with status, time, duration, and request ID.
- Trace detail with ordered events or spans.
- Retrieval strategy and tool calls.
- Result counts and source references.
- Model usage, token counts, and estimated cost where available.
- Errors and retry information.

Sensitive values, provider secrets, and private reasoning must not be exposed.

### 5.9 Settings

Settings should contain only user- or workspace-facing configuration that the product actually supports, such as profile, theme, provider configuration status, and workspace preferences. Do not expose server secrets in the browser.

## 7. Shared Components and Interaction Patterns

Build reusable components for:

- Page header with title, description, and primary action.
- Sidebar navigation and top bar.
- Search input, filters, tabs, and pagination.
- Data table and empty state.
- Status badge and progress indicator.
- Detail drawer or side panel.
- Confirmation dialog.
- Source citation and document reference.
- Code/query viewer where appropriate.
- Execution timeline and trace event.
- Toast or inline feedback for actions.

Use consistent labels and status semantics across the application.

## 8. Streaming UI Requirements

The frontend should render a live agent run as a sequence of understandable states:

1. Request accepted.
2. Query classified.
3. Retrieval strategy selected.
4. Tools started and completed.
5. Relevant entities or graph paths found.
6. Evidence assembled.
7. Answer text streamed incrementally.
8. Citations attached and run completed.

Events should be concise and user-safe. The UI must distinguish an in-progress response from a completed response and handle cancellation, network interruption, and backend errors.

The frontend should consume the agreed AI SDK UI Message Stream Protocol integration. Application-specific events should be represented using supported typed data parts rather than assuming arbitrary SSE event names are automatically understood by `useChat()`.

## 9. Responsive and Accessibility Requirements

- The sidebar may collapse into a mobile navigation drawer.
- Dense tables should support horizontal scrolling or a compact alternative.
- Graph canvas controls must remain accessible and have a list-based alternative.
- All actions should be keyboard accessible.
- Inputs must have labels and clear validation messages.
- Focus states must be visible.
- Status must not be communicated by color alone.
- Respect reduced-motion preferences.

## 10. Frontend Technology Direction

Recommended frontend stack:

- Next.js App Router.
- TypeScript.
- Tailwind CSS.
- shadcn/ui for foundational components.
- Vercel AI SDK UI (`@ai-sdk/react`) for chat state and streaming integration.
- AI Elements for composable AI interface patterns where useful.
- React Flow for graph visualization and interactive node-based views.
- Recharts for dashboard and evaluation charts.

Use the installed versions and their official APIs. Do not assume a component or protocol API from an older version remains unchanged.

## 11. Frontend Architecture Boundaries

- Next.js owns routing, page composition, UI state, and user interaction.
- AI SDK UI owns chat interaction state and consumes the agreed message-stream format.
- FastAPI owns backend API endpoints and translates orchestration events into the frontend stream contract.
- LangGraph owns agent orchestration; it is not implemented in React components.
- The browser must not connect directly to Neo4j, PostgreSQL, Redis, or provider secrets.
- Shared event and API schemas should be documented and validated on both backend and frontend.

## 12. UI Quality Checklist

Before considering a page complete, verify:

- It has loading, empty, error, and success states.
- Primary and destructive actions behave correctly.
- Data is clearly labeled and not fabricated.
- Search and filters have predictable behavior.
- Keyboard navigation and focus are usable.
- Responsive layouts remain functional.
- Long text, large result sets, and missing metadata are handled.
- Sensitive internal reasoning and secrets are never rendered.
