"""Verify automatic recording in a packaged Windows desktop application."""

import argparse
import array
import ctypes
import faulthandler
import hashlib
import math
import os
from pathlib import Path
import re
import socket
import subprocess
import time
import wave


POINTER = ctypes.c_void_p
STRING = ctypes.c_char_p
INT = ctypes.c_int
BOOL = ctypes.c_ubyte
STREAMS_RUNNING = 8
PAUSED = 10
SAMPLE_RATE = 8000


def load_sdk(path):
    if os.name == "nt":
        # Keep the DLL search path active for the lifetime of the test process.
        dll_directory = os.add_dll_directory(str(path.parent))
    else:
        dll_directory = None
    sdk = ctypes.CDLL(str(path))
    sdk.dll_directory = dll_directory
    signatures = {
        "linphone_factory_get": (POINTER,),
        "linphone_factory_create_core_3": (POINTER, POINTER, STRING, STRING, POINTER),
        "linphone_core_set_use_files": (None, POINTER, BOOL),
        "linphone_core_set_play_file": (None, POINTER, STRING),
        "linphone_core_enable_video_capture": (None, POINTER, BOOL),
        "linphone_core_enable_video_display": (None, POINTER, BOOL),
        "linphone_core_start": (INT, POINTER),
        "linphone_core_stop": (None, POINTER),
        "linphone_core_unref": (None, POINTER),
        "linphone_core_iterate": (None, POINTER),
        "linphone_core_get_calls": (POINTER, POINTER),
        "linphone_core_invite": (POINTER, POINTER, STRING),
        "linphone_call_get_state": (INT, POINTER),
        "linphone_call_pause": (INT, POINTER),
        "linphone_call_resume": (INT, POINTER),
        "linphone_call_terminate": (INT, POINTER),
    }
    for name, (return_type, *arguments) in signatures.items():
        function = getattr(sdk, name)
        function.restype = return_type
        function.argtypes = arguments
    return sdk


def config(port, automatically_record=False):
    return f"""[sip]
sip_port={port}
sip_tcp_port=0
sip_tls_port=0
guess_hostname=0
contact=sip:qualification@127.0.0.1
use_ipv6=0

[video]
enabled=0
automatically_accept=0
automatically_initiate=0

[net]
force_ice_disablement=1

[storage]
uri=null
call_logs_db_uri=null
friends_db_uri=null
zrtp_secrets_db_uri=null

[ui]
auto_answer=1
automatically_record_calls={int(automatically_record)}
"""


def unused_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def tone_fixture(path):
    samples = array.array("h")
    for frequency, seconds in [(400, 3), (900, 4), (1200, 8)]:
        samples.extend(
            int(12000 * math.sin(math.tau * frequency * i / SAMPLE_RATE))
            for i in range(SAMPLE_RATE * seconds)
        )
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        stream.writeframes(samples.tobytes())


class Peer:
    def __init__(self, sdk, directory, source):
        self.sdk = sdk
        self.port = unused_port()
        directory.mkdir()
        path = directory / "linphonerc"
        path.write_text(config(self.port), encoding="utf-8")
        self.core = sdk.linphone_factory_create_core_3(
            sdk.linphone_factory_get(), str(path).encode(), None, None
        )
        if not self.core:
            raise RuntimeError("Could not create the SIP loopback peer")
        sdk.linphone_core_set_use_files(self.core, True)
        sdk.linphone_core_set_play_file(self.core, str(source).encode())
        sdk.linphone_core_enable_video_capture(self.core, False)
        sdk.linphone_core_enable_video_display(self.core, False)
        if sdk.linphone_core_start(self.core) != 0:
            sdk.linphone_core_unref(self.core)
            raise RuntimeError("Could not start the SIP loopback peer")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.sdk.linphone_core_stop(self.core)
        self.sdk.linphone_core_unref(self.core)

    def iterate(self):
        self.sdk.linphone_core_iterate(self.core)

    def invite(self, port):
        address = f"sip:qualification@127.0.0.1:{port};transport=udp"
        call = self.sdk.linphone_core_invite(self.core, address.encode())
        if not call:
            raise RuntimeError("The SIP peer could not start a local call")
        return call

    def state(self, call):
        return self.sdk.linphone_call_get_state(call)

    def hang_up(self, call):
        if self.sdk.linphone_call_terminate(call) != 0:
            raise RuntimeError("Could not hang up the local call")


