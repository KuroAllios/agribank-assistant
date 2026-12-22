"""Import a folder of forms: one sub-folder per topic.

    uv run python -m app.forms.seed ../docs/forms [--topics topics.json] [--drafts drafts.json]

topics.json maps folder names to display topics ({"Mau_AD-Mail": "AD/Email"}); drafts.json maps
form codes (or titles) to {title, description} written earlier, so no model is called for them.
Only .docx files are imported; lock files (~$...) are skipped. Re-running skips known files.
"""

import argparse
import asyncio
import json
from pathlib import Path

from app.db import SessionLocal, init_db
from app.forms import service


def _topic(folder: str) -> str:
    for prefix in ("Mau_", "Mau "):
        if folder.startswith(prefix):
            return folder[len(prefix) :]
    return folder


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--topics", type=Path)
    ap.add_argument("--drafts", type=Path)
    ap.add_argument("--no-model", action="store_true", help="never call the model for drafts")
    args = ap.parse_args()
    topics = json.loads(args.topics.read_text()) if args.topics else {}
    drafts = json.loads(args.drafts.read_text()) if args.drafts else {}
    await init_db()
    total = 0
    async with SessionLocal() as session:
        for path in sorted(args.folder.rglob("*.docx")):
            if path.name.startswith("~$"):
                continue
            folder = path.relative_to(args.folder).parts[0]
            topic = topics.get(folder) or _topic(folder)
            forms = await service.import_file(
                session,
                path,
                path.name,
                topic,
                user="seed",
                use_model=not args.no_model,
                drafts=drafts,
            )
            total += len(forms)
            print(f"{len(forms):3d}  {path.relative_to(args.folder)}")
        await session.commit()
    print(f"{total} forms imported")


if __name__ == "__main__":
    asyncio.run(main())
