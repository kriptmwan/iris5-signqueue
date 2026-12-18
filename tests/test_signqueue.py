import base64
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from signqueue import (MockTranscriber, Queue, SignSpeakTranscriber,
                       _extract_prediction, classify)


def test_intent_categories():
    assert classify("renew my driver license").category == "license"
    assert classify("pay the bill please").category == "payment"
    assert classify("book a doctor appointment").category == "appointment"
    assert classify("hello there").category == "general"


def test_urgent_priority_and_queue_jump():
    q = Queue()
    q.issue("pay the bill")
    urgent = q.issue("urgent, lost passport document today")
    assert urgent.intent.priority == "urgent"
    assert q.call_next().number == urgent.number


def test_ticket_numbers_and_display():
    q = Queue()
    a = q.issue("renew license")
    b = q.issue("renew my permit")
    assert a.number == "LIC-001" and b.number == "LIC-002"
    assert "LIC-001" in a.user_display()
    assert "Counter 3" in a.officer_summary()


def test_mock_and_real_adapter_guards():
    assert MockTranscriber().transcribe(" hi ")["mode"] == "mock"
    try:
        Queue().issue("   ")
        raise AssertionError("empty transcript accepted")
    except ValueError:
        pass
    adapter = SignSpeakTranscriber(api_key="")
    adapter.api_key = None
    assert not adapter.configured
    try:
        adapter.transcribe_bytes(b"video")
        raise AssertionError("missing key accepted")
    except RuntimeError:
        pass


def test_real_payload_matches_documented_api():
    adapter = SignSpeakTranscriber(api_key="test-key-not-real")
    payload = adapter.build_payload(b"fake-video-bytes")
    assert payload["input"]["data"] == base64.b64encode(b"fake-video-bytes").decode()
    assert payload["input"]["mime_type"] == "video/webm"
    assert payload["response_format"] == "json"
    assert payload["model"] == "iris.5.glance"
    assert adapter.endpoint == "https://api.sign-speak.com/v1/sign/translations"


def test_prediction_extraction_shapes():
    text, conf = _extract_prediction(
        {"prediction": [{"prediction": "I need to renew my license",
                         "confidence": -0.2231}]})
    assert text == "I need to renew my license"
    assert conf is not None and 0.79 < conf < 0.81  # exp(-0.2231) ~= 0.80
    text2, _ = _extract_prediction({"prediction": "pay the bill"})
    assert text2 == "pay the bill"


def test_v1_polling_bearer_flow():
    adapter = SignSpeakTranscriber(api_key="test-key-not-real", poll_interval=0)
    calls = []
    def fake(method, url, payload=None):
        calls.append((method, url))
        if method == "POST":
            return {"status": "queued", "id": "slrtx_123"}
        return {"status": "completed", "text": "pay the bill",
                "confidence": 0.9, "model": "iris.5.glance"}
    adapter._request = fake
    out = adapter.transcribe_bytes(b"fake-video-bytes")
    assert out["text"] == "pay the bill" and out["confidence"] == 0.9
    assert calls[1] == ("GET", "https://api.sign-speak.com/v1/sign/translations/slrtx_123")


if __name__ == "__main__":
    tests = [(k, f) for k, f in sorted(globals().items())
             if k.startswith("test_")]
    for name, fn in tests:
        fn()
        print("PASS", name)
    print(f"{len(tests)}/{len(tests)} PASS")
