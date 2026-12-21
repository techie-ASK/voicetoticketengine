import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m backend")
    parser.add_argument("--port", default=8000, type=int)
    parser.add_argument(
        "--fetch-model", action="store_true", help="Explicitly download the configured model"
    )
    args = parser.parse_args()
    if args.fetch_model:
        from .config import Settings
        from .speech import model_directory

        print(f"Local model ready at {model_directory(Settings(), fetch=True)}")
        return
    uvicorn.run(
        "backend.main:app",
        host="127.0.0.1",
        port=args.port,
        access_log=False,
        proxy_headers=False,
        limit_concurrency=40,
        timeout_keep_alive=5,
    )


if __name__ == "__main__":
    main()
