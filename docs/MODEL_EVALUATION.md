# Model evaluation

The standard suite uses a mocked recognizer for Telugu, Hindi, English, auto-detection and code-switching. Those cases verify routing, source and translation retention, and evidence handling. They provide functional coverage for the language paths.

## Offline real-model run

The SYSTRAN multilingual **tiny** snapshot `d90ca5fe260221311c53c58e660288d3deb8d356` was downloaded explicitly and then run offline on Windows AMD64, CPU INT8, 4 logical CPUs, and 7.91 GiB RAM. Each measured clip ran in a fresh subprocess. The small default model and GPU execution have separate performance characteristics. [SYSTRAN tiny model card](https://huggingface.co/Systran/faster-whisper-tiny)

| Sample | Clips | WER | CER | Exact labeled fields | Missing-field recall | Mean latency | Peak sampled RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Synthetic English help-desk phrases | 2 | 20.0% | 13.11% | 8/8 | 6/6 | 17.265 s | 304.21 MiB |

Two local Windows text-to-speech voices generated a VPN report (7.74 s) and email report (5.26 s). The VPN application and numeric error code were extracted. The model transcribed “syncing” as “sinking” in the email report. Number rendering contributes to the reported error rates because the reference writes spoken number words. The exact-field score covers only the labeled fields in these two clips. Human translation adequacy for this sample is unrated.

### Licensed multilingual clips

The tiny-model follow-up used CC BY 4.0 test audio from Google FLEURS revision `70bb2e84b976b7e960aa89f1c648e09c59f894dd`. For each language, I took the first two archive entries with distinct sentence IDs and a matching English test reference. The IDs were `en_us-1904`, `en_us-1675`, `hi_in-1766`, `hi_in-1784`, `te_in-1912`, and `te_in-1908`. [Google FLEURS dataset](https://huggingface.co/datasets/google/fleurs)

| Language | Scored / attempted | WER | CER | Mean latency | Peak sampled RSS |
| --- | ---: | ---: | ---: | ---: | ---: |
| English | 2/2 | 15.00% | 4.14% | 27.620 s | 304.71 MiB |
| Hindi | 2/2 | 100.00% | 103.17% | 66.678 s | 341.15 MiB |
| Telugu | 1/2 | 100.00% | 100.00% | 61.719 s | 354.96 MiB |

The second Telugu clip returned `no_speech`. None of the five scored clips had an exact normalized English match, and none had a human adequacy rating. These clips contain general-domain speech. The 15/15 exact ticket labels were three expected nulls per scored clip, so the result measures missing-field behavior. Tiny showed poor Hindi and Telugu recognition on this subset.

### Default small checkpoint

I ran the default `small` snapshot `536b0662742c02347bc0e980a01041f333bce120` offline with CPU INT8 on the same machine and one of the earlier clips per language. Both produced a draft. Neither had an exact normalized English match. Human adequacy is unrated.

| FLEURS clip | WER | CER | Latency | Peak sampled RSS |
| --- | ---: | ---: | ---: | ---: |
| Hindi · `hi_in-1766` | 54.17% | 23.66% | 40.985 s | 714.55 MiB |
| Telugu · `te_in-1912` | 190.00% | 99.10% | 192.586 s | 1,081.88 MiB |

The Telugu clip had 38 word edits against 20 reference words. Insertions can raise WER above 100%. The six expected ticket labels were all null and were all preserved. These runs exercise the offline translation path, but the observed accuracy is insufficient to qualify the default checkpoint for Hindi or Telugu help-desk use. Measure larger compatible checkpoints and representative consented reports before making quality claims. Real within-sentence code-switching remains unmeasured.

### Medium on three synthetic help-desk clips

The same Hindi, Telugu, and English/Hindi synthetic clips were run offline on Windows with Whisper medium and CPU INT8. Each row covers one clip. Bounded decoding uses one greedy attempt per window with a duration-based token cap and a repetition constraint. Select it with `VTT_SPEECH_PROFILE=bounded`. Standard is the default because bounded decoding increased WER on both clips that completed under both profiles.

| Clip | Standard → bounded time | Standard → bounded WER | Exact ticket fields |
| --- | ---: | ---: | ---: |
| Hindi | 209.9 → 166.9 s | 71.43% → 92.86% | 1/3 → 1/3 |
| Telugu | 600 s timeout → 118.9 s | Unscored → 100% | Unscored → 1/3 |
| Code-switched | 205.7 → 187.7 s | 64.71% → 82.35% | 1/3 → 2/3 |

On the bounded Telugu run, audio decoding took 0.17 s, model loading 28.8 s, transcription 45.6 s, and translation 37.7 s. Its English output was unrelated to the reference. The code-switched run recovered error code 809, and all three application names were missed in the end-to-end run. The revised extractor passes targeted tests with faithful reference text, but it cannot recover names that neither speech pass recognized. Representative, consented help-desk recordings are still required to assess release quality.

## Run a local evaluation

1. Record permission or licensing for each clip. Store audio and manifests in a private local folder outside the tracked tree.
2. Use [the manifest example](../examples/evaluation.example.json) to create references for original text, English meaning, and exact ticket fields. Explicitly mark unknown expected fields as null.
3. Install a translation-capable model with `python -m backend --fetch-model` or set `VTT_MODEL` to an installed model directory. Set `HF_HUB_OFFLINE=1` to test the offline run.
4. Run `python scripts/evaluate.py /path/to/private/manifest.json`. Add `--include-hypotheses` for local inspection. The default summary omits source text and hypotheses.

The script computes aggregate word and character error rates using edit distance after Unicode NFKC, case folding and punctuation normalization. CER excludes whitespace. Ticket scores use exact match over specified values, and missing-field recall uses the expected nulls. Translation exact match is a string check. For semantic adequacy, ask bilingual reviewers to rate each candidate. Use 0 for unrelated or unusable, 1 for a few retained facts, 2 for partial meaning, 3 for most facts with a minor error, and 4 for full meaning including identifiers, negation and impact. Supply the reviewed IDs and integer scores with `--human-ratings`.

Measurement includes subprocess startup, audio decode, model load, speech processing and extraction. RSS samples include parent and worker memory, can miss short spikes, and do not measure GPU allocations. Use separate strata for languages, accents, noisy input, short utterances and within-sentence language switches. Code-switching and non-English help-desk extraction need broader validation.

## Model and runtime licensing

SYSTRAN model cards list the tiny and small converted checkpoints as MIT. The project’s Apache-2.0 license covers application source. Check the actual checkpoint and converter terms when choosing different weights, and check the license of any optional local LLM. Distribution instructions keep model weights separate. Whisper’s multilingual translation task requires a compatible checkpoint. The Turbo variant targets transcription. [SYSTRAN small model card](https://huggingface.co/Systran/faster-whisper-small) · [Whisper model guidance](https://github.com/openai/whisper#available-models-and-languages)
