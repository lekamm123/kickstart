"""Document loaders (spec 7.2 item 2).

Supports .txt/.md (plain), .html (tag-stripped), and .pdf (via PyMuPDF when
installed). All loading is from the local ``data/documents`` tree — the
ingestion manifest is an explicit allowlist; there is no crawling (spec 7.2
item 1). A blocklist rejects private/internal network URLs even if someone
adds one to the manifest.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from app.errors import AppValidationError


@dataclass(frozen=True)
class LoadedDocument:
    """Normalized text plus provenance extracted at load time."""

    document_id: str
    title: str
    text: str
    source_url: str
    source_type: str  # "synthetic" | "official_reference"
    topic: str
    jurisdiction: str
    effective_date: str | None
    notes: str
    page_count: int | None = None


def is_safe_public_url(url: str) -> bool:
    """Reject URLs that resolve to internal/private networks (SSRF guard).

    A host that cannot be resolved is treated as safe: this pipeline ingests
    local files only (no fetching), and an unresolvable host cannot reach an
    internal network. A host that DOES resolve to a private/loopback address
    is always rejected.
    """
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = parsed.hostname or ""
    unsafe_hosts = (
        "localhost",
        "localhost.localdomain",
        "0.0.0.0",  # noqa: S104 — deliberately blocked, never bound
        "::1",
        "metadata.google.internal",
    )
    if host in unsafe_hosts:
        return False
    return _host_is_public(host)


@lru_cache
def _host_is_public(host: str) -> bool:
    """Looked up once per host, because a manifest repeats the same few."""
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, OSError):
        # Unresolvable: unreachable, therefore not an SSRF vector.
        return True
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return True


def _strip_html(html: str) -> str:
    """Very small, dependency-free HTML-to-text for local reference files."""
    import re

    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?is)<br\s*/?>", "\n", text)
    text = re.sub(r"(?is)</p>", "\n\n", text)
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
    )
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def load_file(path: Path) -> str:
    """Extract text from a local file by extension."""
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md", ".yaml", ".yml"):
        return path.read_text(encoding="utf-8")
    if suffix == ".html":
        return _strip_html(path.read_text(encoding="utf-8"))
    if suffix == ".pdf":
        try:
            import fitz  # PyMuPDF
        except ImportError as exc:
            raise AppValidationError(
                "PDF loading requires the 'pymupdf' package; install it or use .md/.txt"
            ) from exc
        doc = fitz.open(path)
        pages = [page.get_text("text") for page in doc]
        doc.close()
        return "\n\n".join(pages)
    raise AppValidationError(f"Unsupported document type: {suffix}")


def load_manifest_document(entry: dict[str, object], *, base_dir: Path) -> LoadedDocument:
    """Build a LoadedDocument from one manifest entry (validated strictly)."""
    required = ("document_id", "title", "path", "source_url", "source_type")
    for key in required:
        if key not in entry:
            raise AppValidationError(f"manifest entry missing '{key}': {entry}")
    source_type = str(entry["source_type"])
    if source_type not in ("synthetic", "official_reference"):
        raise AppValidationError(
            f"source_type must be 'synthetic' or 'official_reference', got {source_type}"
        )
    source_url = str(entry["source_url"])
    if source_url.startswith(("http://", "https://")) and not is_safe_public_url(source_url):
        raise AppValidationError(f"blocked private/unsafe URL in manifest: {source_url}")

    path = (base_dir / str(entry["path"])).resolve()
    if not path.is_file():
        raise AppValidationError(f"document file not found: {path}")
    size = path.stat().st_size
    if size > 5 * 1024 * 1024:  # 5 MiB guard (spec: file size limits)
        raise AppValidationError(f"document too large ({size} bytes): {path}")

    text = load_file(path)
    if not text.strip():
        raise AppValidationError(f"document is empty after extraction: {path}")

    return LoadedDocument(
        document_id=str(entry["document_id"]),
        title=str(entry["title"]),
        text=text,
        source_url=source_url,
        source_type=source_type,
        topic=str(entry.get("topic", "")),
        jurisdiction=str(entry.get("jurisdiction", "US")),
        effective_date=(str(entry["effective_date"]) if entry.get("effective_date") else None),
        notes=str(entry.get("notes", "")),
    )
