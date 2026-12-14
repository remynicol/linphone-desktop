#pragma once

enum class RecordingControlAction { None, Start, Stop };

// The recording command follows the recorder even when SIP media is on hold.
constexpr RecordingControlAction recordingControlAction(bool localRecorderActive, bool streamsRunning) {
	if (localRecorderActive) return RecordingControlAction::Stop;
	return streamsRunning ? RecordingControlAction::Start : RecordingControlAction::None;
}
