import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> None:
    import uvicorn

    from backend.config import Settings
    from backend.main import create_app

    with tempfile.TemporaryDirectory(prefix="vtt-e2e-") as data:
        app = create_app(
            Settings(
                _env_file=None,
                data_dir=Path(data),
                api_token=None,
                external_enabled=False,
                ollama_model=None,
                schema_file=None,
                integrations_file=None,
            )
        )
        uvicorn.run(
            app,
            host="127.0.0.1",
            port=int(os.environ.get("VTT_E2E_API_PORT", "8000")),
            access_log=False,
            proxy_headers=False,
        )


if __name__ == "__main__":
    main()