def await_event(iterate, predicate, description, timeout=20):
    print(f"Waiting for {description}", flush=True)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        iterate()
        result = predicate()
        if result:
            return result
        time.sleep(0.02)
    raise RuntimeError(f"Timed out waiting for {description}")


def tone_strength(samples, frequency):
    angle = math.tau * frequency / SAMPLE_RATE
    real = sum(value * math.cos(angle * i) for i, value in enumerate(samples))
    imag = sum(value * math.sin(angle * i) for i, value in enumerate(samples))
    return math.hypot(real, imag) / len(samples)


def verify_tones(samples):
    for start, frequency, unwanted in [(0.8, 400, 900), (3.7, 900, 400)]:
        offset = round(start * SAMPLE_RATE)
        length = round(0.6 * SAMPLE_RATE)
        window = samples[offset : offset + length]
        if len(window) != length:
            raise RuntimeError(f"Missing audio samples at {start:.1f} s")
        actual, other = (tone_strength(window, tone) for tone in (frequency, unwanted))
        print(f"{start:.1f} s: expected {frequency} Hz = {actual:.4f}, {unwanted} Hz = {other:.4f}", flush=True)
        if actual < 0.002 or actual < 4 * other:
            raise RuntimeError(f"Missing the distinct {frequency} Hz tone at {start:.1f} s")


def verify_mkv(path):
    decoder_env = os.environ.copy()
    decoder_env.pop("LD_LIBRARY_PATH", None)
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-ac", "1",
         "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"],
        env=decoder_env, capture_output=True, timeout=15,
    )
    if result.returncode:
        raise RuntimeError(f"FFmpeg could not decode {path.name}: {result.stderr.decode(errors='replace')}")
    samples = array.array("f")
    samples.frombytes(result.stdout)
    verify_tones(samples)


def check_x64(path):
    with path.open("rb") as binary:
        header = binary.read(64)
        if len(header) != 64 or header[:2] != b"MZ":
            raise RuntimeError(f"{path.name} is missing its Windows executable header")
        binary.seek(int.from_bytes(header[60:64], "little"))
        if binary.read(6) != b"PE\0\0\x64\x86":
            raise RuntimeError(f"{path.name} is not a Windows x64 executable")


