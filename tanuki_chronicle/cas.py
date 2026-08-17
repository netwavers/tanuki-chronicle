"""
Content-Addressable Storage (CAS) for TANUKI Chronicle Artifacts.

Provides deterministic SHA-256 content hashing, deduplication, and atomic
storage for documents, code artifacts, and research evidence.
"""

from __future__ import annotations
import hashlib
import os
from pathlib import Path
import tempfile
from typing import Optional, Tuple, Union


class CASStore:
    """
    Content-Addressable Storage engine.
    
    Artifacts are stored sharded by the first two characters of their SHA-256 digest:
    `<base_dir>/<sha256[:2]>/<sha256[2:]>.<ext>`
    """

    def __init__(self, base_dir: Union[str, Path] = ".chronicle/artifacts"):
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def calculate_hash(data: bytes) -> str:
        """Calculate standard SHA-256 hash formatted as 'sha256:<hexdigest>'."""
        digest = hashlib.sha256(data).hexdigest()
        return f"sha256:{digest}"

    @staticmethod
    def _extract_digest(content_hash: str) -> str:
        """Extract 64-character hexadecimal digest from 'sha256:<hex>', 'tanuki://artifact/<hash>', or raw hex."""
        if content_hash.startswith("tanuki://artifact/"):
            content_hash = content_hash[len("tanuki://artifact/") :]
        if content_hash.startswith("sha256:"):
            return content_hash.split(":", 1)[1].lower()
        return content_hash.lower()

    def _get_target_path(self, digest: str, ext: str) -> Path:
        """Resolve path on disk for given hex digest and extension."""
        clean_ext = ext.lstrip(".") if ext else "bin"
        prefix = digest[:2]
        rest = digest[2:]
        dir_path = self.base_dir / prefix
        dir_path.mkdir(parents=True, exist_ok=True)
        return dir_path / f"{rest}.{clean_ext}"

    def store_bytes(self, data: bytes, ext: str = "bin") -> Tuple[str, Path]:
        """
        Store raw bytes into CAS and return `(content_hash, file_path)`.
        Atomic write prevents partial reads.
        """
        content_hash = self.calculate_hash(data)
        digest = self._extract_digest(content_hash)
        target_path = self._get_target_path(digest, ext)

        if not target_path.exists():
            # Write atomically via temporary file
            temp_fd, temp_path = tempfile.mkstemp(dir=str(self.base_dir), prefix="tmp_cas_")
            try:
                with os.fdopen(temp_fd, "wb") as f:
                    f.write(data)
                os.replace(temp_path, target_path)
            except Exception:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
                raise

        return content_hash, target_path

    def store_text(self, text: str, ext: str = "md", encoding: str = "utf-8") -> Tuple[str, Path]:
        """Store UTF-8 string into CAS and return `(content_hash, file_path)`."""
        data = text.encode(encoding)
        return self.store_bytes(data, ext=ext)

    def store_file(self, source_path: Union[str, Path]) -> Tuple[str, Path]:
        """Copy existing file into CAS and return `(content_hash, file_path)`."""
        src = Path(source_path).resolve()
        if not src.exists() or not src.is_file():
            raise FileNotFoundError(f"Source file not found: {source_path}")
        
        ext = src.suffix.lstrip(".") or "bin"
        data = src.read_bytes()
        return self.store_bytes(data, ext=ext)

    def retrieve_bytes(self, content_hash: str) -> bytes:
        """Read and return bytes for a given content hash."""
        path = self.get_path(content_hash)
        if not path or not path.exists():
            raise FileNotFoundError(f"CAS artifact not found for hash: {content_hash}")
        return path.read_bytes()

    def retrieve_text(self, content_hash: str, encoding: str = "utf-8") -> str:
        """Read and decode UTF-8 string for a given content hash."""
        return self.retrieve_bytes(content_hash).decode(encoding)

    def exists(self, content_hash: str) -> bool:
        """Check if content hash exists in CAS store."""
        path = self.get_path(content_hash)
        return path is not None and path.exists()

    def get_path(self, content_hash: str) -> Optional[Path]:
        """
        Locate file path for given content hash across matching extensions.
        Returns None if not found.
        """
        digest = self._extract_digest(content_hash)
        if len(digest) < 2:
            return None
        prefix = digest[:2]
        rest = digest[2:]
        dir_path = self.base_dir / prefix
        if not dir_path.exists():
            return None

        # Search for file matching digest
        for candidate in dir_path.glob(f"{rest}.*"):
            if candidate.is_file():
                return candidate
        
        # Exact match with no extension
        exact = dir_path / rest
        if exact.is_file():
            return exact

        return None
