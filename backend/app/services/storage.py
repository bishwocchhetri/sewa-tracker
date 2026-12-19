"""File storage abstraction, upload validation, EXIF stripping and malware scanning."""
from __future__ import annotations

import hashlib
import io
import os
import socket
import struct
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import settings
from app.core.errors import AppError, bad_request

Image.MAX_IMAGE_PIXELS = 25_000_000

ALLOWED_TYPES: dict[str, str] = {
    "application/pdf": "pdf",
    "image/jpeg": "jpg",
    "image/png": "png",
}
MIME_BY_EXT = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png"}
EICAR_SIGNATURE = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


class StorageBackend(ABC):
    """Abstract file storage. Implement this for S3-compatible storage."""

    @abstractmethod
    def save(self, key: str, data: bytes) -> None:
        """Persist bytes under a relative key."""

    @abstractmethod
    def read(self, key: str) -> bytes:
        """Read bytes for a relative key."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete a key if it exists."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Return True if a key exists."""

    @abstractmethod
    def local_path(self, key: str) -> Path | None:
        """Return a local filesystem path when the backend is local."""


class LocalStorage(StorageBackend):
    """Store files outside any public web root with UUID-based keys."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if self.root not in candidate.parents and candidate != self.root:
            raise ValueError("Storage key escapes the storage root")
        return candidate

    def save(self, key: str, data: bytes) -> None:
        """Write bytes atomically using a temporary sibling file."""
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)

    def read(self, key: str) -> bytes:
        """Read a file's bytes."""
        return self._resolve(key).read_bytes()

    def delete(self, key: str) -> None:
        """Remove a file if present."""
        try:
            self._resolve(key).unlink()
        except FileNotFoundError:
            pass

    def exists(self, key: str) -> bool:
        """Return True if the stored file exists."""
        return self._resolve(key).is_file()

    def local_path(self, key: str) -> Path | None:
        """Return the absolute local path."""
        return self._resolve(key)


storage: StorageBackend = LocalStorage(settings.storage_dir)


def set_storage(backend: StorageBackend) -> None:
    """Replace the active storage backend (used by tests and S3 adapters)."""
    global storage
    storage = backend


def _uuid_name(extension: str) -> str:
    return f"{uuid.uuid4().hex}.{extension}"


def detect_magic(data: bytes) -> str | None:
    """Detect a file's real type from magic bytes. Returns a MIME type or None."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return None


def sanitize_upload(original_filename: str, data: bytes) -> tuple[bytes, str, str, str]:
    """Validate an upload and return ``(clean_bytes, mime, extension, safe_name)``.

    Checks size, extension, magic bytes and (for images) decodes and re-encodes
    the file to strip EXIF and other metadata.
    """
    if not data:
        raise bad_request("The uploaded file is empty.", "EMPTY_FILE")
    if len(data) > settings.max_upload_bytes:
        raise AppError(413, "File is larger than the 5 MB limit.", "FILE_TOO_LARGE")
    safe_name = Path(original_filename or "upload").name[:255]
    if "." not in safe_name:
        raise bad_request("File must have a .pdf, .jpg or .png extension.", "INVALID_FILE_TYPE")
    ext = safe_name.rsplit(".", 1)[1].lower()
    expected_mime = MIME_BY_EXT.get(ext)
    if expected_mime is None:
        raise bad_request("Only PDF, JPG and PNG files are allowed.", "INVALID_FILE_TYPE")
    detected = detect_magic(data)
    if detected is None or detected != expected_mime:
        raise bad_request("File content does not match its extension.", "INVALID_FILE_TYPE")
    if detected == "application/pdf":
        return data, detected, "pdf", safe_name
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            transposed = ImageOps.exif_transpose(image)
            if transposed is None:
                raise bad_request("Image could not be processed.")
            buffer = io.BytesIO()
            if detected == "image/jpeg":
                if transposed.mode not in ("RGB", "L"):
                    transposed = transposed.convert("RGB")
                transposed.save(buffer, format="JPEG", quality=88, optimize=True)
                extension = "jpg"
            else:
                if transposed.mode not in ("RGB", "RGBA", "L", "LA", "P"):
                    transposed = transposed.convert("RGBA")
                transposed.save(buffer, format="PNG", optimize=True)
                extension = "png"
            clean = buffer.getvalue()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise bad_request("The image file is corrupt or unreadable.", "INVALID_IMAGE") from exc
    return clean, detected, extension, safe_name


def sha256_hex(data: bytes) -> str:
    """Return the SHA-256 hex digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def scan_bytes(data: bytes) -> str:
    """Scan bytes for malware. Returns ``clean``, ``infected`` or ``error``.

    When ``CLAMAV_HOST`` is set, the ClamAV daemon is queried with the INSTREAM
    protocol. Without ClamAV (local development and tests), the well-known
    EICAR antivirus test signature is detected so the infected-file flow can
    be verified without the daemon. Production compose always uses ClamAV.
    """
    if settings.clamav_host:
        try:
            with socket.create_connection((settings.clamav_host, settings.clamav_port), timeout=10) as sock:
                sock.sendall(b"zINSTREAM\0")
                for offset in range(0, len(data), 65536):
                    chunk = data[offset: offset + 65536]
                    sock.sendall(struct.pack("!I", len(chunk)) + chunk)
                sock.sendall(struct.pack("!I", 0))
                response = sock.recv(4096).decode("utf-8", errors="replace")
            if "FOUND" in response:
                return "infected"
            if "OK" in response:
                return "clean"
            return "error"
        except OSError:
            return "error"
    return "infected" if EICAR_SIGNATURE in data else "clean"


@dataclass(frozen=True)
class StoredUpload:
    """Metadata returned after storing an upload."""

    stored_filename: str
    storage_key: str
    mime_type: str
    size_bytes: int
    sha256: str


def store_upload(municipality_id: int, request_id: int, clean_bytes: bytes, mime: str, extension: str) -> StoredUpload:
    """Store a validated upload under a UUID name outside the public web root."""
    stored_filename = _uuid_name(extension)
    key = f"uploads/requests/{municipality_id}/{request_id}/{stored_filename}"
    storage.save(key, clean_bytes)
    return StoredUpload(
        stored_filename=stored_filename,
        storage_key=key,
        mime_type=mime,
        size_bytes=len(clean_bytes),
        sha256=sha256_hex(clean_bytes),
    )


def read_asset_data_uri(key: str | None, mime: str = "image/png") -> str:
    """Return a stored image as a data URI for embedding in PDFs."""
    import base64

    if not key:
        return ""
    try:
        data = storage.read(key)
    except Exception:
        return ""
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
