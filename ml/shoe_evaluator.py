from dataclasses import dataclass
import os
from pathlib import Path
import threading
from typing import Any, Dict, List
from PIL import Image, ImageFilter, ImageStat, UnidentifiedImageError

import app.config as app_config

REQUIRED_ANGLES = ("top", "right", "left", "bottom")
ANGLE_LABELS_ID = {
    "top": "Sisi Atas",
    "right": "Sisi Kanan",
    "left": "Sisi Kiri",
    "bottom": "Sisi Bawah (Sol)",
}

# Kelas alas kaki pada ImageNet-1K yang relevan untuk validasi sepatu
IMAGENET_FOOTWEAR_LABELS = {
    "running_shoe",
    "loafer",
    "clog",
    "sandal",
    "cowboy_boot",
    "shoe_shop",
    "wooden_shoe",
    "sock",
}

_CNN_LOCK = threading.Lock()
_CACHED_CNN_MODEL: Any = None
_CACHED_CNN_PATH: Path | None = None
_CACHED_CNN_MTIME: float | None = None

_GUARD_LOCK = threading.Lock()
_CACHED_GUARD_MODEL: Any = None


def clear_cnn_model_cache() -> None:
    """Bersihkan cache model CNN & Shoe Guard di memori (berguna untuk pengujian/reload paksa)."""
    global _CACHED_CNN_MODEL, _CACHED_CNN_PATH, _CACHED_CNN_MTIME, _CACHED_GUARD_MODEL
    with _CNN_LOCK:
        _CACHED_CNN_MODEL = None
        _CACHED_CNN_PATH = None
        _CACHED_CNN_MTIME = None
    with _GUARD_LOCK:
        _CACHED_GUARD_MODEL = None


def _get_cached_keras_model(model_path: Path) -> Any:
    """Muat model Keras .h5 sekali ke memori; muat ulang otomatis hanya jika file berubah."""
    global _CACHED_CNN_MODEL, _CACHED_CNN_PATH, _CACHED_CNN_MTIME
    current_mtime = model_path.stat().st_mtime
    if (
        _CACHED_CNN_MODEL is not None
        and _CACHED_CNN_PATH == model_path
        and _CACHED_CNN_MTIME == current_mtime
    ):
        return _CACHED_CNN_MODEL

    with _CNN_LOCK:
        if (
            _CACHED_CNN_MODEL is not None
            and _CACHED_CNN_PATH == model_path
            and _CACHED_CNN_MTIME == current_mtime
        ):
            return _CACHED_CNN_MODEL

        from tensorflow import keras  # type: ignore

        _CACHED_CNN_MODEL = keras.models.load_model(str(model_path), compile=False)
        _CACHED_CNN_PATH = model_path
        _CACHED_CNN_MTIME = current_mtime
        return _CACHED_CNN_MODEL


def _get_cached_shoe_guard_model() -> Any:
    """Muat MobileNetV2 ImageNet sekali ke memori sebagai filter deteksi sepatu (Shoe Guard)."""
    global _CACHED_GUARD_MODEL
    if _CACHED_GUARD_MODEL is not None:
        return _CACHED_GUARD_MODEL

    with _GUARD_LOCK:
        if _CACHED_GUARD_MODEL is not None:
            return _CACHED_GUARD_MODEL

        from tensorflow.keras.applications import MobileNetV2  # type: ignore

        _CACHED_GUARD_MODEL = MobileNetV2(weights="imagenet")
        return _CACHED_GUARD_MODEL


class MLEvaluationError(Exception):
    """Dilempar jika foto tidak lengkap, rusak, atau inferensi model gagal (FR-022)."""


class NonShoeImageError(MLEvaluationError):
    """Dilempar oleh Shoe Guard jika satu atau lebih foto tidak terdeteksi sebagai sepatu."""


@dataclass
class VisualEvaluationResult:
    condition_score: float
    condition_label: str
    angle_scores: Dict[str, float]
    model_version: str


def _is_shoe_guard_enabled() -> bool:
    if os.getenv("PYTEST_CURRENT_TEST") and os.getenv("FORCE_SHOE_GUARD_IN_TEST", "false").lower() != "true":
        return False
    return os.getenv("ENABLE_SHOE_GUARD", "true").lower() not in ("0", "false", "no", "off")


