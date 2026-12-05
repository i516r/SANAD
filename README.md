# SANAD | سَنَد

A bilingual Arabic/English project-management advisor with private, saved conversations. Answers are grounded in a local knowledge base (PMBOK guides plus 8,000+ real project case studies) using retrieval-augmented generation (RAG), and stream into the chat as they are written.

> **شرح المشروع بالعربي:** [docs/شرح-المشروع.md](docs/شرح-المشروع.md) · **تقييم جودة البحث:** [docs/تقييم-البحث.md](docs/تقييم-البحث.md)

## Requirements

- Python 3.11
- Node.js 24, and pnpm 12 (`npm install -g pnpm`) to install or change JavaScript dependencies. `pnpm-lock.yaml` is written by pnpm 12; build-script approvals live under `allowBuilds` in `pnpm-workspace.yaml`.
- PostgreSQL 16 or later

## Setup (Windows)

1. Copy `.env.example` to `.env` and fill in `DATABASE_URL` and `LLM_API_KEY`. The API loads the root `.env` on startup, and its values take precedence over existing environment variables.
2. Python dependencies, from the project root:
   ```bat
   py -3.11 -m venv .venv
   .venv\Scripts\python.exe -m pip install fastapi uvicorn "psycopg[binary]" python-dotenv faiss-cpu fastembed langchain-anthropic "langchain-community>=0.4.2,<0.5" langchain-core langchain-text-splitters httpx pytest
   ```
   (or `uv sync` if you use uv).
3. JavaScript dependencies: `npm install -g pnpm`, then `pnpm install`.
4. Create the database tables: `.venv\Scripts\python.exe scripts\move_to_local_db.py`

## Run locally

Double-click, in this order:

1. `start-api.cmd`: API on http://127.0.0.1:8080
2. `start-web.cmd`: website on http://127.0.0.1:5173, which forwards `/api` to the API

Then open http://127.0.0.1:5173/. The first start downloads the embedding model and builds the search index, which can take several minutes.

### Run with Docker

```bat
docker compose up --build
```

Then open http://localhost:8080. This runs PostgreSQL and the app (API and built website on one port). Put `LLM_API_KEY=...` in `.env` next to `docker-compose.yml`.

## Verify

| What | Command (from the project root) |
|---|---|
| Backend tests | `.venv\Scripts\python.exe -m pytest -q artifacts/api-server/python/test_api.py artifacts/api-server/python/test_http_errors.py artifacts/api-server/python/test_index.py` |
| Retrieval tests (real index) | `cd artifacts\api-server\python` then `..\..\..\.venv\Scripts\python.exe -m unittest test_rag -v` |
| Retrieval quality report | `.venv\Scripts\python.exe scripts\evaluate_retrieval.py --report docs/تقييم-البحث.md` |
| Browser tests (uses installed Edge) | `node_modules\.bin\playwright test` |
| TypeScript | `pnpm run typecheck` |
| Live end-to-end flow | `set APP_BASE_URL=http://127.0.0.1:5173` then `.venv\Scripts\python.exe scripts\verify_sanad_flow.py` (creates and deletes its own test account) |
| Regenerate API client after editing `openapi.yaml` | `pnpm --filter @workspace/api-spec run codegen` |

## Stack

- **Web:** React/Vite/TypeScript with Bootstrap 5, Framer Motion, Markdown replies, English/Arabic with RTL, light and dark themes. Replies stream in live, and each source can be expanded to show the passage it came from.
- **API:** Python 3.11, FastAPI, psycopg 3. The `users`, `sessions`, `conversations`, and `messages` tables live in PostgreSQL; the Drizzle schema in `lib/db/` documents them for database tooling.
- **RAG:** Markdown knowledge in `artifacts/api-server/python/knowledge/`, split into overlapping chunks, embedded locally with a multilingual MiniLM model (FastEmbed/ONNX) and searched with FAISS. Every answer includes the two closest core guides plus the closest case studies. the LLM writes the final answer only.
- `lib/api-spec/openapi.yaml` is the API contract used to generate the frontend client.

## Operations

- `LLM_API_KEY` stays on the server and never reaches browser code. Without it the advisor reports `KEY_MISSING`, while health and account endpoints still work.
- The embedding model runs locally after the first download. The FAISS index is stored in the ignored `.rag_index/` folder. On startup only added, edited, or deleted knowledge files are re-indexed (seconds); a full rebuild happens only when the embedding model or chunk settings change.
- The cloud LLM is chosen with `LLM_MODEL` in `.env` (together with `LLM_API_KEY`), or a local model with `LOCAL_MODEL`.
- Authentication uses scrypt password hashes, HttpOnly session cookies, and SHA-256 session token hashes, with same-origin checks and login rate limits.
- `scripts/clean_knowledge_text.py` fixes encoding damage (for example `â€™`) in knowledge files. Run it after adding new case studies.
