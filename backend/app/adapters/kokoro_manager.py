from dataclasses import dataclass, asdict
import importlib.util
from pathlib import Path
import threading
import httpx
from ..core.config import get_settings


RELEASE_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"

VOICES_FILE = {
    "filename": "voices-v1.0.bin",
    "url": f"{RELEASE_BASE}/voices-v1.0.bin",
    "expected_bytes": 28_214_398,
}


@dataclass(frozen=True)
class KokoroVariant:
    id: str
    label: str
    filename: str
    url: str
    model_bytes: int
    total_mb: int
    recommended_for: str

    def to_dict(self) -> dict:
        return asdict(self)


KOKORO_VARIANTS: dict[str, KokoroVariant] = {
    "int8": KokoroVariant(
        id="int8",
        label="INT8 Compact",
        filename="kokoro-v1.0.int8.onnx",
        url=f"{RELEASE_BASE}/kokoro-v1.0.int8.onnx",
        model_bytes=92_361_271,
        total_mb=115,
        recommended_for="Raspberry Pi 5 (4GB) & low-RAM systems",
    ),
    "fp16": KokoroVariant(
        id="fp16",
        label="FP16 Balanced",
        filename="kokoro-v1.0.fp16.onnx",
        url=f"{RELEASE_BASE}/kokoro-v1.0.fp16.onnx",
        model_bytes=177_464_787,
        total_mb=196,
        recommended_for="Best quality-to-size ratio for most desktops",
    ),
    "fp32": KokoroVariant(
        id="fp32",
        label="FP32 Full",
        filename="kokoro-v1.0.onnx",
        url=f"{RELEASE_BASE}/kokoro-v1.0.onnx",
        model_bytes=325_532_387,
        total_mb=337,
        recommended_for="Desktop PCs with plenty of RAM & disk",
    ),
}


def detect_installed_variant(model_dir: Path) -> KokoroVariant | None:
    """Return highest-precision complete variant present in model_dir."""
    voices_path = model_dir / VOICES_FILE["filename"]
    if not voices_path.is_file() or voices_path.stat().st_size < 1_000_000:
        return None
    for vid in ("fp32", "fp16", "int8"):
        variant = KOKORO_VARIANTS[vid]
        model_path = model_dir / variant.filename
        if model_path.is_file() and model_path.stat().st_size > 10_000_000:
            return variant
    return None


def is_kokoro_package_installed() -> bool:
    return (
        importlib.util.find_spec("kokoro_onnx") is not None
        and importlib.util.find_spec("soundfile") is not None
    )


