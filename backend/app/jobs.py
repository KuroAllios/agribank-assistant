"""Postgres-backed job queue (no extra broker to run in the air-gapped cluster)."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Job

STALE_AFTER = "2 hours"


async def enqueue(session: AsyncSession, kind: str, **payload) -> None:
    session.add(Job(kind=kind, payload={k: str(v) for k, v in payload.items()}))


async def claim(session: AsyncSession) -> Job | None:
    row = (
        await session.execute(
            text(
                """
                UPDATE jobs SET status = 'running', locked_at = now(), attempts = attempts + 1
                WHERE id = (
                    SELECT id FROM jobs
                    WHERE status = 'queued' AND run_after <= now()
                    ORDER BY id
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                RETURNING id
                """
            )
        )
    ).first()
    await session.commit()
    return await session.get(Job, row.id) if row else None


async def requeue_stale(session: AsyncSession) -> None:
    """Jobs left 'running' by a crashed worker go back to the queue."""
    await session.execute(
        text(
            "UPDATE jobs SET status = 'queued', locked_at = NULL "
            f"WHERE status = 'running' AND locked_at < now() - interval '{STALE_AFTER}'"
        )
    )
    await session.commit()


async def finish(session: AsyncSession, job: Job, error: str | None = None) -> None:
    job.status = "failed" if error else "done"
    job.error = error
    await session.commit()
