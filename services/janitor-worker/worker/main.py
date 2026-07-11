from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path

import asyncpg

from .config import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main() -> None:
    pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=3)
    try:
        while True:
            await sweep(pool, Path(settings.blob_root))
            await asyncio.sleep(settings.sweep_interval_seconds)
    finally:
        await pool.close()


async def sweep(pool: asyncpg.Pool, blob_root: Path) -> None:
    async with pool.acquire() as connection:
        expired = await connection.fetch(
            """
            UPDATE upload_sessions
            SET status = 'expired'
            WHERE status = 'open' AND expires_at < now()
            RETURNING id
            """
        )
        for row in expired:
            shutil.rmtree(blob_root / "chunks" / str(row["id"]), ignore_errors=True)

        staged = await connection.fetch(
            """
            SELECT storage_path
            FROM staged_blobs
            WHERE status <> 'promoted'
              AND updated_at < now() - ($1::text || ' minutes')::interval
            """,
            settings.grace_minutes,
        )
        for row in staged:
            Path(row["storage_path"]).unlink(missing_ok=True)

    logger.info("janitor sweep complete", extra={"expired_uploads": len(expired)})


if __name__ == "__main__":
    asyncio.run(main())

