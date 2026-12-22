#!/usr/bin/env python3
"""Dependency-free structural checks for the checked-in FCP JSON Schema."""

import json
from pathlib import Path


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def main():
    schema_path = Path(__file__).resolve().parents[1] / "integration/protocol/fcp-v0-request.schema.json"
    with schema_path.open("r", encoding="utf-8") as schema_file:
        schema = json.load(schema_file, object_pairs_hook=reject_duplicate_keys)

    assert schema.get("$schema") == "https://json-schema.org/draft/2020-12/schema"
    assert schema.get("type") == "object"
    assert schema.get("additionalProperties") is False
    assert schema.get("required") == ["protocolVersion", "requestId", "sequence", "command"]
    assert schema["properties"]["protocolVersion"]["const"] == 0
    assert schema["properties"]["sequence"]["minimum"] == 1

    variants = schema["properties"]["command"]["oneOf"]
    command_names = {
        variant["properties"]["type"]["const"]
        for variant in variants
    }
    expected = {
        "RequestSceneSnapshot",
        "SelectObject",
        "SetObjectTransform",
        "Undo",
        "Redo",
        "SaveProject",
        "OpenProject",
    }
    assert command_names == expected, f"command mismatch: {command_names ^ expected}"
    assert len(variants) == len(expected), "duplicate command variants detected"

    vector = schema["$defs"]["vector3"]
    assert vector["type"] == "array"
    assert vector["minItems"] == vector["maxItems"] == 3
    assert len(vector["prefixItems"]) == 3
    assert all(item["type"] == "number" for item in vector["prefixItems"])

    lock_path = schema_path.parents[1] / "upstream/blender-android.lock.json"
    with lock_path.open("r", encoding="utf-8") as lock_file:
        lock = json.load(lock_file, object_pairs_hook=reject_duplicate_keys)

    runtime = lock["runtime"]
    android = lock["android"]
    packaging = lock["packaging"]
    assert len(runtime["commit"]) == 40
    assert all(char in "0123456789abcdef" for char in runtime["commit"])
    assert runtime["status"] == "candidate-not-device-certified"
    assert android["abi"] == "arm64-v8a"
    assert android["minApi"] == 31
    assert android["ndk"] == "30.0.14904198-beta1"
    assert android["featureProfile"] == "lite"
    assert packaging["canonicalPackagingUsesGradle"] is False
    assert packaging["gradleNdkVersionObserved"] != android["ndk"]

    print(
        f"FCP v0 schema OK: {len(command_names)} command variants; "
        f"runtime lock pinned at {runtime['commit'][:12]}"
    )


if __name__ == "__main__":
    main()
