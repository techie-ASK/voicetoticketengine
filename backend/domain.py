import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .config import FIELDS, Schema

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=12000)]
Language = Literal["auto", "te", "hi", "en", "mixed"]


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    summary: Short | None = None
    description: Long | None = None
    category: Short | None = None
    subcategory: Short | None = None
    application: Short | None = None
    environment: Short | None = None
    affected_asset: Short | None = None
    error_message: Annotated[str, StringConstraints(max_length=2000)] | None = None
    impact: Short | None = None
    urgency: Short | None = None
    priority: Short | None = None


class DraftEdit(BaseModel, extra="forbid"):
    version: int = Field(ge=1)
    ticket: Ticket


class SpokenText(BaseModel, extra="forbid"):
    original: Long
    english: Long
    language: Language = "auto"


class Problem(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.code = code
        self.message = message


LABELS = {
    "summary": "What is a short title for this issue?",
    "description": "What happened?",
    "category": "Which category fits this issue?",
    "subcategory": "Which subcategory fits this issue?",
    "application": "Which application is affected?",
    "environment": "Which environment is affected?",
    "affected_asset": "Which device or asset is affected?",
    "error_message": "What did the error message say?",
    "impact": "What is the impact?",
    "urgency": "How urgent is this issue?",
}
DEMO = SpokenText(
    original=(
        "VPN connect అవ్వడం లేదు, error 809 आ रहा है. "
        "Production లో remote access blocked for the support team."
    ),
    english=(
        "The VPN is failing with error 809. Remote access is blocked for the support team.\n"
        "Application: VPN\nEnvironment: Production\nCategory: Network\nError message: 809"
    ),
    language="mixed",
)


def normalize(ticket: Ticket, schema: Schema) -> Ticket:
    values = {k: v or None for k, v in ticket.model_dump().items()}
    for key, options in schema.options.items():
        if values[key] and values[key] not in options:
            raise Problem(
                422, "invalid_ticket", f"Choose an allowed value for {key.replace('_', ' ')}."
            )
    impact, urgency = values["impact"], values["urgency"]
    values["priority"] = (
        schema.priority_rules.get(f"{impact}/{urgency}") if impact and urgency else None
    )
    return Ticket.model_validate(values)


def clarifications(ticket: Ticket, schema: Schema) -> dict[str, str]:
    return {key: LABELS[key] for key in schema.required if not getattr(ticket, key)}


def extract(english: str, schema: Schema) -> tuple[Ticket, dict[str, dict[str, str]]]:
    values: dict[str, str] = {}
    evidence: dict[str, dict[str, str]] = {}
    labels = {key.replace("_", " "): key for key in FIELDS[:-1]}
    for line in english.splitlines():
        label, separator, payload = line.strip().partition(":")
        key = labels.get(label.lower())
        value = payload.strip()
        if not separator or not key or key in values or not value:
            continue
        options = schema.options.get(key)
        if options:
            matched = next(
                (choice for choice in options if choice.casefold() == value.casefold()), ""
            )
            if not matched:
                continue
            value = matched
        max_length = 12000 if key == "description" else 2000 if key == "error_message" else 255
        if len(value) <= max_length:
            values[key] = value
            evidence[key] = {"quote": payload.strip(), "source": "explicit"}
    explicit_patterns = {
        "application": r"\b(?:application|app) (?:is )?(?:called|named) ([\w][\w ._/-]{0,60}?)(?=[.!?\n,;]|$)",
        "affected_asset": r"\b(?:asset ID|device ID) (?:is |was )?([A-Z0-9][\w.-]{1,60})",
        "error_message": r"\berror(?: code)?(?: is| was)? ([A-Z]{0,12}[-_]?\d{2,12})(?![\w-])",
    }
    for key, pattern in explicit_patterns.items():
        if key in values or key in schema.options:
            continue
        matches = {match.group(1).strip() for match in re.finditer(pattern, english, re.IGNORECASE)}
        if len(matches) == 1:
            value = matches.pop()
            values[key] = value
            evidence[key] = {"quote": value, "source": "pattern_match"}
    if english.strip():
        sentence = re.split(r"(?<=[.!?])\s|\n", english.strip(), maxsplit=1)[0][:255]
        for key, value in {"summary": sentence, "description": english.strip()[:12000]}.items():
            if key not in values:
                values[key] = value
                evidence[key] = {"quote": value, "source": "verbatim"}
    return normalize(Ticket.model_validate(values), schema), evidence
