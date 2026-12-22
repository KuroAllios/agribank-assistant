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

## Requirements

The app itself, without models:

| | Minimum | Recommended |
| --- | --- | --- |
| OS | Windows 10 64-bit (1809+) or 11 | Windows 11 |
| CPU | 4 cores | 8 cores |
| RAM | 8 GB | 16 GB |
| Disk | 2 GB app, 3 GB with the Docling add-on, plus documents | SSD |

The Docling add-on reads documents on the CPU and uses 2–4 GB of RAM while converting; a 42-page
PDF with screenshots takes about 1–2 minutes. On weak PCs, run Docling on one stronger machine
for the whole branch (Settings → Đọc tài liệu).

Models run in LM Studio or Ollama, on the same PC or a shared machine, and need memory on top
of the app.

## Suggested models

| PC | Chat | Embeddings | Notes |
| --- | --- | --- | --- |
| No GPU, 8–16 GB RAM | External: OpenRouter or a ChatGPT account | Qwen3-Embedding-0.6B (CPU is fine) | Local chat on CPU is too slow. Questions and matching passages leave the PC (Quy chế 3896). |
| GPU 6–8 GB VRAM, 16 GB RAM | Qwen3.5-4B Q4_K_M (~3 GB) | Qwen3-Embedding-0.6B | Good for short, direct questions. Phrase questions clearly ("Hướng dẫn…"): small models sometimes pick a form instead of the manual. |
| GPU 12–16 GB VRAM | Qwen3.5-9B Q4_K_M (~6 GB) | Qwen3-Embedding-0.6B | Recommended for most branches. |
| GPU 24 GB VRAM, 32 GB RAM | Gemma 4 26B A4B or Qwen3.5-27B, Q4_K_M (~16–17 GB) | Qwen3-Embedding-4B | Best answers for long procedures; can serve the whole branch from one machine. |

- Context length: at least 16k tokens in LM Studio; answers send up to 8 passages plus the
  conversation.
- Thinking is turned off by the app on LM Studio; thinking models otherwise answer slowly or not
  at all.
- Choose the embedding model once: changing it means re-indexing every document (Settings →
  Chỉ mục tìm kiếm does it in one click).
- Names: in LM Studio, search for the model name above; in Ollama, `qwen3.5:9b`,
  `qwen3-embedding:0.6b`, and so on.
- Scanned documents (optional): dots.ocr (3B, about 2–4 GB depending on quantization) in
  LM Studio, used only for uploads marked "Tài liệu scan". It reads each page as an image:
  roughly 10–60 s a page. It shares the GPU with the chat model; LM Studio loads it on first use.

## Install

1. Install [LM Studio](https://lmstudio.ai) (or Ollama). Download the models for your PC from
   the table above. In LM Studio's Developer tab, start the server (port 1234) and set the
   context length to 16k or more.
2. Download both installers from
   [Releases](https://github.com/KuroAllios/agribank-assistant/releases/latest).
3. Run `Agribank.Assistant_x.y.z_x64-setup.exe` and choose a folder. The installers are not
   code-signed: if Windows shows "Windows protected your PC", choose **More info → Run anyway**.
4. Run `Agribank.Docling_x.y.z_x64-setup.exe` to read documents on this PC. Skip it if another
   machine in the branch runs Docling (see below).
5. Open Agribank Assistant → **Cài đặt**:
   - **Hỏi đáp**: choose the server (LM Studio preset) and the chat model.
   - **Embedding**: the embedding model (same server, or a separate one).
   - **Đọc tài liệu**: for scans, VLM model `dots.ocr`.
6. Create a collection under **Tài liệu** and upload documents. Tick **Tài liệu scan** for
   scanned PDFs and images.

To upgrade, close the app and run the new installer into the same folder; data is kept. When
something goes wrong, **Cài đặt → Nhật ký → Tải nhật ký** saves the logs (keys removed) to send
to support.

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
