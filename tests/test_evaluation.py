import json
from unittest.mock import MagicMock, patch

import generator
from PIL import Image
import quality
import demo
from eval import run


def test_offline_fixtures_and_risks(monkeypatch):
    report = run.evaluate()
    assert len(report["cases"]) == 50
    assert report["risk_passed"] == report["risk_count"] == 30
    assert report["plans"].get("reference_text", 0) + report["plans"]["valid"] == 50
    assert report["validated_steps"] >= 250
    assert report["plans"]["valid"] >= 10
    assert "failed" not in report["plans"]
    assert report["frames"] == report["passed"] >= 50
    for name in demo.QUESTS:
        assert run.inspect_quest(name)["status"] == "valid"


def test_local_reviewer_transport(monkeypatch):
    monkeypatch.setenv("VISION_MODEL", "test")
    response = json.dumps({"choices": [{"message": {"content": "review"}}]}).encode()
    with patch.object(quality, "build_opener") as op:
        request = op.return_value.open
        request.return_value.__enter__.return_value.read.return_value = response
        assert quality.review(Image.new("RGB", (16, 16)), "Подними руку") == "review"
        assert request.call_args.args[0].host.split(":")[0] == "127.0.0.1"
        assert request.call_args.kwargs["timeout"] == 6


def test_fixed_provider_payloads(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-only")
    monkeypatch.setenv("HF_TOKEN", "test-only")
    with patch("urllib.request.urlopen") as transport:
        response = json.dumps({"choices": [{"message": {"content": "plan"}}]}).encode()
        transport.return_value.__enter__.return_value.read.return_value = response
        assert generator._chat_groq([], False) == "plan"
        req = transport.call_args.args[0]
        assert req.host == "api.groq.com"
        assert json.loads(req.data)["response_format"]["type"] == "json_object"
    with patch("huggingface_hub.InferenceClient") as hf:
        item = MagicMock()
        item.message.content = "backup"
        hf.return_value.chat_completion.return_value.choices = [item]
        assert generator._chat_api([], True) == "backup"
