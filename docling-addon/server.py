"""Agribank Docling: Docling on CPU behind the part of docling-serve's API that the app uses.

    POST /v1/convert/file/async   one file; form fields do_ocr ("true"/"false")
    GET  /v1/status/poll/{id}     ?wait=seconds
    GET  /v1/result/{id}          {"document": {"json_content": DoclingDocument}}
    GET  /health

Agribank Assistant starts it on this PC (127.0.0.1). To share one machine within a branch:
    python server.py --host 0.0.0.0 --port 5001 --api-key <key>
and enter http://<machine>:5001 and the key in each PC's settings.

Documents are converted one at a time (CPU-bound; the models are not thread-safe). Models load on
the first document (a few seconds, about 0.5 GB) and stay loaded.
"""

import argparse
import asyncio
import hmac
import logging
import os
import shutil
import tempfile
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path

import uvicorn
from fastapi import Depends, FastAPI, Form, Header, HTTPException, UploadFile

log = logging.getLogger("agribank-docling")
MAX_BYTES = 200 * 1024 * 1024
KEEP_S = 3600  # results nobody fetched are dropped after an hour

app = FastAPI(title="Agribank Docling", docs_url=None, redoc_url=None)
_tasks: dict[str, dict] = {}
_lock = threading.Lock()
_api_key = os.environ.get("DOCLING_API_KEY", "")


def check_key(x_api_key: str = Header("")) -> None:
    if _api_key and not hmac.compare_digest(x_api_key, _api_key):
        raise HTTPException(401, "bad api key")


@lru_cache(maxsize=2)
def _converter(do_ocr: bool):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
    from docling.document_converter import DocumentConverter, PdfFormatOption

    opts = PdfPipelineOptions()
    if os.environ.get("DOCLING_ARTIFACTS_PATH"):
        opts.artifacts_path = os.environ["DOCLING_ARTIFACTS_PATH"]
    opts.do_ocr = do_ocr
    opts.do_table_structure = True
    opts.table_structure_options.mode = TableFormerMode.ACCURATE
    opts.generate_picture_images = True
    opts.images_scale = 2.0
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}
    )


def _run(task_id: str, path: Path, do_ocr: bool) -> None:
    task = _tasks[task_id]
    try:
        with _lock:
            task["status"] = "started"
            t = time.monotonic()
            doc = _converter(do_ocr).convert(path, raises_on_error=True).document
        task.update(status="success", doc=doc.export_to_dict(), took=time.monotonic() - t)
        log.info("%s: %d pages in %.1fs", path.name, len(doc.pages), task["took"])
    except Exception as exc:
        log.exception("%s failed", path.name)
        task.update(status="failure", error=str(exc))
    finally:
        task["done_at"] = time.monotonic()
        shutil.rmtree(path.parent, ignore_errors=True)


def _sweep() -> None:
    now = time.monotonic()
    for k in [k for k, t in _tasks.items() if now - t.get("done_at", now) > KEEP_S]:
        _tasks.pop(k, None)


@app.post("/v1/convert/file/async", dependencies=[Depends(check_key)])
async def convert(files: list[UploadFile], do_ocr: str = Form("false")):
    _sweep()
    upload = files[0]
    name = Path(upload.filename or "file").name
    tmp = Path(tempfile.mkdtemp(prefix="docling-")) / name
    size = 0
    with tmp.open("wb") as f:
        while chunk := await upload.read(1 << 20):
            size += len(chunk)
            if size > MAX_BYTES:
                shutil.rmtree(tmp.parent, ignore_errors=True)
                raise HTTPException(413, "file too large")
            f.write(chunk)
    task_id = uuid.uuid4().hex
    _tasks[task_id] = {"status": "pending", "name": name}
    threading.Thread(target=_run, args=(task_id, tmp, do_ocr == "true"), daemon=True).start()
    return {"task_id": task_id, "task_type": "convert", "task_status": "pending"}


@app.get("/v1/status/poll/{task_id}", dependencies=[Depends(check_key)])
async def poll(task_id: str, wait: float = 0):
    deadline = time.monotonic() + min(wait, 30)
    while _tasks.get(task_id, {}).get("status") not in ("success", "failure", None):
        if time.monotonic() >= deadline:
            break
        await asyncio.sleep(0.25)
    task = _tasks.get(task_id)
    if task is None:
        raise HTTPException(404, "unknown task")
    return {"task_id": task_id, "task_type": "convert", "task_status": task["status"]}


@app.get("/v1/result/{task_id}", dependencies=[Depends(check_key)])
async def result(task_id: str):
    task = _tasks.get(task_id)
    if task is None or task["status"] not in ("success", "failure"):
        raise HTTPException(404, "no result")
    _tasks.pop(task_id, None)
    if task["status"] == "failure":
        return {"document": {}, "status": "failure", "errors": [{"error_message": task["error"]}]}
    return {
        "document": {"filename": task["name"], "json_content": task["doc"]},
        "status": "success",
        "errors": [],
        "processing_time": task["took"],
    }


@app.get("/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Agribank Docling")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5001)
    ap.add_argument("--api-key", default=os.environ.get("DOCLING_API_KEY", ""))
    args = ap.parse_args()
    if args.host not in ("127.0.0.1", "localhost") and not args.api_key:
        ap.error("--api-key is required when listening on the network")
    _api_key = args.api_key
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
