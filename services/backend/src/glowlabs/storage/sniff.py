"""Media type detection from content, and file-name hygiene.

The stored media type always comes from the bytes. The extension and the type
the client declared are only cross-checked: when they contradict the content,
the upload is refused. Types outside the allow-list (executables, HTML, SVG,
scripts, archives, anything unrecognized) are refused.
"""

from __future__ import annotations

import codecs
import unicodedata

# media type -> extensions a file of that type may carry
ALLOWED: dict[str, frozenset[str]] = {
    "image/jpeg": frozenset({"jpg", "jpeg"}),
    "image/png": frozenset({"png"}),
    "image/gif": frozenset({"gif"}),
    "image/webp": frozenset({"webp"}),
    "image/heic": frozenset({"heic", "heif"}),
    "video/mp4": frozenset({"mp4", "m4v"}),
    "video/quicktime": frozenset({"mov"}),
    "video/webm": frozenset({"webm"}),
    "audio/mpeg": frozenset({"mp3"}),
    "audio/mp4": frozenset({"m4a"}),
    "audio/wav": frozenset({"wav"}),
    "application/pdf": frozenset({"pdf"}),
    "text/plain": frozenset({"txt", "md", "csv", "srt", "vtt", "json"}),
}
_DECLARED_ALIASES = {
    "image/jpg": "image/jpeg", "audio/mp3": "audio/mpeg", "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav", "audio/x-m4a": "audio/mp4", "video/x-m4v": "video/mp4",
    "image/heif": "image/heic",
}
_HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"mif1", b"msf1"}
_TEXT_CONTROL_OK = {"\t", "\n", "\r"}


def _is_text(head: bytes) -> bool:
    if b"\x00" in head:
        return False
    try:
        # Incremental: the sample may end in the middle of a multi-byte character.
        text = codecs.getincrementaldecoder("utf-8")("strict").decode(head, final=False)
    except UnicodeDecodeError:
        return False
    return all(ch in _TEXT_CONTROL_OK or unicodedata.category(ch) != "Cc" for ch in text)


def detect_media_type(head: bytes) -> str | None:
    """Media type recognized from the first bytes, or None if not allowed."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio/wav"
    if head[4:8] == b"ftyp" and len(head) >= 12:
        brand = head[8:12]
        if brand == b"qt  ":
            return "video/quicktime"
        if brand in (b"M4A ", b"M4B "):
            return "audio/mp4"
        if brand in _HEIC_BRANDS:
            return "image/heic"
        return "video/mp4"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "video/webm" if b"webm" in head[:64] else None
    if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "audio/mpeg"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    if head and _is_text(head):
        return "text/plain"
    return None


def clean_filename(raw: str | None) -> str:
    """Display name for an upload: last path component, no control characters,
    at most 255 characters. Used as metadata only, never as a path."""
    name = unicodedata.normalize("NFC", raw or "")
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C").strip().strip(".")
    name = name.strip()
    if not name:
        return "unnamed"
    if len(name) > 255:
        stem, dot, extension = name.rpartition(".")
        name = (stem[: 254 - len(extension)] + dot + extension) if dot and len(extension) <= 10 else name[:255]
    return name


def extension_of(filename: str) -> str:
    return filename.rpartition(".")[2].lower() if "." in filename else ""


def check_upload(head: bytes, filename: str, declared: str | None) -> tuple[str | None, str | None]:
    """Returns ``(media_type, None)`` or ``(None, error_code)``."""
    detected = detect_media_type(head)
    if detected is None:
        return None, "unsupported_media_type"
    if extension_of(filename) not in ALLOWED[detected]:
        return None, "media_type_mismatch"
    essence = (declared or "").split(";", 1)[0].strip().lower()
    essence = _DECLARED_ALIASES.get(essence, essence)
    if essence in ALLOWED and essence != detected:
        return None, "media_type_mismatch"
    return detected, None
