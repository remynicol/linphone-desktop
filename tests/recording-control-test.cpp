#include "model/call/RecordingControlAction.hpp"

static_assert(recordingControlAction(false, false) == RecordingControlAction::None);
static_assert(recordingControlAction(false, true) == RecordingControlAction::Start);
static_assert(recordingControlAction(true, false) == RecordingControlAction::Stop);
static_assert(recordingControlAction(true, true) == RecordingControlAction::Stop);

int main() {}
