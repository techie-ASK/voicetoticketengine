# Progress and resume

## Repository

The public repository is initialized with Apache-2.0 licensing, Python ignore rules, and `main` as the default branch. The implementation is proposed on `feature/v0.1.0`.

## Local release candidate

The candidate includes the FastAPI and SQLite backend, speech workers, React editor, local mock, outbound adapters, Dockerfiles, CI, documentation and examples.

| Check | Observed result |
| --- | --- |
| Python on Windows | Fresh locked virtual environment installed and passed `pip check`, Ruff, mypy, and 20 Pytest tests with 81% backend statement coverage |
| Frontend on Windows | Clean `npm ci`, ESLint, TypeScript, 4 Vitest tests and Vite production build passed |
| Browser workflows | 6 Playwright checks passed in desktop and mobile Chromium via Edge. Tests cover simulated microphone capture, preview, malformed upload, text extraction, accessibility basics, export, confirmation, mock reference and deletion. |
| Speech round trip | MP3 and WebM decoded. A synthetic WAV uploaded through the API, ran offline in Whisper tiny, extracted the VPN and code 809, persisted a draft and removed temporary audio. |
| Real model evaluation | Ran tiny on synthetic English and licensed FLEURS speech, then ran small on two FLEURS clips. Small scored 54.17% Hindi WER and 190.00% Telugu WER on one clip each. |
| Dependencies | Updated yanked PyAV 18.1.0 to 18.1.1 and pydantic-settings to the advisory fix 2.14.2. Final Python and npm audits reported no known vulnerabilities. |
| Deployment and CI | Compose and CI YAML parsed. Docker smoke execution requires a Docker daemon. Hosted check results are available on the pull request. |
| Publication review | Staged source had no common credential-pattern matches and no recordings, model weights, databases or unexpected binaries. The two PNGs are synthetic browser captures. |

See [the model evaluation](MODEL_EVALUATION.md) and [release instructions](RELEASE.md). External connector checks used mocks. Live vendor accounts and a live Ollama service were outside local verification.

## Review and release

1. Review the candidate pull request and its Linux, Windows, and Compose checks.
2. Run the [documented local checks](INSTALLATION.md#verification-commands) when reproducing a platform issue. Use the synthetic demo and local mocks.
3. The [release instructions](RELEASE.md) list the remaining speech evaluation and distribution checks.
