"""Office conversions: legacy formats -> OOXML, any office file -> PDF preview.

LibreOffice when it is installed; on Windows without it, Microsoft Office itself (Word, Excel,
PowerPoint through COM), which branch PCs have."""

import asyncio
import os
import shutil
import sys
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


def _soffice() -> str | None:
    found = shutil.which(get_settings().soffice_bin)
    if found or sys.platform != "win32":
        return found
    for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        exe = Path(root or "", "LibreOffice", "program", "soffice.exe")
        if root and exe.exists():
            return str(exe)
    return None


# Microsoft Office: application per source type, and its SaveAs format codes.
_MSO_APP = {
    ".doc": "word",
    ".docx": "word",
    ".rtf": "word",
    ".odt": "word",
    ".xls": "excel",
    ".xlsx": "excel",
    ".ods": "excel",
    ".ppt": "powerpoint",
    ".pptx": "powerpoint",
    ".odp": "powerpoint",
}
_MSO_FORMAT = {
    ("word", "docx"): 16,
    ("word", "pdf"): 17,
    ("excel", "xlsx"): 51,
    ("excel", "pdf"): 57,
    ("powerpoint", "pptx"): 24,
    ("powerpoint", "pdf"): 32,
}
# Paths arrive in environment variables, so file names need no quoting.
_MSO_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$src = $env:MSO_SRC; $out = $env:MSO_OUT; $fmt = [int]$env:MSO_FMT
switch ($env:MSO_APP) {
  'word' {
    $a = New-Object -ComObject Word.Application; $a.Visible = $false; $a.DisplayAlerts = 0
    try {
      $d = $a.Documents.Open($src, $false, $true, $false)
      $d.SaveAs2($out, $fmt); $d.Close($false)
    } finally { $a.Quit() }
  }
  'excel' {
    $a = New-Object -ComObject Excel.Application; $a.Visible = $false; $a.DisplayAlerts = $false
    try {
      $d = $a.Workbooks.Open($src, 0, $true)
      if ($fmt -eq 57) { $d.ExportAsFixedFormat(0, $out) } else { $d.SaveAs($out, $fmt) }
      $d.Close($false)
    } finally { $a.Quit() }
  }
  'powerpoint' {
    $a = New-Object -ComObject PowerPoint.Application
    try { $d = $a.Presentations.Open($src, -1, 0, 0); $d.SaveAs($out, $fmt); $d.Close() }
    finally { $a.Quit() }
  }
}
"""


async def _mso(src: Path, target_ext: str, out: Path, timeout: int) -> None:
    app = _MSO_APP.get(src.suffix.lower())
    fmt = _MSO_FORMAT.get((app, target_ext)) if app else None
    if fmt is None:
        raise OfficeError(f"Không chuyển được {src.suffix} sang {target_ext}.")
    env = {
        **os.environ,
        "MSO_SRC": str(src.resolve()),
        "MSO_OUT": str(out.resolve()),
        "MSO_FMT": str(fmt),
        "MSO_APP": app,
    }
    proc = await asyncio.create_subprocess_exec(
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        _MSO_SCRIPT,
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        creationflags=0x08000000,  # CREATE_NO_WINDOW
    )
    try:
        _, err = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError as exc:
        proc.kill()
        raise OfficeError(f"Microsoft Office chuyển {src.name} quá lâu.") from exc
    if proc.returncode != 0 or not out.exists():
        msg = err.decode(errors="replace")
        if "80040154" in msg or "Retrieving the COM class factory" in msg:
            raise OfficeError(f"Cần Microsoft Office hoặc LibreOffice để đọc tệp {src.suffix}.")
        raise OfficeError(f"Microsoft Office không chuyển được {src.name}: {msg[-400:]}")


async def convert(src: Path, target_ext: str, out_dir: Path, timeout: int = 300) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{src.stem}.{target_ext}"
    soffice = _soffice()
    if soffice is None:
        if sys.platform == "win32":
            await _mso(src, target_ext, out, timeout)
            return out
        raise OfficeError(
            f"LibreOffice is required to read {src.suffix} files but was not found "
            f"(SOFFICE_BIN={get_settings().soffice_bin})"
        )
    # A private profile per call lets several conversions run at once.
    with tempfile.TemporaryDirectory(prefix="lo-profile-") as profile:
        proc = await asyncio.create_subprocess_exec(
            soffice,
            f"-env:UserInstallation={Path(profile).as_uri()}",
            "--headless",
            "--convert-to",
            target_ext,
            "--outdir",
            str(out_dir),
            str(src),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, err = await asyncio.wait_for(proc.communicate(), timeout)
        except TimeoutError as exc:
            proc.kill()
            raise OfficeError(f"LibreOffice timed out converting {src.name}") from exc
    if proc.returncode != 0 or not out.exists():
        raise OfficeError(f"LibreOffice could not convert {src.name}: {err.decode()[-500:]}")
    return out
