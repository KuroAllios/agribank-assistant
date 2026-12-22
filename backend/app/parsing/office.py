"""LibreOffice conversions: legacy Office formats -> OOXML, any office file -> PDF preview."""

import asyncio
import shutil
import tempfile
from pathlib import Path

from app.config import get_settings

# Legacy format -> modern format Docling reads
LEGACY = {
    ".doc": "docx",
    ".rtf": "docx",
    ".odt": "docx",
    ".ppt": "pptx",
    ".odp": "pptx",
    ".xls": "xlsx",
    ".ods": "xlsx",
}


class OfficeError(RuntimeError):
    pass


async def convert(src: Path, target_ext: str, out_dir: Path, timeout: int = 300) -> Path:
    soffice = shutil.which(get_settings().soffice_bin)
    if soffice is None:
        raise OfficeError(
            f"LibreOffice is required to read {src.suffix} files but was not found "
            f"(SOFFICE_BIN={get_settings().soffice_bin})"
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    # A private profile per call lets several conversions run at once.
    with tempfile.TemporaryDirectory(prefix="lo-profile-") as profile:
        proc = await asyncio.create_subprocess_exec(
            soffice,
            f"-env:UserInstallation=file://{profile}",
            "--headless",
            "--convert-to",
            target_ext,
            "--outdir",
            str(out_dir),
            str(src),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, err = await asyncio.wait_for(proc.communicate(), timeout)
        except TimeoutError as exc:
            proc.kill()
            raise OfficeError(f"LibreOffice timed out converting {src.name}") from exc
    out = out_dir / f"{src.stem}.{target_ext}"
    if proc.returncode != 0 or not out.exists():
        raise OfficeError(f"LibreOffice could not convert {src.name}: {err.decode()[-500:]}")
    return out