def verify_windows_app(args):
    from pywinauto import Desktop

    sdk_path = next(
        (args.package / "bin" / name for name in ("linphone.dll", "liblinphone.dll")
         if (args.package / "bin" / name).is_file()),
        None,
    )
    if not sdk_path:
        raise RuntimeError("The Windows archive does not contain the Linphone SDK DLL")
    executable = args.package / "bin" / "linphone.exe"
    check_x64(executable)
    check_x64(sdk_path)
    print("Verified Windows x64 executable and Linphone SDK DLL", flush=True)
    grammar = next(args.package.rglob("share/belr/grammars/vcard3_grammar.belr"), None)
    if not grammar:
        raise RuntimeError("The Windows archive does not contain the SDK grammar resources")
    os.chdir(grammar.parents[3])
    sdk = load_sdk(sdk_path)
    documents = args.documents / "linphone" / "captures"
    port = unused_port()
    configuration = args.profile / "linphonerc"
    configuration.parent.mkdir(parents=True, exist_ok=True)
    with configuration.open("x", encoding="utf-8") as output:
        output.write(config(port, automatically_record=True))
    source = args.results / "tones.wav"
    tone_fixture(source)
    native_desktop = Desktop(backend="win32")
    accessible_desktop = Desktop(backend="uia")

    with (args.results / "app.log").open("w") as log, Peer(sdk, args.results / "peer", source) as peer:
        app = subprocess.Popen([executable, "--verbose"], cwd=executable.parent, stdout=log, stderr=subprocess.STDOUT)
        try:
            def call_windows():
                return native_desktop.windows(process=app.pid, title_re=r"^Linphone - Call with ", visible_only=True)

            def controls(name):
                return [
                    control
                    for window in call_windows()
                    for control in accessible_desktop.window(handle=window.handle).descendants(title=name)
                    if control.is_visible()
                ]

            def listener_ready():
                if app.poll() is not None:
                    raise RuntimeError(f"Linphone exited with status {app.returncode}")
                result = subprocess.run(["netstat", "-ano", "-p", "UDP"], capture_output=True, text=True, timeout=5)
                return re.search(rf":{port}\s+\*:\*\s+{app.pid}\s*$", result.stdout, re.M)

            await_event(peer.iterate, listener_ready, "the application's SIP socket")
            # Exercise cold-start recording before depending on the call window.
            for stop_at_button in (False, True):
                before = set(documents.glob("*.mkv"))
                call = peer.invite(port)
                await_event(peer.iterate, lambda: peer.state(call) == STREAMS_RUNNING, "the incoming call to connect")
                connected = time.monotonic()
                await_event(
                    peer.iterate,
                    lambda: set(documents.glob("*.mkv")) - before,
                    "the automatic recorder to create its output",
                    5,
                )
                if stop_at_button:
                    await_event(peer.iterate, lambda: controls("Stop recording"), "the automatic recording banner", 10)
                await_event(peer.iterate, lambda: time.monotonic() - connected >= 5, "both audio segments")
                if stop_at_button:
                    if not controls("Stop recording"):
                        raise RuntimeError("The recording banner did not stay visible")
                    options = await_event(
                        peer.iterate, lambda: controls("More options…"), "the call options menu", 5
                    )
                    options[0].click_input()
                    menu_action = await_event(
                        peer.iterate, lambda: controls("End recording"), "the active recording menu item", 5
                    )
                    menu_action[0].click_input()
                    await_event(peer.iterate, lambda: not controls("Stop recording"), "the banner to clear after stop", 5)
                else:
                    peer.hang_up(call)
                    await_event(peer.iterate, lambda: not sdk.linphone_core_get_calls(peer.core), "the call to end")

                files = set(documents.glob("*.mkv")) - before
                if len(files) != 1:
                    raise RuntimeError(f"Expected one new recording, found {len(files)}")
                recorded = files.pop()
                verify_mkv(recorded)
                if stop_at_button:
                    digest = hashlib.sha256(recorded.read_bytes()).digest()
                    if peer.state(call) != STREAMS_RUNNING:
                        raise RuntimeError("Stopping the recording ended the call")
                    if sdk.linphone_call_pause(call) != 0:
                        raise RuntimeError("Could not place the call on hold")
                    await_event(peer.iterate, lambda: peer.state(call) == PAUSED, "the call to pause")
                    if sdk.linphone_call_resume(call) != 0:
                        raise RuntimeError("Could not resume the call")
                    await_event(peer.iterate, lambda: peer.state(call) == STREAMS_RUNNING, "the call to resume")
                    end = time.monotonic() + 2

                    def recording_stayed_off():
                        if controls("Stop recording"):
                            raise RuntimeError("Recording started again after hold and resume")
                        return time.monotonic() >= end

                    await_event(peer.iterate, recording_stayed_off, "the call after resume")
                    peer.hang_up(call)
                    await_event(peer.iterate, lambda: not sdk.linphone_core_get_calls(peer.core), "the call to end")
                    if hashlib.sha256(recorded.read_bytes()).digest() != digest:
                        raise RuntimeError("The recording changed after it was stopped")
                case = "button-stop" if stop_at_button else "hangup-stop"
                (args.results / f"{case}.mkv").write_bytes(recorded.read_bytes())
                print(f"PASS incoming automatic recording: {case}", flush=True)
        except Exception:
            log.flush()
            interesting = re.compile(
                r"Call state changed|automatic recording|could not start|CallCore\] new|"
                r"MKVRecorder:|Auto answered call",
                re.IGNORECASE,
            )
            app_log = (args.results / "app.log").read_text(errors="replace").splitlines()
            for line in [line for line in app_log if interesting.search(line)][-40:]:
                print(line, flush=True)
            try:
                for window in call_windows():
                    visible_names = sorted({
                        control.window_text()
                        for control in accessible_desktop.window(handle=window.handle).descendants(cache_enable=True)
                        if control.is_visible() and control.window_text()
                    })
                    print(f"Visible controls in {window.window_text()!r}: {visible_names[:50]}", flush=True)
            except Exception as diagnostic_error:
                print(f"Could not inspect the application windows: {diagnostic_error}", flush=True)
            raise
        finally:
            if app.poll() is None:
                app.terminate()
                app.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--documents", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    for option in ("package", "profile", "documents", "results"):
        setattr(args, option, getattr(args, option).resolve())
    args.results.mkdir(parents=True, exist_ok=True)
    faulthandler.dump_traceback_later(90, exit=True)
    try:
        verify_windows_app(args)
    finally:
        faulthandler.cancel_dump_traceback_later()
