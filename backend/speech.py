from pathlib import Path
from time import perf_counter
from typing import Any

import av
import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.utils import download_model

from .config import Settings
from .domain import Language, Problem

RATE = 16000
CODECS = {"opus", "vorbis", "mp3", "mp3float", "aac", "flac"}


def audio_format(path: Path) -> str:
    with path.open("rb") as file:
        header = file.read(12)
    if header[:4] in (b"RIFF", b"RF64", b"RIFX") and header[8:12] == b"WAVE":
        return "wav"
    if (
        header.startswith(b"ID3")
        or len(header) >= 2
        and header[0] == 255
        and header[1] & 0xE0 == 0xE0
    ):
        return "mp3"
    if header.startswith(b"OggS"):
        return "ogg"
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return "matroska"
    if header[4:8] == b"ftyp":
        return "mov"
    raise Problem(415, "invalid_audio", "The file could not be decoded as supported audio.")


def decode(path: Path, max_seconds: int) -> np.ndarray:
    blocks = []
    samples = 0
    try:
        media_format = audio_format(path)
        # An explicit demuxer and a file object prevent automatic probing of playlist formats.
        with (
            path.open("rb") as audio_file,
            av.open(
                audio_file,
                mode="r",
                format=media_format,
                options={"protocol_whitelist": "file", "enable_drefs": "0"},
            ) as source,
        ):
            if len(source.streams.audio) != 1 or source.streams.video:
                raise Problem(
                    415, "audio_stream", "This file must have one audio stream and no video."
                )
            stream = source.streams.audio[0]
            codec = stream.codec_context.name
            if codec not in CODECS and not codec.startswith("pcm_"):
                raise Problem(415, "audio_codec", "The audio codec is unsupported.")
            if (
                not 8000 <= stream.codec_context.sample_rate <= 192000
                or not 1 <= stream.channels <= 8
            ):
                raise Problem(
                    415, "audio_stream", "The sample rate or channel count is unsupported."
                )
            resampler = av.AudioResampler(format="fltp", layout="mono", rate=RATE)
            for frame in source.decode(stream):
                for converted in resampler.resample(frame):
                    samples += converted.samples
                    if samples > max_seconds * RATE:
                        raise Problem(
                            413, "audio_duration", "The audio exceeds the duration limit."
                        )
                    blocks.append(converted.to_ndarray().ravel())
            for converted in resampler.resample(None):
                samples += converted.samples
                if samples > max_seconds * RATE:
                    raise Problem(413, "audio_duration", "The audio exceeds the duration limit.")
                blocks.append(converted.to_ndarray().ravel())
    except (ValueError, OSError, av.FFmpegError) as error:
        raise Problem(
            415, "invalid_audio", "The file could not be decoded as supported audio."
        ) from error
    if samples < RATE // 4:
        raise Problem(422, "short_audio", "Record at least a quarter second of audio.")
    audio = np.concatenate(blocks)
    if not np.isfinite(audio).all():
        raise Problem(422, "invalid_audio_samples", "This recording contains invalid samples.")
    if float(np.max(np.abs(audio))) < 0.001:
        raise Problem(422, "no_speech", "The recording is silent or too quiet.")
    return audio


def model_directory(settings: Settings, *, fetch: bool = False) -> Path:
    local = Path(settings.model)
    if not local.is_dir():
        local = Path(download_model(settings.model, local_files_only=not fetch))
    if not all((local / name).is_file() for name in ("config.json", "model.bin", "tokenizer.json")):
        raise RuntimeError("A complete CTranslate2 snapshot with a local tokenizer is required")
    if local.name.lower().endswith(".en") or "turbo" in local.name.lower():
        raise RuntimeError("Use a multilingual translation-capable Whisper model")
    return local


def recognize(path: Path, language: Language, settings: Settings) -> dict[str, Any]:
    started = perf_counter()
    audio = decode(path, settings.max_audio_seconds)
    decoded_at = perf_counter()
    try:
        model = WhisperModel(
            str(model_directory(settings)),
            device=settings.device,
            compute_type=settings.compute_type,
            local_files_only=True,
            cpu_threads=4,
            num_workers=1,
        )
        if not model.model.is_multilingual:
            raise ValueError("The selected Whisper model is English-only")
    except Exception as error:
        raise Problem(
            503,
            "model_unavailable",
            "Install a compatible local Whisper model and check the device settings.",
        ) from error
    loaded_at = perf_counter()
    # Bound decoder work for short clips while leaving room for multilingual tokens.
    token_budget = min(320, max(64, round(len(audio) / RATE * 12) + 16))
    mixed = language in ("auto", "mixed")
    decode_options: dict[str, Any] = dict(
        language=None if mixed else language,
        vad_filter=True,
        multilingual=mixed,
        condition_on_previous_text=False,
    )
    if settings.device == "cpu" and settings.speech_profile == "bounded":
        decode_options.update(
            beam_size=1,
            temperature=0.0,
            max_new_tokens=token_budget,
            no_repeat_ngram_size=5,
        )
    original, info = model.transcribe(audio, task="transcribe", **decode_options)
    segments = [segment for segment in original if segment.text.strip()]
    if not segments:
        raise Problem(422, "no_speech", "No intelligible speech was recognized.")
    source_text = " ".join(part.text.strip() for part in segments)[:12000]
    transcribed_at = perf_counter()
    translated_segments = []
    if language == "en":
        english = source_text
    else:
        translated, _ = model.transcribe(audio, task="translate", **decode_options)
        translated_segments = list(translated)
        english = " ".join(part.text.strip() for part in translated_segments)[:12000]
    translated_at = perf_counter()
    if not english:
        raise Problem(422, "no_translation", "No English translation was produced.")
    warnings = []
    if language in ("auto", "mixed") and info.language_probability < 0.7:
        warnings.append("Language detection was uncertain. Review both transcripts.")
    if any(
        part.avg_logprob < -0.8 or part.no_speech_prob > 0.5
        for part in (*segments, *translated_segments)
    ):
        warnings.append("Some speech was uncertain. Check names, identifiers and error codes.")
    if language == "mixed":
        warnings.append("Language switches can be missed. Review both transcripts.")
    return {
        "original": source_text,
        "english": english,
        "language": info.language,
        "requested_language": language,
        "warnings": warnings,
        "kind": "audio",
        "duration": round(len(audio) / RATE, 2),
        "speech_timings_s": {
            "decode": round(decoded_at - started, 3),
            "model_load": round(loaded_at - decoded_at, 3),
            "transcribe": round(transcribed_at - loaded_at, 3),
            "translate": round(translated_at - transcribed_at, 3),
        },
    }
