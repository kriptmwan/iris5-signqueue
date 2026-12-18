"""SignQueue core: ASL transcript -> intent -> queue ticket.

Real transcription uses the official Sign-Speak v1 API:
  POST https://api.sign-speak.com/v1/sign/translations
  Authorization: Bearer <key>, JSON {model: iris.5.glance,
  input: {data: base64 video, mime_type}, hint, response_format: json}
  then poll GET /v1/sign/translations/{id} until completed.
Docs: https://docs.sign-speak.com/api-reference/sign/translate-a-sign-language-video-to-text
The API key is read server-side from SIGNSPEAK_API_KEY and never sent to
the browser. Without a key the app runs in clearly-labelled mock mode.
"""
from __future__ import annotations

import base64
import json
import math
import os
import re
import urllib.error
import time
import urllib.request
from dataclasses import dataclass, field

CATEGORIES = {
    "license": ("LIC", "Counter 3 - Licences & permits",
                ["license", "licence", "renew", "driver", "driving", "permit", "id card", "passport"]),
    "payment": ("PAY", "Counter 1 - Payments",
                ["pay", "payment", "bill", "fee", "fine", "tax", "invoice"]),
    "appointment": ("APT", "Counter 2 - Appointments",
                    ["appointment", "schedule", "book", "meeting", "doctor", "clinic"]),
    "document": ("DOC", "Counter 4 - Documents",
                 ["document", "certificate", "copy", "form", "letter", "record"]),
    "complaint": ("CMP", "Counter 5 - Help desk",
                  ["complaint", "problem", "broken", "wrong", "lost", "stolen", "help"]),
}
GENERAL = ("GEN", "Information desk")
URGENT_WORDS = ["urgent", "emergency", "today", "now", "deadline", "expired"]


@dataclass
class Intent:
    category: str
    counter: str
    priority: str
    matched: list = field(default_factory=list)


def classify(transcript: str) -> Intent:
    text = " " + re.sub(r"[^a-z0-9 ]", " ", transcript.lower()) + " "
    best, best_hits = None, []
    for cat, (_p, _c, keywords) in CATEGORIES.items():
        hits = [k for k in keywords if f" {k} " in text or f" {k}s " in text]
        if len(hits) > len(best_hits):
            best, best_hits = cat, hits
    priority = "urgent" if any(f" {w} " in text for w in URGENT_WORDS) else "normal"
    if best is None:
        return Intent("general", GENERAL[1], priority, [])
    return Intent(best, CATEGORIES[best][1], priority, best_hits)


@dataclass
class Ticket:
    number: str
    transcript: str
    intent: Intent
    status: str = "waiting"
    mode: str = "mock"

    def officer_summary(self) -> str:
        return (f"[{self.number}] {self.intent.category.upper()} "
                f"({self.intent.priority}) -> {self.intent.counter}: "
                f'"{self.transcript.strip()}"')

    def user_display(self) -> str:
        return (f"Your number: {self.number}\n"
                f"Please go to: {self.intent.counter}\n"
                f"We understood: {self.transcript.strip()}")


class Queue:
    def __init__(self):
        self.tickets: list[Ticket] = []
        self._counters: dict[str, int] = {}

    def issue(self, transcript: str, mode: str = "mock") -> Ticket:
        if not transcript or not transcript.strip():
            raise ValueError("empty transcript")
        intent = classify(transcript)
        prefix = CATEGORIES.get(intent.category, GENERAL)[0]
        self._counters[prefix] = self._counters.get(prefix, 0) + 1
        ticket = Ticket(f"{prefix}-{self._counters[prefix]:03d}",
                        transcript.strip(), intent, mode=mode)
        if intent.priority == "urgent":
            idx = next((i for i, t in enumerate(self.tickets)
                        if t.status == "waiting" and t.intent.priority != "urgent"),
                       len(self.tickets))
            self.tickets.insert(idx, ticket)
        else:
            self.tickets.append(ticket)
        return ticket

    def call_next(self) -> Ticket | None:
        for t in self.tickets:
            if t.status == "waiting":
                t.status = "called"
                return t
        return None

    def waiting(self) -> list[Ticket]:
        return [t for t in self.tickets if t.status == "waiting"]


