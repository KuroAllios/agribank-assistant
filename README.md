# Agribank Assistant (branch edition)

A self-hosted Windows app for asking questions about your own documents: manuals, procedures,
forms. Answers cite the passages they come from and show the screenshots in them. Everything
runs on the PC: the app, its database and document reading. Answers come from a model server
you choose.

The UI is in Vietnamese.

## What it does

- **Hỏi đáp**: chat over your document collections, with citations and the manuals'
  screenshots; points to the right form to download when a question needs one.
- **Tài liệu**: upload PDF, Word, Excel and scans; review the extracted text side by side with
  the original pages before it is indexed.
- **Biểu mẫu**: a library of downloadable forms, found by the chat when relevant.
- **Cài đặt**: model servers, models, index and document reading.

## Models

Chat answers and embeddings (document search) are configured separately in Settings.

| Use | Options |
| --- | --- |
| Chat | A model server on the PC (LM Studio, Ollama, llama.cpp), any OpenAI-compatible endpoint (OpenRouter, OpenAI, vLLM…), or a ChatGPT account (Plus/Pro/Business, signed in with a device code) |
| Embeddings | A model server on the PC, or any OpenAI-compatible `/embeddings` endpoint such as OpenRouter. Always required: the ChatGPT option covers chat only |

The app detects the models a server offers (LM Studio also reports which are loaded). Models on
remote servers must be chosen explicitly. With an external model, questions and the matching
document passages leave the PC; the app shows a reminder not to use it for confidential data.

Suggested local setup (e.g. a 12–16 GB GPU): Qwen3.5-9B Q4_K_M for chat and Qwen3-Embedding-0.6B
for embeddings, in LM Studio with its server started (port 1234).

## Two installers

| Installer | Size | Contents |
| --- | --- | --- |
| `Agribank Assistant_x.y.z_x64-setup.exe` | ~100 MB | The app (Tauri shell), Python with the API, PostgreSQL + pgvector, the web UI |
| `Agribank Docling_x.y.z_x64-setup.exe` | ~1 GB | Docling (CPU) with its layout, table and OCR models, behind a small docling-serve compatible server |

Both install per user, no administrator rights needed. Data (database, uploaded files, logs)
is kept in `<install folder>\data` and survives upgrades and uninstalling.

Without the Docling add-on on the PC, Settings takes the address of another machine running
it, so one machine can read documents for a whole branch:

```
python server.py --host 0.0.0.0 --port 5001 --api-key <key>
```

Any [docling-serve](https://github.com/docling-project/docling-serve) works too.

## How it runs

```
agribank-assistant.exe (Tauri, WebView2)
 ├─ PostgreSQL + pgvector     per-user data folder, random password, free port
 ├─ API (FastAPI) + worker    serves the web UI; one-time launch token, local requests only
 └─ Agribank Docling          when installed
model servers: LM Studio / Ollama / OpenAI-compatible / ChatGPT
```

The window opens the UI with a one-time token that sets an HttpOnly session cookie; the API
answers only requests addressed to 127.0.0.1/localhost.

## Repository

| Path | |
| --- | --- |
| `backend/` | FastAPI API and ingestion worker (Python 3.12, uv) |
| `frontend/` | Next.js UI, exported as static files |
| `shell/` | Tauri v2 shell: starts and stops the services |
| `docling-addon/` | Docling add-on server and its NSIS installer script |
| `scripts/` | `prepare.sh` (WSL: build the UI, sync to a Windows folder), `build.ps1` (Windows: runtimes and installers) |

## Building

On Windows with Rust (MSVC), Visual Studio Build Tools (C++, for pgvector) and Python downloads
allowed; Node 24 and uv where the UI and requirements are prepared:

```
scripts/prepare.sh /mnt/f/data/agribank-branch          # WSL or any Unix shell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1 -Target all   # Windows
```

Installers are written to `dist\`. `build.ps1` downloads python-build-standalone, the
PostgreSQL binaries, pgvector's source (built with MSVC) and Docling's models, and caches them
in `.cache\`.

## Development

Needs PostgreSQL with pgvector (`DATABASE_URL`, default
`postgresql+asyncpg://agribank:agribank@127.0.0.1:55432/agribank`).

```
cd backend && uv sync && APP_TOKEN=dev uv run uvicorn app.main:app --port 8020
cd backend && uv run python -m app.worker
cd frontend && npm install && npx next dev        # proxies /api to :8020
cd docling-addon && uv sync && uv run python server.py --port 5001
```

Open `http://127.0.0.1:8020/auth?token=dev` to sign in and use the built UI
(`STATIC_DIR=../frontend/out`), or the Next dev server for UI work.