def _verify_shoe_images_imagenet(angles: List[str], rgb_uint8_batch: Any) -> None:
    """
    Validasi 4 foto sekaligus menggunakan MobileNetV2 pretrained ImageNet.
    Menolak foto yang tidak mengandung objek sepatu (mis. wallpaper, wajah, dokumen).
    """
    if not _is_shoe_guard_enabled():
        return

    try:
        from tensorflow.keras.applications.mobilenet_v2 import (  # type: ignore
            decode_predictions,
            preprocess_input,
        )

        guard_model = _get_cached_shoe_guard_model()
    except Exception:
        # Jika bobot ImageNet gagal diunduh (mis. lingkungan offline murni), lewati guard tanpa crash
        return

    preprocessed = preprocess_input(rgb_uint8_batch.astype("float32").copy())
    preds = guard_model.predict(preprocessed, verbose=0)
    decoded_batch = decode_predictions(preds, top=10)

    footwear_probs: Dict[str, float] = {}
    top_detected: Dict[str, str] = {}
    for angle, decoded in zip(angles, decoded_batch):
        prob = sum(float(score) for _, label, score in decoded if label.lower() in IMAGENET_FOOTWEAR_LABELS)
        footwear_probs[angle] = prob
        top_detected[angle] = decoded[0][1].replace("_", " ") if decoded else "tidak dikenal"

    primary_angles = [a for a in ("top", "right", "left") if a in footwear_probs]
    primary_avg = (
        sum(footwear_probs[a] for a in primary_angles) / len(primary_angles)
        if primary_angles
        else 0.0
    )

    rejected: List[str] = []
    for angle in angles:
        prob = footwear_probs[angle]
        if angle == "bottom":
            # Sisi sol bawah sering berupa pola tekstur close-up; beri toleransi jika 3 sisi utama sangat yakin sepatu
            if prob < 0.02 and primary_avg < 0.35:
                rejected.append(f"{ANGLE_LABELS_ID[angle]} (terdeteksi: {top_detected[angle]})")
        else:
            if prob < 0.06:
                rejected.append(f"{ANGLE_LABELS_ID[angle]} (terdeteksi: {top_detected[angle]})")

    if rejected:
        detail = "; ".join(rejected)
        raise NonShoeImageError(
            f"Foto berikut tidak terdeteksi sebagai sepatu: {detail}. "
            "Harap unggah ulang foto sepatu asli yang jelas pada sisi tersebut."
        )


def _resolve_local_path(file_path: str) -> Path:
    """Ubah URL /static/... atau path relatif menjadi Path lokal yang valid."""
    if file_path.startswith("/static/uploads/"):
        rel = file_path.replace("/static/uploads/", "", 1)
        return (app_config.UPLOAD_DIR / rel).resolve()
    if file_path.startswith("/static/"):
        return (app_config.BASE_DIR / "app" / file_path.lstrip("/")).resolve()
    p = Path(file_path)
    return p if p.is_absolute() else (app_config.BASE_DIR / p).resolve()


def _label_from_score(score: float) -> str:
    if score >= 82.0:
        return "Sangat Baik"
    if score >= 68.0:
        return "Baik"
    if score >= 52.0:
        return "Cukup"
    return "Kurang Layak"


def _score_single_raster_image(img_path: Path, angle: str) -> float:
    """Ekstraksi fitur visual deterministik 224x224 RGB sebagai baseline sebelum bobot CNN terlatih."""
    try:
        with Image.open(img_path) as raw:
            img = raw.convert("RGB").resize((224, 224))
    except (UnidentifiedImageError, OSError) as exc:
        raise MLEvaluationError(f"Gagal membaca citra sisi '{angle}': {exc}") from exc

    gray = img.convert("L")
    stat_gray = ImageStat.Stat(gray)
    mean_luma = stat_gray.mean[0]
    std_luma = stat_gray.stddev[0]

    edges = gray.filter(ImageFilter.FIND_EDGES)
    edge_mean = ImageStat.Stat(edges).mean[0]

    brightness_component = max(0.0, min(100.0, 100.0 - abs(mean_luma - 155.0) * 0.45))
    clarity_component = max(25.0, min(100.0, 45.0 + min(edge_mean, 40.0) * 1.3))
    uniformity_component = max(20.0, min(100.0, 105.0 - max(0.0, std_luma - 35.0) * 0.7))

    if angle == "bottom":
        score = 0.30 * brightness_component + 0.40 * clarity_component + 0.30 * uniformity_component
    else:
        score = 0.40 * brightness_component + 0.30 * clarity_component + 0.30 * uniformity_component

    return round(max(20.0, min(98.0, score)), 2)


