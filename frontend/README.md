# Frontend

Next.js App Router application for the Knowledge Graph RAG Agent.

## Setup

```bash
npm install
cp .env.example .env
npm run dev
```

The app runs on http://localhost:3000 and expects the backend at
`NEXT_PUBLIC_API_BASE_URL` (default `http://localhost:8000`).

## Scripts

| Script | Purpose |
|---|---|
| `npm run dev` | Start the development server |
| `npm run build` | Build for production |
| `npm run start` | Serve the production build |
| `npm run lint` | Lint with Next.js/ESLint |
| `npm run typecheck` | Type check with TypeScript |
| `npm run test` | Run Vitest tests |

## Configuration

Only `NEXT_PUBLIC_*` variables are visible to the browser. Server secrets
(database credentials, Neo4j passwords, `OPENAI_API_KEY`) belong in the root
backend `.env` and must never be added here.

| Variable | Purpose |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | Backend base URL used by the app shell |
