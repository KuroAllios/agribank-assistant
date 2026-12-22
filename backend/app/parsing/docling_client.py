"""Client for the Docling service: the Agribank Docling add-on, or any docling-serve.

Uses the async API (submit, poll, fetch) so long manuals don't hit HTTP timeouts.
"""

import asyncio
import json
import time
from pathlib import Path

import httpx

from app.config import get_settings


class DoclingError(RuntimeError):
    pass


async def health() -> str:
    """Empty when the service answers, else why not."""
    s = get_settings()
    if not s.docling_url:
        return "Chưa cài"
    headers = {"X-Api-Key": s.docling_api_key} if s.docling_api_key else {}
    try:
        async with httpx.AsyncClient(timeout=3, headers=headers) as client:
            (await client.get(f"{s.docling_url.rstrip('/')}/health")).raise_for_status()
        return ""
    except httpx.HTTPError as exc:
        return f"Không kết nối được {s.docling_url}: {type(exc).__name__}"


def _options(do_ocr: bool) -> dict:
    return {
        "to_formats": "json",
        "image_export_mode": "embedded",
        "include_images": "true",
        "images_scale": "2",
        "do_ocr": "true" if do_ocr else "false",
        "table_mode": "accurate",
        "do_table_structure": "true",
        "abort_on_error": "false",
    }


async def convert(
    path: Path, filename: str, *, do_ocr: bool = False, vlm: dict | None = None
) -> dict:
    """Return the DoclingDocument JSON for one file. `vlm` (url, params, ...) selects Docling's
    VLM pipeline: each page is read by that vision model (dots.ocr), much slower."""
    s = get_settings()
    if not s.docling_url:
        raise DoclingError("Chưa cài Agribank Docling.")
    base = s.docling_url.rstrip("/")
    headers = {"X-Api-Key": s.docling_api_key} if s.docling_api_key else {}
    data = _options(do_ocr)
    if vlm:
        data |= {"pipeline": "vlm", "vlm_pipeline_model_api": json.dumps(vlm)}
    # A VLM reads about a page every 20-60 s: allow long scans.
    deadline = time.monotonic() + (
        max(s.docling_timeout_s, 6 * 3600) if vlm else s.docling_timeout_s
    )
    async with httpx.AsyncClient(timeout=120, headers=headers) as client:
        with path.open("rb") as f:
            resp = await client.post(
                f"{base}/v1/convert/file/async",
                files={"files": (filename, f)},
                data=data,
            )
        if resp.status_code >= 400:
            raise DoclingError(f"docling-serve rejected {filename}: {resp.status_code} {resp.text}")
        task_id = resp.json()["task_id"]

        status = "pending"
        while status not in ("success", "failure"):
            if time.monotonic() > deadline:
                raise DoclingError(f"docling-serve timed out on {filename}")
            poll = await client.get(f"{base}/v1/status/poll/{task_id}", params={"wait": 10})
            poll.raise_for_status()
            status = poll.json()["task_status"]
            if status not in ("success", "failure"):
                await asyncio.sleep(1)
        if status == "failure":
            raise DoclingError(f"docling-serve failed to convert {filename}")

        result = await client.get(f"{base}/v1/result/{task_id}", timeout=600)
        result.raise_for_status()
        body = result.json()
        document = body.get("document") or {}
        if not document.get("json_content"):
            errors = "; ".join(e.get("error_message", "") for e in body.get("errors", []))
            raise DoclingError(f"docling-serve returned no document for {filename}: {errors}")
        return document["json_content"]
