#include "model/setting/CallRecordingSettings.hpp"

#include <map>
#include <string>
#include <utility>

struct TestConfig {
	std::map<std::pair<std::string, std::string>, int> values;

	int getInt(const char *section, const char *key, int fallback) {
		const auto found = values.find({section, key});
		return found == values.end() ? fallback : found->second;
	}

	void setInt(const char *section, const char *key, int value) {
		values[{section, key}] = value;
	}
};

int main() {
	TestConfig config;
	using namespace CallRecordingSettings;
	if (separateChannelsEnabled(config)) return 1;

	config.setInt("app", "auto_start_call_record", 1);
	setSeparateChannelsEnabled(config, true);
	if (!separateChannelsEnabled(config) || config.getInt("sound", "recording_separate_channels", -1) != 1) return 2;

	setSeparateChannelsEnabled(config, false);
	if (separateChannelsEnabled(config) || config.getInt("sound", "recording_separate_channels", -1) != 0) return 3;
	if (config.getInt("app", "auto_start_call_record", -1) != 1) return 4;
}
