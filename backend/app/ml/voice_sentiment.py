"""Voice and speech sentiment analysis combining acoustic prosody and financial NLP.

Extracts vocal features (pitch variation, volume dynamics, speech rate, pause ratio,
vocal jitter, and spectral brightness) to assess executive confidence, stress,
valence, and arousal, with optional multimodal fusion with FinBERT text sentiment.
"""

from __future__ import annotations

import io
import math
import logging
from typing import Any
import wave

import numpy as np

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _read_wav_pcm(audio_bytes: bytes) -> tuple[np.ndarray, int]:
    """Parse raw WAV bytes into a normalized mono float32 numpy array and sample rate."""
    try:
        with io.BytesIO(audio_bytes) as bio:
            with wave.open(bio, "rb") as wf:
                sample_rate = wf.getframerate()
                num_channels = wf.getnchannels()
                sample_width = wf.getsampwidth()
                num_frames = wf.getnframes()
                raw_frames = wf.readframes(num_frames)

                if sample_width == 1:
                    # 8-bit unsigned PCM
                    data = np.frombuffer(raw_frames, dtype=np.uint8).astype(np.float32)
                    data = (data - 128.0) / 128.0
                elif sample_width == 2:
                    # 16-bit signed PCM
                    data = np.frombuffer(raw_frames, dtype=np.int16).astype(np.float32) / 32768.0
                elif sample_width == 4:
                    # 32-bit signed PCM or float
                    try:
                        data = np.frombuffer(raw_frames, dtype=np.float32)
                    except Exception:
                        data = np.frombuffer(raw_frames, dtype=np.int32).astype(np.float32) / 2147483648.0
                else:
                    data = np.frombuffer(raw_frames, dtype=np.int16).astype(np.float32) / 32768.0

                if num_channels > 1:
                    data = data.reshape(-1, num_channels).mean(axis=1)

                return data, sample_rate
    except Exception as exc:
        logger.warning("Could not read WAV file with wave module (%s); attempting raw PCM decode", exc)
        # Fallback: assume 16kHz 16-bit PCM
        if len(audio_bytes) % 2 == 0:
            data = np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        else:
            data = np.frombuffer(audio_bytes[:len(audio_bytes) - 1], dtype=np.int16).astype(np.float32) / 32768.0
        return data, 16000


