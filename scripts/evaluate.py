import argparse
import asyncio
import json
import platform
import sys
import time
import unicodedata
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def edit_distance(reference, predicted):
    row = list(range(len(predicted) + 1))
    for index, left in enumerate(reference, start=1):
        next_row = [index]
        for column, right in enumerate(predicted, start=1):
            next_row.append(
                min(row[column] + 1, next_row[-1] + 1, row[column - 1] + (left != right))
            )
        row = next_row
    return row[-1]


def normalized(text: str) -> str:
    return " ".join(
        "".join(
            " " if unicodedata.category(char)[0] == "P" else char
            for char in unicodedata.normalize("NFKC", text).casefold()
        ).split()
    )


def process_memory() -> int:
    current = psutil.Process()
    result = 0
    for process in [current, *current.children(recursive=True)]:
        try:
            result += process.memory_info().rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return result


async def measure(
    case: dict[str, Any], folder: Path, settings, schema, include_text: bool
) -> dict[str, Any]:
    from backend.domain import Problem
    from backend.jobs import process_input
    from backend.worker import run_worker

    recording = (folder / case["audio"]).resolve(strict=True)
    started = time.perf_counter()
    task = asyncio.create_task(
        run_worker(
            process_input,
            (recording, case["language"], settings, schema),
            settings.process_seconds,
        )
    )
    peak = 0
    while not task.done():
        peak = max(peak, process_memory())
        await asyncio.sleep(0.05)
    result: dict[str, Any] = {
        "id": case["id"],
        "language": case["language"],
        "latency_s": round(time.perf_counter() - started, 3),
        "peak_rss_mib": round(peak / 2**20, 2),
    }
    try:
        source, ticket, _ = await task
    except Problem as error:
        return {**result, "error": error.code}
    original, translation = (normalized(case[key]) for key in ("original", "english"))
    predicted = normalized(source["original"])
    words = original.split()
    chars = original.replace(" ", "")
    expected = case["expected"]
    missing = [field for field, value in expected.items() if value is None]
    comparison = {
        **result,
        "audio_seconds": source["duration"],
        "speech_timings_s": source.get("speech_timings_s", {}),
        "word_errors": edit_distance(words, predicted.split()),
        "reference_words": len(words),
        "character_errors": edit_distance(chars, predicted.replace(" ", "")),
        "reference_chars": len(chars),
        "translation_exact": translation == normalized(source["english"]),
        "fields_correct": sum(ticket[key] == value for key, value in expected.items()),
        "fields_expected": len(expected),
        "missing_correct": sum(ticket[key] is None for key in missing),
        "missing_expected": len(missing),
    }
    if include_text:
        comparison["hypothesis"] = {
            "original": source["original"],
            "english": source["english"],
            "ticket": ticket,
        }
    return comparison


def aggregate(cases: list[dict[str, Any]], rating: dict[str, Any]) -> dict[str, Any]:
    valid = [case for case in cases if "error" not in case]
    adequacy = [rating[case["id"]] for case in valid if case["id"] in rating]

    def rate(numerator: str, denominator: str) -> float | None:
        count = sum(case[denominator] for case in valid)
        return round(sum(case[numerator] for case in valid) / count, 4) if count else None

    return {
        "total": len(cases),
        "failed": len(cases) - len(valid),
        "wer": rate("word_errors", "reference_words"),
        "cer": rate("character_errors", "reference_chars"),
        "exact_fields": rate("fields_correct", "fields_expected"),
        "missing_recall": rate("missing_correct", "missing_expected"),
        "mean_human_adequacy_0_to_4": mean(adequacy) if adequacy else None,
        "rated_count": len(adequacy),
        "mean_latency_s": round(mean(row["latency_s"] for row in valid), 3) if valid else None,
        "max_sampled_rss_mib": max((row["peak_rss_mib"] for row in valid), default=None),
    }


async def main() -> int:
    from backend.config import FIELDS, Settings

    parser = argparse.ArgumentParser(description="Measure local speech and ticket extraction")
    parser.add_argument("manifest", type=Path)
    parser.add_argument(
        "--human-ratings", type=Path, help="Local JSON object mapping IDs to adequacy scores 0–4"
    )
    parser.add_argument(
        "--include-hypotheses", action="store_true", help="Include private output in stdout"
    )
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if not isinstance(manifest, list) or not manifest:
        parser.error("Manifest must contain at least one recording")
    ids = set()
    for row in manifest:
        if (
            not all(
                isinstance(row.get(key), str) and row[key].strip()
                for key in ("id", "permission", "audio", "original", "english")
            )
            or row["id"] in ids
            or row.get("language") not in ("te", "hi", "en", "mixed", "auto")
            or not isinstance(row.get("expected"), dict)
            or not row["expected"]
            or set(row["expected"]) - set(FIELDS)
        ):
            parser.error(
                "Each unique case needs references, recording permission, language, and ticket fields"
            )
        ids.add(row["id"])
    ratings = (
        json.loads(args.human_ratings.read_text(encoding="utf-8")) if args.human_ratings else {}
    )
    if not isinstance(ratings, dict) or any(
        key not in ids or type(score) is not int or not 0 <= score <= 4
        for key, score in ratings.items()
    ):
        parser.error("Use manifest IDs and integer human ratings from 0 through 4")
    settings = Settings()
    schema = settings.ticket_schema()
    results = []
    languages = defaultdict(list)
    for case in manifest:
        result = await measure(
            case, args.manifest.parent, settings, schema, args.include_hypotheses
        )
        results.append(result)
        languages[case["language"]].append(result)
        print(f"Processed {len(results)}/{len(manifest)} clips.", file=sys.stderr, flush=True)
    print(
        json.dumps(
            {
                "model": Path(settings.model).name,
                "device": settings.device,
                "compute_type": settings.compute_type,
                "speech_profile": settings.speech_profile,
                "platform": platform.system(),
                "architecture": platform.machine(),
                "logical_cpus": psutil.cpu_count(),
                "memory_gib": round(psutil.virtual_memory().total / 2**30, 2),
                "overall": aggregate(results, ratings),
                "by_language": {key: aggregate(value, ratings) for key, value in languages.items()},
                "cases": results,
            },
            indent=2,
        )
    )
    return int(any("error" in result for result in results))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
