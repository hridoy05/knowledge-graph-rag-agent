# Platform Foundation Specification

## Purpose

Defines the repository structure and local development environment that every contributor and later capability builds on: the applications, local infrastructure, configuration, health checks, and standard commands needed to run the platform reproducibly.

## Requirements

### Requirement: Repository layout
The repository SHALL keep the FastAPI backend runnable from the repository root and the Next.js frontend in a `frontend/` subfolder, alongside a local infrastructure definition, so each concern can be built and run independently without monorepo workspace tooling.

#### Scenario: Fresh clone exposes both applications
- **WHEN** a developer inspects the repository after a fresh clone
- **THEN** a root-level FastAPI backend, a Next.js frontend under `frontend/`, and a local infrastructure definition are present as distinct areas

#### Scenario: Applications build independently
- **WHEN** the frontend application is built without building the backend application, or the backend is built without the frontend
- **THEN** each build succeeds on its own

#### Scenario: No workspace tooling required
- **WHEN** a developer inspects the repository for package management
- **THEN** the backend uses `uv` at the root and the frontend uses npm in `frontend/`, with no pnpm workspace or monorepo configuration

### Requirement: Local infrastructure provisioning
The repository SHALL define a Docker Compose environment that provisions PostgreSQL with the pgvector extension, Neo4j, and Redis, using persistent volumes and documented host ports.

#### Scenario: Services start from the documented command
- **WHEN** a developer runs the documented local infrastructure command with Docker available
- **THEN** PostgreSQL, Neo4j, and Redis start and report healthy

#### Scenario: pgvector is available after startup
- **WHEN** the PostgreSQL service is healthy and the documented initialization has run
- **THEN** the `vector` extension is installed in the application database and can be used by migrations

#### Scenario: Data survives a restart
- **WHEN** the infrastructure is stopped and started again without deleting volumes
- **THEN** previously written database and graph data is still present

#### Scenario: Missing Docker is reported clearly
- **WHEN** a developer runs the infrastructure command without a working Docker runtime
- **THEN** the command fails with a message that identifies Docker as the prerequisite

### Requirement: Backend health and readiness endpoints
The backend SHALL expose versioned liveness and readiness endpoints under `/api/v1` that report application status and, for readiness, the connectivity of required dependencies.

#### Scenario: Liveness succeeds without dependencies
- **WHEN** the backend process is running but PostgreSQL, Neo4j, or Redis is unreachable
- **THEN** the liveness endpoint returns a successful response

#### Scenario: Readiness reflects dependency state
- **WHEN** a required dependency is unreachable
- **THEN** the readiness endpoint reports a non-success status and identifies the unavailable dependency

#### Scenario: Readiness succeeds when dependencies are reachable
- **WHEN** the backend and all required dependencies are running
- **THEN** the readiness endpoint returns a successful response

### Requirement: Configuration validation
Each application SHALL load configuration from environment variables, validate required values at startup, and fail with an actionable message when configuration is missing or invalid.

#### Scenario: Missing required configuration fails fast
- **WHEN** an application starts without a required environment variable
- **THEN** startup fails before serving requests and the error names the missing variable

#### Scenario: Example configuration is documented
- **WHEN** a developer looks for configuration guidance
- **THEN** example environment files list every required variable with non-secret placeholder values

#### Scenario: Secrets stay out of the browser bundle
- **WHEN** the frontend production bundle is built
- **THEN** server-side secrets such as database credentials and provider keys are not included in client-visible output

### Requirement: Standard developer commands
The repository SHALL provide documented root commands for installing dependencies, running both applications in development, linting, type checking, testing, and managing local infrastructure.

#### Scenario: Onboarding from a clean checkout
- **WHEN** a developer follows the setup guide on a clean checkout
- **THEN** they can install dependencies, start infrastructure, start both applications, and reach the frontend and backend health endpoints

#### Scenario: Quality commands cover both applications
- **WHEN** a developer runs the documented lint, typecheck, or test command
- **THEN** the command checks the corresponding application and exits non-zero on failure

### Requirement: Frontend application shell
The frontend SHALL serve a minimal application shell that starts successfully and clearly indicates the application is running, without presenting fabricated product data.

#### Scenario: Root route is reachable
- **WHEN** the frontend application is running and a developer opens the root route
- **THEN** a rendered shell page is returned and no placeholder metrics or records are shown as real data

#### Scenario: Frontend reports backend connectivity
- **WHEN** the root route loads and the configured backend is reachable
- **THEN** the shell indicates backend connectivity using the backend health endpoint response rather than a hardcoded value

### Requirement: Continuous integration baseline
The repository SHALL define a CI check that runs the documented lint, typecheck, and test commands for the applications on proposed changes.

#### Scenario: Failing check blocks a change
- **WHEN** a change introduces a lint, type, or test failure
- **THEN** the CI check fails and reports the failing command
