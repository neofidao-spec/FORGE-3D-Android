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

    request_id = schema["properties"]["requestId"]
    assert request_id["minLength"] == request_id["maxLength"] == 36
    assert request_id["format"] == "uuid"
    assert "pattern" in request_id
    assert schema["properties"]["sequence"]["maximum"] == 9223372036854775807

    vector = schema["$defs"]["vector3"]
    assert vector["type"] == "object"
    assert vector["additionalProperties"] is False
    assert vector["required"] == ["x", "y", "z"]
    assert set(vector["properties"]) == {"x", "y", "z"}
    assert all(item["type"] == "number" for item in vector["properties"].values())

    lock_path = schema_path.parents[2] / "upstream/blender-android.lock.json"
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
    host_submodule = lock["sourceCompleteness"]["hostSubmodule"]
    android_submodule = lock["sourceCompleteness"]["androidSubmodule"]
    assert host_submodule["path"] == "lib/linux_x64"
    assert android_submodule["path"] == "lib/android_arm64"
    for submodule in (host_submodule, android_submodule):
        assert len(submodule["commit"]) == 40
        assert all(char in "0123456789abcdef" for char in submodule["commit"])
        assert submodule["remote"].startswith("https://projects.blender.org/")
    assert len(android["vulkanHeadersCommit"]) == 40
    assert all(char in "0123456789abcdef" for char in android["vulkanHeadersCommit"])
    assert android["vulkanHeadersVersion"] == "1.4.341"
    assert android["vulkanHeadersRepository"] == "https://github.com/KhronosGroup/Vulkan-Headers.git"
    assert host_submodule["remote"] == "https://projects.blender.org/blender/lib-linux_x64.git"
    assert android_submodule["remote"] == "https://projects.blender.org/blender/lib-android_arm64.git"

    print(
        f"FCP v0 schema OK: {len(command_names)} command variants; "
        f"runtime lock pinned at {runtime['commit'][:12]}; "
        f"Android deps {android_submodule['commit'][:12]}; "
        f"Vulkan headers {android['vulkanHeadersVersion']}"
    )


if __name__ == "__main__":
    main()