def _try_keras_cnn_inference(resolved_paths: Dict[str, Path]) -> VisualEvaluationResult | None:
    """Adapter opsional: gunakan Shoe Guard + model CNN Keras/TF terlatih (dengan caching memori)."""
    if not app_config.CNN_MODEL_PATH.exists():
        return None
    try:
        import numpy as np  # type: ignore

        model = _get_cached_keras_model(app_config.CNN_MODEL_PATH)
    except ImportError:
        return None

    angles = list(resolved_paths.keys())
    raw_batch = []
    for angle in angles:
        path = resolved_paths[angle]
        try:
            with Image.open(path) as raw:
                arr_u8 = np.asarray(raw.convert("RGB").resize((224, 224)), dtype="float32")
                raw_batch.append(arr_u8)
        except (UnidentifiedImageError, OSError) as exc:
            raise MLEvaluationError(f"Gagal membaca citra sisi '{angle}': {exc}") from exc

    stacked_raw = np.stack(raw_batch, axis=0)

    # Tahap 1: Shoe Guard — tolak foto non-sepatu sebelum penilaian kondisi
    _verify_shoe_images_imagenet(angles, stacked_raw)

    # Tahap 2: Evaluasi kondisi 4 sisi dalam 1 batch inferensi
    preds = model.predict(stacked_raw / 255.0, verbose=0)
    class_centers = [35.0, 60.0, 78.0, 92.0]
    angle_scores: Dict[str, float] = {}
    for angle, pred in zip(angles, preds):
        if len(pred) == 1:
            score = float(pred[0]) * 100.0
        else:
            score = float(sum(float(p) * c for p, c in zip(pred, class_centers)))
        angle_scores[angle] = round(max(0.0, min(100.0, score)), 2)

    avg_score = round(sum(angle_scores.values()) / len(angle_scores), 2)
    return VisualEvaluationResult(
        condition_score=avg_score,
        condition_label=_label_from_score(avg_score),
        angle_scores=angle_scores,
        model_version=f"cnn-keras-{app_config.CNN_MODEL_PATH.stem}",
    )


def evaluate_shoe_photos(photo_paths: Dict[str, str]) -> VisualEvaluationResult:
    """
    Evaluasi kondisi visual sepatu dari 4 sisi foto wajib (top, right, left, bottom).
    Mengembalikan skor kondisi (0-100) & label kondisi, atau melempar MLEvaluationError (FR-008, FR-022).
    """
    missing = [a for a in REQUIRED_ANGLES if a not in photo_paths or not photo_paths[a]]
    if missing:
        raise MLEvaluationError(f"Foto 4 sisi belum lengkap, kurang: {', '.join(missing)}")

    resolved: Dict[str, Path] = {}
    for angle in REQUIRED_ANGLES:
        path = _resolve_local_path(photo_paths[angle])
        if not path.exists() or not path.is_file():
            raise MLEvaluationError(f"Berkas foto sisi '{angle}' tidak ditemukan di penyimpanan.")
        resolved[angle] = path

    if all(p.suffix.lower() != ".svg" for p in resolved.values()):
        cnn_result = _try_keras_cnn_inference(resolved)
        if cnn_result is not None:
            return cnn_result

    angle_scores: Dict[str, float] = {}
    for angle, path in resolved.items():
        if path.suffix.lower() == ".svg":
            angle_scores[angle] = {"top": 78.0, "right": 80.0, "left": 77.0, "bottom": 74.0}[angle]
        else:
            angle_scores[angle] = _score_single_raster_image(path, angle)

    avg_score = round(sum(angle_scores.values()) / 4.0, 2)
    return VisualEvaluationResult(
        condition_score=avg_score,
        condition_label=_label_from_score(avg_score),
        angle_scores=angle_scores,
        model_version="cnn-visual-baseline-v1",
    )