def extract_acoustic_features(signal: np.ndarray, sample_rate: int) -> dict[str, float]:
    """Extract prosodic and acoustic features from mono audio signal."""
    if len(signal) == 0:
        return {
            "duration": 0.0,
            "rms_energy": 0.0,
            "energy_variance": 0.0,
            "pitch_mean": 0.0,
            "pitch_std": 0.0,
            "zero_crossing_rate": 0.0,
            "pause_ratio": 0.0,
            "spectral_centroid": 0.0,
            "tempo_speaking_rate": 0.0,
        }

    duration = float(len(signal)) / float(max(1, sample_rate))

    # Frame-based energy analysis (frame size = 25ms, hop = 10ms)
    frame_len = int(sample_rate * 0.025)
    hop_len = int(sample_rate * 0.010)
    if frame_len <= 0 or len(signal) < frame_len:
        frame_len = max(1, len(signal))
        hop_len = max(1, len(signal) // 2)

    frames = [
        signal[i: i + frame_len]
        for i in range(0, len(signal) - frame_len + 1, max(1, hop_len))
    ]
    if not frames:
        frames = [signal]

    frame_energies = np.array([np.sqrt(np.mean(f ** 2) + 1e-12) for f in frames])
    rms_energy = float(np.mean(frame_energies))
    energy_variance = float(np.var(frame_energies))

    # Pause ratio (frames with energy below 12% of peak)
    max_energy = float(np.max(frame_energies)) if len(frame_energies) > 0 else 1.0
    silence_threshold = max(0.005, max_energy * 0.12)
    silent_frames = np.sum(frame_energies < silence_threshold)
    pause_ratio = float(silent_frames) / float(max(1, len(frame_energies)))

    # Zero Crossing Rate
    zcr = np.mean(np.abs(np.diff(np.sign(signal + 1e-12)))) / 2.0

    # Fundamental Frequency (Pitch) estimation via normalized autocorrelation on active frames
    pitch_values = []
    min_lag = int(sample_rate / 350.0)  # max pitch ~ 350 Hz
    max_lag = int(sample_rate / 65.0)   # min pitch ~ 65 Hz
    active_frames = [f for f, e in zip(frames, frame_energies) if e >= silence_threshold]

    # Sample up to 100 active frames for pitch
    step = max(1, len(active_frames) // 100)
    for frame in active_frames[::step]:
        if len(frame) < max_lag * 2:
            continue
        corr = np.correlate(frame, frame, mode="full")
        corr = corr[len(corr) // 2:]
        if max_lag < len(corr):
            peak_lag = min_lag + np.argmax(corr[min_lag:max_lag])
            if peak_lag > 0 and corr[peak_lag] > 0.3 * corr[0]:
                pitch_hz = sample_rate / float(peak_lag)
                pitch_values.append(pitch_hz)

    pitch_mean = float(np.mean(pitch_values)) if pitch_values else 140.0
    pitch_std = float(np.std(pitch_values)) if pitch_values else 15.0

    # Approximate spectral centroid
    fft_vals = np.abs(np.fft.rfft(signal[:min(len(signal), sample_rate * 4)]))
    freqs = np.fft.rfftfreq(min(len(signal), sample_rate * 4), 1.0 / sample_rate)
    sum_fft = np.sum(fft_vals)
    spectral_centroid = float(np.sum(freqs * fft_vals) / max(1e-6, sum_fft))

    # Speaking rate proxy (energy peaks per second)
    peak_count = np.sum((frame_energies[1:-1] > frame_energies[:-2]) & (frame_energies[1:-1] > frame_energies[2:]))
    speaking_rate = float(peak_count) / max(0.1, duration)

    return {
        "duration": round(duration, 2),
        "rms_energy": round(rms_energy, 4),
        "energy_variance": round(energy_variance, 6),
        "pitch_mean": round(pitch_mean, 1),
        "pitch_std": round(pitch_std, 1),
        "zero_crossing_rate": round(float(zcr), 4),
        "pause_ratio": round(pause_ratio, 3),
        "spectral_centroid": round(spectral_centroid, 1),
        "tempo_speaking_rate": round(speaking_rate, 2),
    }


def compute_vocal_tone_metrics(features: dict[str, float]) -> dict[str, Any]:
    """Convert acoustic features into financial vocal tone indices:

    - Confidence: High energy, controlled pitch variability, low hesitation/pauses.
    - Stress: High pitch variability/frequency, erratic energy, elevated pauses.
    - Valence: Positive/optimistic vocal affect vs defensive/pessimistic.
    - Arousal: Energetic vs sluggish delivery.
    """
    pause = features.get("pause_ratio", 0.25)
    pitch_std = features.get("pitch_std", 15.0)
    rms = features.get("rms_energy", 0.05)
    pitch_mean = features.get("pitch_mean", 140.0)

    # Confidence calculation:
    # High confidence = strong vocal projection (rms), steady rhythm (moderate pitch_std), low hesitation
    pause_penalty = max(0.0, min(1.0, (pause - 0.15) * 2.5))
    jitter_penalty = max(0.0, min(1.0, abs(pitch_std - 18.0) / 35.0))
    raw_confidence = 0.85 - (0.45 * pause_penalty) - (0.25 * jitter_penalty) + min(0.2, rms * 2.0)
    confidence = max(0.05, min(0.98, raw_confidence))

    # Stress calculation:
    # Higher pauses + high pitch variability + elevated pitch
    pitch_elevation = max(0.0, min(1.0, (pitch_mean - 130.0) / 100.0))
    raw_stress = (0.45 * pause_penalty) + (0.35 * jitter_penalty) + (0.20 * pitch_elevation)
    stress = max(0.02, min(0.95, raw_stress))

    # Valence (-1.0 to +1.0)
    # Confident and low-stress speech maps to positive affect
    valence = (confidence * 1.5) - (stress * 1.3) - 0.1
    valence = max(-1.0, min(1.0, valence))

    # Arousal (0.0 to 1.0)
    energy_norm = min(1.0, rms * 8.0)
    speaking_norm = min(1.0, features.get("tempo_speaking_rate", 3.0) / 6.0)
    arousal = max(0.05, min(0.98, (energy_norm * 0.5) + (speaking_norm * 0.5)))

    # Classification Label
    if valence > 0.20 and confidence >= 0.60:
        label = "optimistic_confident"
        tone = "positive"
    elif valence < -0.15 or stress >= 0.65:
        label = "cautious_stressed"
        tone = "negative"
    else:
        label = "measured_neutral"
        tone = "neutral"

    return {
        "confidence_score": round(confidence, 3),
        "stress_score": round(stress, 3),
        "valence": round(valence, 3),
        "arousal": round(arousal, 3),
        "tone_label": label,
        "sentiment": tone,
        "acoustic_features": features,
    }


def fuse_multimodal_sentiment(
    vocal_metrics: dict[str, Any],
    text_sentiment: dict[str, Any] | None = None,
    alpha: float = 0.55,
) -> dict[str, Any]:
    """Fuse textual sentiment (FinBERT) with vocal tone to detect tone divergence or alignment."""
    vocal_val = vocal_metrics.get("valence", 0.0)
    confidence = vocal_metrics.get("confidence_score", 0.5)
    stress = vocal_metrics.get("stress_score", 0.3)

    if text_sentiment and "scores" in text_sentiment:
        pos = text_sentiment["scores"].get("positive", 0.0)
        neg = text_sentiment["scores"].get("negative", 0.0)
        neu = text_sentiment["scores"].get("neutral", 0.0)
        text_val = float(pos - neg)
        text_label = text_sentiment.get("label", "neutral")
    else:
        text_val = vocal_val
        text_label = vocal_metrics.get("sentiment", "neutral")

    # Weighted composite score (-1.0 to 1.0)
    composite_val = (alpha * text_val) + ((1.0 - alpha) * (vocal_val * (0.5 + 0.5 * confidence)))
    composite_val = max(-1.0, min(1.0, composite_val))

    # Detect Tone Mismatch / Executive Hesitation
    # Classic case: Optimistic text ("We anticipate record revenue") but vocal tone exhibits high stress/hesitation
    mismatch = False
    mismatch_type = None
    mismatch_warning = None

    if text_val > 0.35 and (vocal_val < -0.10 or stress > 0.60):
        mismatch = True
        mismatch_type = "hedging_or_defensive_tone"
        mismatch_warning = (
            "Tone Mismatch Warning: Statement wording is optimistic, but vocal acoustic delivery "
            "exhibits elevated stress and hesitation pauses."
        )
    elif text_val < -0.30 and vocal_val > 0.25 and confidence > 0.70:
        mismatch = True
        mismatch_type = "composed_understatement"
        mismatch_warning = (
            "Divergence Note: Statement wording is conservative/headwind-focused, but executive vocal delivery "
            "maintains high confidence and composure."
        )

    if composite_val > 0.15:
        overall_sentiment = "positive"
    elif composite_val < -0.15:
        overall_sentiment = "negative"
    else:
        overall_sentiment = "neutral"

    return {
        "overall_sentiment": overall_sentiment,
        "multimodal_score": round(composite_val, 3),
        "text_sentiment": text_sentiment or {"label": text_label, "score": abs(text_val)},
        "vocal_tone": {
            "confidence_score": confidence,
            "stress_score": stress,
            "valence": vocal_val,
            "arousal": vocal_metrics.get("arousal", 0.5),
            "label": vocal_metrics.get("tone_label", "measured_neutral"),
        },
        "tone_mismatch": mismatch,
        "mismatch_type": mismatch_type,
        "mismatch_warning": mismatch_warning,
    }


def extract_acoustic_timeline(
    signal: np.ndarray,
    sample_rate: int,
    chunk_seconds: float = 2.0,
) -> list[dict[str, Any]]:
    """Split audio into fixed windows and score prosody across time."""
    if len(signal) == 0 or sample_rate <= 0:
        return []
    chunk_len = max(int(sample_rate * chunk_seconds), sample_rate)
    timeline: list[dict[str, Any]] = []
    for idx, start_sample in enumerate(range(0, len(signal), chunk_len)):
        chunk = signal[start_sample : start_sample + chunk_len]
        if len(chunk) < int(sample_rate * 0.25) and idx > 0:
            break
        feats = extract_acoustic_features(chunk, sample_rate)
        tone = compute_vocal_tone_metrics(feats)
        start_sec = round(start_sample / float(sample_rate), 2)
        end_sec = round((start_sample + len(chunk)) / float(sample_rate), 2)
        timeline.append({
            "start": start_sec,
            "end": end_sec,
            "confidence": tone["confidence_score"],
            "stress": tone["stress_score"],
            "valence": tone["valence"],
            "sentiment": tone["sentiment"],
            "tone": tone["tone_label"],
            "energy": feats["rms_energy"],
        })
    return timeline


def analyze_audio_segment(
    audio_bytes: bytes,
    transcript_text: str | None = None,
) -> dict[str, Any]:
    """Complete end-to-end analysis of an audio clip."""
    signal, sample_rate = _read_wav_pcm(audio_bytes)
    features = extract_acoustic_features(signal, sample_rate)
    vocal_metrics = compute_vocal_tone_metrics(features)
    timeline = extract_acoustic_timeline(signal, sample_rate, chunk_seconds=2.0)

    text_sentiment = None
    if transcript_text and transcript_text.strip():
        try:
            from app.ml.finbert import classify_sentiment
            text_sentiment = classify_sentiment(transcript_text.strip())
        except Exception as exc:
            logger.info("FinBERT text sentiment unavailable for audio transcript: %s", exc)

    fusion = fuse_multimodal_sentiment(
        vocal_metrics=vocal_metrics,
        text_sentiment=text_sentiment,
        alpha=get_settings().voice_fusion_alpha,
    )
    return {
        **fusion,
        "acoustic_features": features,
        "timeline": timeline,
    }
