# VoiceToTicketEngine

Run Python commands from the repository root and npm scripts from `frontend/`. See [progress and resume instructions](docs/PROGRESS.md).

Keep the default application local and offline. Demo, tests and CI use synthetic inputs and local mocks. Treat audio, transcripts and remote responses as untrusted. Capture exact outbound payloads for review before sending. Never include credentials, customer data, audio fixtures or model weights in Git. Run targeted checks during changes and the documented regression suite before a release.
