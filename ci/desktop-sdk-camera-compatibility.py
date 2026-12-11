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

def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()

app = git("rev-parse", "HEAD")
sdk = git("-C", "external/linphone-sdk", "rev-parse", "HEAD")
expected_sdk, expected_blob = EXPECTED[app]
if sdk != expected_sdk or git("hash-object", str(CALL_MODEL)) != expected_blob:
    raise RuntimeError(f"Unexpected source inputs: app={app}; SDK={sdk}")
body = CALL_MODEL.read_bytes()
for old, new, count in (
    (b"params->enableCamera(", b"params->enableSendingCameraStream(", 3),
    (b"params->cameraEnabled(", b"params->sendingCameraStreamEnabled(", 4),
):
    if body.count(old) != count:
        raise RuntimeError(f"Unexpected number of {old!r} call sites")
    body = body.replace(old, new)
CALL_MODEL.write_bytes(body)
if git("diff", "--name-only") != CALL_MODEL.as_posix():
    # The intentionally checked-out SDK gitlink can also appear in git diff.
    if git("diff", "--ignore-submodules=all", "--name-only") != CALL_MODEL.as_posix():
        raise RuntimeError("Compatibility changed more than CallModel.cpp")
print(f"CI-only Camera API bridge: app={app}; sdk={sdk}; old={expected_blob}; new={git('hash-object', str(CALL_MODEL))}")
