import json
from pathlib import Path

from src.pipeline import resolve_input

ROOT = Path(__file__).parent.parent


def _json(path):
    return json.loads((ROOT / path).read_text())


def test_actor_json_references_existing_files():
    actor = _json(".actor/actor.json")
    assert actor["actorSpecification"] == 1
    assert actor["name"] == "trademark-intelligence"
    for key in ("input", "output", "readme", "dockerfile"):
        assert (ROOT / ".actor" / actor[key]).resolve().exists(), key
    for storage in actor["storages"].values():
        assert (ROOT / ".actor" / storage).resolve().exists()


def test_input_schema_matches_resolver_keys():
    schema = _json(".actor/input_schema.json")
    props = schema["properties"]
    assert schema["schemaVersion"] == 1
    assert set(props) == set(resolve_input({"searchTerms": ["X"]}))
    for name, prop in props.items():
        assert prop.get("title") and prop.get("description"), name
        assert prop.get("type") in ("string", "integer", "boolean", "array"), name
    # every default must be accepted by resolve_input
    defaults = {k: v["default"] for k, v in props.items() if "default" in v}
    defaults["searchTerms"] = ["NIKE"]
    assert resolve_input(defaults)["offices"] == ["USPTO"]


def test_dataset_schema_views_are_consistent():
    schema = _json(".actor/dataset_schema.json")
    fields = schema["fields"]["properties"]
    assert schema["actorSpecification"] == 1
    for view_name, view in schema["views"].items():
        listed = view["transformation"]["fields"]
        for f in listed:
            assert f in fields, f"{view_name}: {f} missing from fields"
        for f in view["display"]["properties"]:
            assert f in listed, f"{view_name}: display field {f} not in transformation"
        assert view["display"]["component"] == "table"


def test_output_and_kv_schema():
    out = _json(".actor/output_schema.json")
    assert out["actorOutputSchemaVersion"] == 1
    assert "trademarks" in out["properties"]
    kv = _json(".actor/key_value_store_schema.json")
    assert kv["actorKeyValueStoreSchemaVersion"] == 1
    assert kv["collections"]["summary"]["key"] == "RUN_SUMMARY"
    assert kv["collections"]["watchState"]["key"] == "trademark-watch-state"


def test_sample_input_is_valid():
    inp = resolve_input(_json("sample_input.json"))
    assert inp["searchTerms"] == ["NIKE", "OPENAI"]
    assert inp["offices"] == ["USPTO"]
