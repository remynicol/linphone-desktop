#pragma once

namespace CallRecordingSettings {
template <typename Config>
bool separateChannelsEnabled(Config &config) {
	return config.getInt("sound", "recording_separate_channels", 0) != 0;
}

template <typename Config>
void setSeparateChannelsEnabled(Config &config, bool enabled) {
	config.setInt("sound", "recording_separate_channels", enabled ? 1 : 0);
}
} // namespace CallRecordingSettings
