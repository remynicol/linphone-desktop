#!/usr/bin/env python3
"""CI-only compatibility for official Desktop's camera API on newer SDKs."""
import subprocess
from pathlib import Path

EXPECTED = {
    "9c2b4f73f09d5b9a0703517d80c248770e988a4b": (
        "8dbaed2b68c645d07dae5e3b8c6e5ec2da963fe1",
        "6bc976037eb44884fb48c1ebb2737e15e30e5c68",
    ),
    "a3df1b48494d98499f4feeb67c9b8130242a7c78": (
        "263c36519097710c8cd60526c87787bbe372ba8d",
        "21e9cbdd45dba858f437d321b40af41848bedac0",
    ),
}
CALL_MODEL = Path("Linphone/model/call/CallModel.cpp")
TOOL_MODEL = Path("Linphone/model/tool/ToolModel.cpp")
CALL_CORE = Path("Linphone/core/call/CallCore.cpp")
CORE_BLOBS = {
    "9c2b4f73f09d5b9a0703517d80c248770e988a4b": "86e2cc2aa4f6f2f4be83bf4984b55ebb59f172a3",
    "a3df1b48494d98499f4feeb67c9b8130242a7c78": "96123fcf40ce3b1f6f7655eb0bbb54116b47530c",
}

def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()

app = git("rev-parse", "HEAD")
sdk = git("-C", "external/linphone-sdk", "rev-parse", "HEAD")
expected_sdk, call_model_blob = EXPECTED[app]
if sdk != expected_sdk or git("diff", "--ignore-submodules=all", "--name-only"):
    raise RuntimeError(f"Unexpected or dirty source inputs: app={app}; SDK={sdk}")
changes = [
    (CALL_MODEL, call_model_blob, [
        (b"params->enableCamera(", b"params->enableSendingCameraStream(", 3),
        (b"params->cameraEnabled(", b"params->sendingCameraStreamEnabled(", 4),
    ]),
    (TOOL_MODEL, "3db711e0f41803626d8084abd5ff88a88ea5aa28", [
        (b"params->enableCamera(", b"params->enableSendingCameraStream(", 1),
    ]),
    (CALL_CORE, CORE_BLOBS[app], [
        (b"callParams->cameraEnabled(", b"callParams->sendingCameraStreamEnabled(", 2),
    ]),
]
updated = {}
for path, expected_blob, substitutions in changes:
    if git("hash-object", str(path)) != expected_blob:
        raise RuntimeError(f"Unexpected source blob: {path}")
    body = path.read_bytes()
    for old, new, expected_count in substitutions:
        if body.count(old) != expected_count:
            raise RuntimeError(f"Unexpected count of {old!r} in {path}")
        body = body.replace(old, new)
    updated[path] = body

for path, body in updated.items():
    path.write_bytes(body)
    print(f"CI-only Camera API bridge: app={app}; sdk={sdk}; path={path}; blob={git('hash-object', str(path))}")
actual = set(git("diff", "--ignore-submodules=all", "--name-only").splitlines())
if actual != {p.as_posix() for p in updated}:
    raise RuntimeError("Compatibility changed paths outside the three checked files")