class MockTranscriber:
    """Clearly-labelled stand-in so judges can try the flow with no key."""
    mode = "mock"

    def transcribe(self, simulated_text: str) -> dict:
        if not simulated_text or not simulated_text.strip():
            raise ValueError("empty input")
        return {"text": simulated_text.strip(), "mode": self.mode, "confidence": None}


def _extract_prediction(data) -> tuple[str, float | None]:
    """Pull English text + confidence out of documented response shapes."""
    texts, confs = [], []

    def walk(node):
        if isinstance(node, dict):
            for key in ("prediction", "text", "transcript", "english"):
                val = node.get(key)
                if isinstance(val, str) and val.strip():
                    texts.append(val.strip())
                elif isinstance(val, list):
                    for item in val:
                        walk(item)
            conf = node.get("confidence")
            if isinstance(conf, (int, float)):
                confs.append(float(conf))
            for val in node.values():
                if isinstance(val, (dict, list)):
                    walk(val)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    # de-duplicate while keeping order; nested walks can repeat a string
    seen, uniq = set(), []
    for t in texts:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    confidence = None
    if confs:
        c = confs[0]
        confidence = math.exp(c) if c <= 0 else min(c, 1.0)  # docs: log-e
    return " ".join(uniq).strip(), confidence


class SignSpeakTranscriber:
    """Sign-Speak IRIS 5 via official v1 POST /v1/sign/translations."""
    mode = "signspeak-iris5"
    DEFAULT_ENDPOINT = "https://api.sign-speak.com/v1/sign/translations"
    HINT = ("Public service queue kiosk. The signer states one request, "
            "for example renewing a driver license, paying a bill, "
            "booking an appointment, or asking for a document.")

    def __init__(self, api_key: str | None = None, model: str | None = None,
                 endpoint: str | None = None, timeout: float = 180.0,
                 poll_interval: float = 2.0):
        self.api_key = api_key or os.environ.get("SIGNSPEAK_API_KEY") \
            or os.environ.get("SIGN_SPEAK_API_KEY")
        self.model = model or os.environ.get("SIGNSPEAK_MODEL", "iris.5.glance")
        self.endpoint = endpoint or os.environ.get(
            "SIGNSPEAK_ENDPOINT", self.DEFAULT_ENDPOINT)
        self.timeout = timeout
        self.poll_interval = poll_interval

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def build_payload(self, video_bytes: bytes, mime_type: str = "video/webm") -> dict:
        if not video_bytes:
            raise ValueError("empty video")
        return {
            "model": self.model,
            "input": {"data": base64.b64encode(video_bytes).decode("ascii"),
                      "mime_type": mime_type},
            "hint": self.HINT,
            "response_format": "json",
        }

    def _request(self, method: str, url: str, payload: dict | None = None) -> dict:
        body = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(
            url, data=body, method=method,
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            raise RuntimeError(f"Sign-Speak API HTTP {e.code}: {detail}") from e

    def transcribe_bytes(self, video_bytes: bytes, mime_type: str = "video/webm") -> dict:
        if not self.api_key:
            raise RuntimeError("SIGNSPEAK_API_KEY not set on the server")
        data = self._request("POST", self.endpoint,
                             self.build_payload(video_bytes, mime_type))
        deadline = time.monotonic() + self.timeout
        while data.get("status") in ("queued", "in_progress"):
            tid = data.get("id")
            if not tid:
                raise RuntimeError(f"Sign-Speak queued without id: {str(data)[:300]}")
            if time.monotonic() >= deadline:
                raise RuntimeError("Sign-Speak translation timed out while polling")
            time.sleep(self.poll_interval)
            data = self._request("GET", f"{self.endpoint}/{tid}")
        if data.get("status") in ("failed", "canceled"):
            raise RuntimeError(f"Sign-Speak translation {data['status']}: {str(data.get('error'))[:300]}")
        text = (data.get("text") or "").strip()
        if not text:
            text, _ = _extract_prediction(data)
        if not text:
            raise RuntimeError(f"Sign-Speak returned no prediction: {str(data)[:300]}")
        return {"text": text, "mode": self.mode,
                "model": data.get("model") or self.model,
                "confidence": data.get("confidence")}

    def transcribe(self, video_path: str) -> dict:
        mime = "video/mp4" if video_path.lower().endswith(".mp4") else "video/webm"
        with open(video_path, "rb") as fh:
            return self.transcribe_bytes(fh.read(), mime)
