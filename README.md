# VoiceToTicketEngine

**Speak. Translate. Resolve.**

Turn Telugu, Hindi, English, and mixed-language voice reports into editable English support tickets. A help desk can review a spoken incident, confirm which application or asset is affected, and approve the exact payload before submitting it. Speech processing runs locally. The synthetic demo needs no model, API key, or paid service.

## Quick start

Use Python 3.12 and Node.js 24. Run these from the repository root.

| Step | Windows PowerShell | Linux |
| --- | --- | --- |
| Install | `.\scripts\setup.ps1` | `sh scripts/setup.sh` |
| Backend | `.venv/Scripts/python.exe -m backend` | `.venv/bin/python -m backend` |
| Frontend in a second terminal | `npm.cmd --prefix frontend run dev` | `npm --prefix frontend run dev` |

Open [the local workspace](http://127.0.0.1:5173). Select **Try sample ticket**, review the original and English text, and select **Review payload** to submit to the local mock. A successful mock submission returns a `MOCK-…` reference. For audio, explicitly install a multilingual model with your virtual environment’s `python -m backend --fetch-model`.

The following [example ticket](examples/ticket.json) leaves unknown fields empty.

```json
{
  "summary": "The VPN is failing with error 809.",
  "description": "Remote access is blocked for the support team.",
  "application": "VPN",
  "environment": "Production",
  "error_message": "809",
  "impact": null,
  "urgency": null,
  "priority": null
}
```

See [installation and Docker](docs/INSTALLATION.md), [architecture](docs/ARCHITECTURE.md), [connectors](docs/INTEGRATIONS.md), [model evaluation](docs/MODEL_EVALUATION.md), and [privacy and deployment boundaries](docs/SECURITY_MODEL.md). The backend serves an [OpenAPI document](http://127.0.0.1:8000/openapi.json).

![Workspace showing recording controls and the ticket workflow](docs/screenshots/workspace.png)

[View the reviewed synthetic ticket and mock receipt](docs/screenshots/review.png).

## Project status

This is a single-user release candidate. Review uncertain transcriptions, especially short utterances, background noise and code-switching. [Progress](docs/PROGRESS.md) records observed checks, results, and remaining release work. See [contributing](CONTRIBUTING.md) and the [roadmap](docs/ROADMAP.md) for ways to participate.

Source is licensed under [Apache-2.0](LICENSE). Optional speech and LLM weights retain their own licenses.