class KokoroModelManager:
    """Thread-safe background downloader & lifecycle manager for Kokoro-82M ONNX weights."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state = "idle"  # idle | downloading | verifying | ready | error
        self._progress = 0
        self._downloaded_bytes = 0
        self._total_bytes = 0
        self._current_file = ""
        self._target_variant: str | None = None
        self._error_message: str | None = None
        self._on_change_callback = None

    def set_on_change(self, callback) -> None:
        self._on_change_callback = callback

    def _notify_change(self) -> None:
        if callable(self._on_change_callback):
            try:
                self._on_change_callback()
            except Exception:
                pass

    @property
    def model_dir(self) -> Path:
        path = get_settings().models_dir / "kokoro"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def get_status(self) -> dict:
        model_dir = self.model_dir
        installed = detect_installed_variant(model_dir)
        installed_files: list[str] = []
        disk_bytes = 0
        if model_dir.is_dir():
            for f in sorted(model_dir.iterdir()):
                if f.is_file() and not f.name.endswith(".part"):
                    installed_files.append(f.name)
                    disk_bytes += f.stat().st_size

        with self._lock:
            state = self._state
            if state not in ("downloading", "verifying", "error"):
                state = "ready" if installed else "idle"
            return {
                "state": state,
                "package_installed": is_kokoro_package_installed(),
                "installed_variant": installed.id if installed else None,
                "installed_label": installed.label if installed else None,
                "installed_files": installed_files,
                "disk_mb": round(disk_bytes / (1024 * 1024), 1),
                "target_variant": self._target_variant,
                "current_file": self._current_file,
                "progress": 100 if state == "ready" else self._progress,
                "downloaded_bytes": self._downloaded_bytes,
                "total_bytes": self._total_bytes,
                "error_message": self._error_message,
                "model_dir": str(model_dir),
                "variants": [v.to_dict() for v in KOKORO_VARIANTS.values()],
            }

    def start_download(self, variant_id: str) -> dict:
        vid = variant_id.strip().lower()
        if vid not in KOKORO_VARIANTS:
            raise ValueError(f"Unknown Kokoro variant '{variant_id}'. Choose one of: int8, fp16, fp32.")

        with self._lock:
            if self._state in ("downloading", "verifying"):
                return self.get_status_unlocked_hint()
            self._state = "downloading"
            self._target_variant = vid
            self._progress = 1
            self._downloaded_bytes = 0
            self._total_bytes = KOKORO_VARIANTS[vid].model_bytes + VOICES_FILE["expected_bytes"]
            self._current_file = "Preparing download..."
            self._error_message = None

        thread = threading.Thread(
            target=self._download_worker,
            args=(vid,),
            daemon=True,
            name="kokoro-model-download",
        )
        thread.start()
        return self.get_status()

    def get_status_unlocked_hint(self) -> dict:
        return {
            "state": self._state,
            "target_variant": self._target_variant,
            "progress": self._progress,
            "current_file": self._current_file,
            "error_message": self._error_message,
        }

    def _download_worker(self, variant_id: str) -> None:
        variant = KOKORO_VARIANTS[variant_id]
        model_dir = self.model_dir
        targets = [
            (VOICES_FILE["filename"], VOICES_FILE["url"], VOICES_FILE["expected_bytes"]),
            (variant.filename, variant.url, variant.model_bytes),
        ]

        # Track cumulative progress across both files
        cumulative_done = 0
        try:
            with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(connect=20.0, read=120.0, write=30.0, pool=20.0)) as client:
                for filename, url, expected_bytes in targets:
                    dest = model_dir / filename
                    part = model_dir / f"{filename}.part"

                    # Reuse valid already-downloaded file (e.g. voices-v1.0.bin when switching variant)
                    if dest.is_file() and dest.stat().st_size == expected_bytes:
                        cumulative_done += expected_bytes
                        with self._lock:
                            self._downloaded_bytes = cumulative_done
                            self._progress = min(98, int((cumulative_done / max(1, self._total_bytes)) * 100))
                        continue

                    with self._lock:
                        self._current_file = f"Downloading {filename}"

                    file_done = 0
                    part.unlink(missing_ok=True)
                    with client.stream("GET", url) as resp:
                        resp.raise_for_status()
                        content_len = int(resp.headers.get("content-length") or expected_bytes)
                        if content_len > 0:
                            # Keep total accurate if server reports exact length
                            expected_size_check = content_len
                        else:
                            expected_size_check = expected_bytes

                        with part.open("wb") as fh:
                            for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                                if not chunk:
                                    continue
                                fh.write(chunk)
                                file_done += len(chunk)
                                total_done = cumulative_done + file_done
                                with self._lock:
                                    self._downloaded_bytes = total_done
                                    self._progress = min(97, int((total_done / max(1, self._total_bytes)) * 100))

                    with self._lock:
                        self._state = "verifying"
                        self._current_file = f"Verifying {filename}"

                    actual_size = part.stat().st_size
                    if expected_size_check > 0 and actual_size != expected_size_check:
                        part.unlink(missing_ok=True)
                        raise RuntimeError(
                            f"Download size mismatch for {filename}: got {actual_size} bytes, expected {expected_size_check}."
                        )

                    part.replace(dest)
                    cumulative_done += actual_size
                    with self._lock:
                        self._state = "downloading"

            # Remove other Kokoro .onnx variants to avoid wasting disk on small boards like Pi 5
            for other_id, other_var in KOKORO_VARIANTS.items():
                if other_id != variant_id:
                    (model_dir / other_var.filename).unlink(missing_ok=True)

            with self._lock:
                self._state = "ready"
                self._progress = 100
                self._current_file = ""
                self._error_message = None

            self._notify_change()
        except Exception as exc:
            # Clean up partial files so retry starts fresh
            for part_file in model_dir.glob("*.part"):
                part_file.unlink(missing_ok=True)
            with self._lock:
                self._state = "error"
                self._error_message = str(exc)
                self._current_file = ""

    def remove_models(self) -> dict:
        with self._lock:
            if self._state in ("downloading", "verifying"):
                raise RuntimeError("Cannot remove models while a download is in progress.")
        model_dir = self.model_dir
        for f in model_dir.iterdir():
            if f.is_file() and (f.name.endswith(".onnx") or f.name.endswith(".bin") or f.name.endswith(".part")):
                f.unlink(missing_ok=True)
        with self._lock:
            self._state = "idle"
            self._progress = 0
            self._downloaded_bytes = 0
            self._total_bytes = 0
            self._current_file = ""
            self._target_variant = None
            self._error_message = None
        self._notify_change()
        return self.get_status()


_manager: KokoroModelManager | None = None


def get_kokoro_manager() -> KokoroModelManager:
    global _manager
    if _manager is None:
        _manager = KokoroModelManager()
    return _manager
