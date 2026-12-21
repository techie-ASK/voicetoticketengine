# Installation

Use Python 3.12 and Node.js 24 LTS on x86-64 Windows or Linux. Use `scripts/setup.ps1` from PowerShell or `sh scripts/setup.sh` from Linux, or install from the same locks manually.

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
npm.cmd --prefix frontend ci
```

On Linux, use `.venv/bin/python` and `npm`. Use `backend/requirements.txt` for the runtime Python packages. Start `python -m backend` from the root with the selected virtual environment, and start `npm --prefix frontend run dev` in a second terminal. Visit [the local workspace](http://127.0.0.1:5173). Standalone API health and the OpenAPI document are on [port 8000](http://127.0.0.1:8000/health/ready).

Settings read process environment variables and the optional root `.env` file. Copy [the example](../.env.example) to start. Connector credentials must be exported into the backend process environment. Keep the configuration and the data directory private. The local API token is optional and should be at least 32 characters if enabled. Enter it under **Settings → Local access**. The app stores the token in that tab’s session storage.

## Model installation and offline use

Set `VTT_MODEL=small` for the default multilingual checkpoint or choose `tiny`, `base`, `medium`, `large-v2` or `large-v3`. Invoke `python -m backend --fetch-model` explicitly while online. The command prints the downloaded snapshot location. The app opens that cached snapshot offline at runtime. A fully local CTranslate2 snapshot can instead be selected with `VTT_MODEL=/absolute/local/model`. Its tokenizer, weights, and configuration must be present. Use your normal software distribution and provenance controls for any custom model.

CPU INT8 is the default. CUDA requires the compatible CUDA/cuDNN runtime for the installed CTranslate2 version. Set `VTT_DEVICE=cuda` and choose a compatible precision such as `float16`. Model size, audio length, language, available memory and worker count affect runtime cost. See [evaluation](MODEL_EVALUATION.md) for observed results. [Faster-Whisper installation](https://github.com/SYSTRAN/faster-whisper#installation)

## Docker Compose

Run `docker compose up --build --wait` and open [port 8080](http://127.0.0.1:8080). The demo works without mounts or model downloads. Audio processing requires a read-only model mount and a Compose override that sets the container’s model path. Use a container-compatible model snapshot, for example:

```yaml
services:
  backend:
    environment:
      VTT_MODEL: /models/whisper
    volumes:
      - ./models/whisper:/models/whisper:ro
```

The stock Compose backend uses an internal network and disables external connectors. For connectors or GPU under Compose, supply an operator-managed configuration and runtime and verify that deployment separately. Use a private instance per user or implement the shared deployment controls in [the security model](SECURITY_MODEL.md).

## Verification commands

```sh
python -m pip check
python -m ruff check backend scripts tests
python -m ruff format --check backend scripts tests
python -m mypy backend scripts
python -m pytest --cov=backend --cov-report=term-missing
python -m pip_audit --no-deps --disable-pip -r backend/requirements-dev.txt
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend audit --audit-level=moderate
```

For browser tests run `npx playwright install chromium` inside `frontend/` and then `npm run e2e`. Activate the Python virtual environment or set `VTT_PYTHON` to its Python executable. Stop existing local dev servers on ports 5173 and 8000 first. The test harness starts its own instances and temporary SQLite directory. Set `VTT_DOC_SCREENSHOTS` to an absolute output directory to reproduce the synthetic workflow screenshots. On Linux, Chromium system packages may require `npx playwright install --with-deps chromium`. The Compose smoke check is `python scripts/smoke.py`, and it creates a synthetic draft in the running Compose instance.
