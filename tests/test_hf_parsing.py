import json

from bot.hf_client import parse_detections

DETS = [
    {"class": "rice", "confidence": 0.88, "area_ratio": 0.62},
    {"class": "chicken_duck", "confidence": 0.74, "area_ratio": 0.38},
]


def test_parse_from_dict():
    assert parse_detections({"detections": DETS}) == DETS


def test_parse_from_json_file_path(tmp_path):
    p = tmp_path / "out.json"
    p.write_text(json.dumps({"detections": DETS}), encoding="utf-8")
    assert parse_detections(str(p)) == DETS


def test_parse_from_json_string():
    assert parse_detections(json.dumps({"detections": DETS})) == DETS


def test_parse_from_bare_list():
    assert parse_detections(DETS) == DETS


def test_parse_malformed_returns_empty():
    assert parse_detections("not json and not a path") == []
    assert parse_detections(None) == []
    assert parse_detections(123) == []


def test_parse_missing_detections_key_returns_empty():
    assert parse_detections({"foo": "bar"}) == []
