from abc import ABC, abstractmethod
from pathlib import Path
import shutil
from .config import get_settings


class StorageBackend(ABC):
    """Abstract storage interface so self-hosted local disk swaps cleanly to S3/R2/GCS."""

    @abstractmethod
    def resolve_path(self, key: str) -> Path:
        raise NotImplementedError

    @abstractmethod
    def save_file(self, key: str, src_path: Path) -> str:
        raise NotImplementedError

    @abstractmethod
    def exists(self, key: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def delete_prefix(self, prefix: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def public_url(self, key: str) -> str:
        raise NotImplementedError


class LocalStorageBackend(StorageBackend):
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, key: str) -> Path:
        clean = key.lstrip("/").replace("..", "")
        target = (self.root / clean).resolve()
        if not str(target).startswith(str(self.root)):
            raise ValueError("Invalid storage key")
        return target

    def resolve_path(self, key: str) -> Path:
        target = self._safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def save_file(self, key: str, src_path: Path) -> str:
        target = self._safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        if src_path.resolve() != target.resolve():
            shutil.copy2(src_path, target)
        return key

    def exists(self, key: str) -> bool:
        return self._safe_path(key).is_file()

    def delete_prefix(self, prefix: str) -> None:
        target = self._safe_path(prefix)
        if target.exists() and target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        elif target.exists():
            target.unlink(missing_ok=True)

    def public_url(self, key: str) -> str:
        return f"/api/media/{key.lstrip('/')}"


_storage_instance: StorageBackend | None = None


def get_storage() -> StorageBackend:
    global _storage_instance
    if _storage_instance is None:
        settings = get_settings()
        if settings.storage_backend == "local":
            _storage_instance = LocalStorageBackend(settings.data_dir / "storage")
        else:
            raise NotImplementedError(
                f"Storage backend '{settings.storage_backend}' not implemented yet. Use 'local'."
            )
    return _storage_instance
