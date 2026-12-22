"""Background worker: python -m app.worker"""

import asyncio
import logging
import signal
import uuid

from app import jobs, overrides
from app.config import get_settings
from app.db import SessionLocal, init_db
from app.ingest.jobs import HANDLERS
from app.models import Document, Job

log = logging.getLogger("worker")
POLL_SECONDS = 2.0


async def run_once() -> bool:
    overrides.apply()  # settings may have changed in the app since the last job
    async with SessionLocal() as session:
        job = await jobs.claim(session)
        if job is None:
            return False
        job_id, kind, payload = job.id, job.kind, dict(job.payload)
        log.info("job %s %s %s", job_id, kind, payload)
        handler = HANDLERS.get(kind)
        try:
            if handler is None:
                raise ValueError(f"Unknown job kind {kind}")
            await handler(session, uuid.UUID(payload["document_id"]))
            await jobs.finish(session, job)
        except Exception as exc:  # noqa: BLE001 - recorded on the job, worker keeps running
            log.exception("job %s failed", job_id)
            error = f"{type(exc).__name__}: {exc}"[:2000]
            await session.rollback()
            job = await session.get(Job, job_id)
            doc = await session.get(Document, uuid.UUID(payload["document_id"]))
            if doc is not None and doc.status in ("parsing", "indexing"):
                doc.status, doc.error = "failed", error
            await jobs.finish(session, job, error)
        return True


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    get_settings().assets_dir.mkdir(parents=True, exist_ok=True)
    await init_db()
    async with SessionLocal() as session:
        await jobs.requeue_stale(session)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows: the app shell ends the worker with the process
            break
    log.info("worker started")
    while not stop.is_set():
        if not await run_once():
            try:
                await asyncio.wait_for(stop.wait(), POLL_SECONDS)
            except TimeoutError:
                pass


if __name__ == "__main__":
    asyncio.run(main())
