# Architecture

```mermaid
flowchart LR
    A[Browser audio or text] --> B[Loopback FastAPI]
    B --> C[Bounded subprocess]
    C --> D[PyAV decode and local Whisper]
    D --> E[Original and English text]
    C --> E
    E --> F[Ticket schema and extraction]
    F --> G[(SQLite drafts)]
    G --> H[Human review and exact payload]
    H --> I[(SQLite submission record)]
    I --> J[Mock or configured HTTPS adapter]
```

The Vite development server and Compose proxy expose a same-origin API. Native launch binds FastAPI to IPv4 loopback. Compose exposes one loopback port and leaves the backend reachable only from the frontend container. The health endpoints distinguish process liveness from SQLite readiness. The OpenAPI document is available at `/openapi.json`.

File bytes are streamed into an app-generated path. PyAV validates the container, audio stream, codec, sample rate, channel count and decoded duration. A spawned worker runs voice activity detection and the selected multilingual Faster-Whisper model. It produces a source transcript and an English translation. The worker deadline includes model startup and ends the process on cancellation. A process per job trades startup latency for predictable cleanup and isolation from native decoding failures.

Extraction accepts explicit labels and a few conservative text patterns. It retains evidence with inferred fields. Optional Ollama output can supply unknown fields when its proposed text appears verbatim in the transcript and passes validation. None of the extraction paths can select a destination or invoke a connector.

SQLite owns the draft version, expiring preview, and submission state. A dedicated instance lock enforces one API process per data directory. Saving a changed draft invalidates an older confirmation. A request claims the submission in SQLite before contacting a provider. A disconnected browser can reload the draft to see the status. Pending records found on startup become uncertain.

Browser preferences stay on the device. All editable ticket text is rendered as text. Connector configuration belongs to the backend operator. The service does not require a cloud account to transcribe, extract, edit, export, or submit to the mock.
