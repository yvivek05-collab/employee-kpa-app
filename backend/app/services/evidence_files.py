"""Evidence file storage on disk, content checks, malware scan and video length.

Files are saved as <evidence_dir>/<company id>/<yyyy>/<mm>/<evidence id> without their
original extension, readable only through the application. Older evidence uploaded
before this change still lives in the database (`content`) until moved.
"""
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from fastapi import HTTPException
from app.core.config import settings

CHUNK = 1024 * 1024
# Leading bytes ("magic numbers") that each format must start with.
SIGNATURES = {
    "pdf": [b"%PDF"],
    "png": [b"\x89PNG\r\n\x1a\n"],
    "jpg": [b"\xff\xd8\xff"], "jpeg": [b"\xff\xd8\xff"],
    "xlsx": [b"PK\x03\x04"], "docx": [b"PK\x03\x04"],
    "xls": [b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"], "doc": [b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"],
    "webm": [b"\x1a\x45\xdf\xa3"],
}


def base_dir() -> Path:
    path = Path(settings().evidence_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def detected_ok(extension, head: bytes) -> bool:
    """Compare the file's real content type with its extension."""
    if extension in SIGNATURES:
        return any(head.startswith(s) for s in SIGNATURES[extension])
    if extension == "webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if extension == "avi":
        return head[:4] == b"RIFF" and head[8:12] == b"AVI "
    if extension in ("mp4", "mov"):
        return head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip")
    if extension in ("csv", "txt"):
        if b"\x00" in head:
            return False
        try:
            head.decode("utf-8")
        except UnicodeDecodeError:
            try:
                head.decode("cp1252")
            except UnicodeDecodeError:
                return False
        return True
    return False


class Upload:
    """A request body streamed into a temporary file inside the evidence folder."""

    def __init__(self):
        tmp = base_dir() / "tmp"
        tmp.mkdir(exist_ok=True)
        self.path = tmp / uuid.uuid4().hex
        self.size = 0
        self.sha = hashlib.sha256()
        self.head = b""

    async def receive(self, stream, max_bytes):
        with open(self.path, "wb") as out:
            async for chunk in stream:
                if not chunk:
                    continue
                self.size += len(chunk)
                if max_bytes is not None and self.size > max_bytes:
                    out.close()
                    self.discard()
                    raise HTTPException(413, f"The file is larger than the {max_bytes // (1024 * 1024)} MB allowed for this file type.")
                if len(self.head) < 64:
                    self.head += chunk[: 64 - len(self.head)]
                self.sha.update(chunk)
                out.write(chunk)
        return self

    def discard(self):
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass

    def keep(self, organization_id, evidence_id) -> str:
        """Move into place; returns the path relative to the evidence folder."""
        now = datetime.now(timezone.utc)
        relative = Path(organization_id) / f"{now:%Y}" / f"{now:%m}" / evidence_id
        target = base_dir() / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(self.path, target)
        return relative.as_posix()


def scan(path: Path) -> str:
    """'clean', 'infected', 'not_scanned' (no scanner) or 'error'. Uses clamd INSTREAM."""
    address = settings().clamd_socket
    try:
        if ":" in address and not address.startswith("/"):
            host, port = address.rsplit(":", 1)
            conn = socket.create_connection((host, int(port)), timeout=30)
        else:
            if not os.path.exists(address):
                return "not_scanned"
            conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            conn.settimeout(120)
            conn.connect(address)
    except (OSError, AttributeError, ValueError):
        return "not_scanned"
    try:
        with conn:
            conn.sendall(b"zINSTREAM\0")
            with open(path, "rb") as f:
                while block := f.read(CHUNK):
                    conn.sendall(struct.pack("!L", len(block)) + block)
            conn.sendall(struct.pack("!L", 0))
            reply = b""
            while not reply.endswith(b"\0"):
                part = conn.recv(4096)
                if not part:
                    break
                reply += part
        text = reply.decode(errors="replace")
        return "infected" if "FOUND" in text else "clean" if text.strip("\0").endswith("OK") else "error"
    except OSError:
        return "error"


def video_seconds(path: Path) -> int | None:
    """Length of a video in whole seconds, or None when ffprobe is not available."""
    tool = settings().ffprobe_path
    if not shutil.which(tool):
        return None
    try:
        out = subprocess.run([tool, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                             capture_output=True, timeout=60, check=False)
        return int(float(json.loads(out.stdout)["format"]["duration"]) + 0.999)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return None


def file_path(row) -> Path | None:
    return base_dir() / row.storage_path if row.storage_path else None


def available(row) -> bool:
    return bool(row.stored_bytes) and (bool(row.storage_path) and file_path(row).exists() or not row.storage_path)


def read_bytes(row) -> bytes:
    """Whole file (legacy rows from the database, new rows from disk)."""
    return file_path(row).read_bytes() if row.storage_path else (row.content or b"")


def erase(row):
    """Permanently remove the stored file; the evidence entry is kept."""
    if row.storage_path:
        try:
            file_path(row).unlink(missing_ok=True)
        except OSError:
            pass
    row.content = b""
    row.stored_bytes = 0


PREVIEWABLE = {"application/pdf", "image/png", "image/jpeg", "image/webp", "text/plain", "text/csv",
               "video/mp4", "video/webm", "video/quicktime"}
VERIFY_LIMIT = 50 * 1024 * 1024  # checksum is verified on every read up to this size


def response(row, inline=False):
    """Download (attachment) or preview (inline) response for one evidence file."""
    from urllib.parse import quote
    from fastapi.responses import FileResponse, Response
    if not available(row):
        raise HTTPException(410, "This evidence file was permanently deleted by an administrator")
    disposition = ("inline" if inline else "attachment") + "; filename*=UTF-8''" + quote(row.file_name, safe="")
    headers = {"Content-Disposition": disposition, "X-Content-Type-Options": "nosniff"}
    if inline:
        headers["Content-Security-Policy"] = "sandbox"
    media = row.media_type if inline else "application/octet-stream"
    if row.storage_path:
        path = file_path(row)
        if row.stored_bytes <= VERIFY_LIMIT and hashlib.sha256(path.read_bytes()).hexdigest() != row.sha256:
            raise HTTPException(409, "Evidence checksum mismatch")
        return FileResponse(path, media_type=media, headers=headers)
    content = row.content or b""
    if hashlib.sha256(content).hexdigest() != row.sha256:
        raise HTTPException(409, "Evidence checksum mismatch")
    return Response(content, media_type=media, headers=headers)
