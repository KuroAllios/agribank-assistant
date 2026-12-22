"""The log export zips the logs with API keys, the DB password and the launch token removed."""

import asyncio
import io
import json
import zipfile

from app.api import system
from app.config import get_settings


def test_export_removes_secrets(tmp_path, monkeypatch):
    s = get_settings()
    files = tmp_path / "data" / "files"
    files.mkdir(parents=True)
    logs = tmp_path / "data" / "logs"
    logs.mkdir()
    key = "sk-or-v1-0123456789abcdef"
    monkeypatch.setattr(s, "data_dir", files)
    monkeypatch.setattr(s, "embedding_api_key", key)
    monkeypatch.setattr(
        s, "database_url", "postgresql+asyncpg://agribank:pw-Secret99@127.0.0.1:1/db"
    )
    monkeypatch.setenv("APP_TOKEN", "launch-token-abc123")
    (logs / "api.log").write_text(
        f"auth {key}\ndb pw-Secret99\nGET /auth?token=launch-token-abc123\n"
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.x\nchat failed: ok\n"
    )

    async def fake_status(**_):
        return {"config": {"embedding_api_key": system.MASK}, "server": {"models": ["a"], "ok": 1}}

    monkeypatch.setattr(system, "status", fake_status)
    resp = asyncio.run(system.export_logs(p=None))
    z = zipfile.ZipFile(io.BytesIO(resp.body))
    log = z.read("logs/api.log").decode()
    for secret in (key, "pw-Secret99", "launch-token-abc123", "eyJhbGciOiJIUzI1NiJ9"):
        assert secret not in log
    assert "chat failed: ok" in log
    info = json.loads(z.read("info.json"))
    assert info["status"]["server"] == {"ok": 1}  # model lists left out
