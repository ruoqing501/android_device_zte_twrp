// ===== NX819J Skyward WLAN UI backend v1 =====
// 保留 pages.cpp 对 WLAN 日志框挂钩的符号(新页面不再使用日志框)
static GUIBorderedLogBox* s_wlanLogBox = NULL;
void SetWlanLogBox(GUIBorderedLogBox* logBox) {
	s_wlanLogBox = logBox;
}
#include <poll.h>
#include <signal.h>
#include <map>
#include <vector>
#include <algorithm>
#include <sstream>
#include <fstream>

static long long wlan_now_ms() {
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return (long long)ts.tv_sec * 1000LL + ts.tv_nsec / 1000000LL;
}

struct WlanCmdResult {
	int rc;
	std::string out;
};

static WlanCmdResult wlan_exec(const std::vector<std::string>& args, int timeout_ms) {
	WlanCmdResult res;
	res.rc = -1;
	int pipefd[2];
	if (pipe(pipefd) != 0)
		return res;
	pid_t pid = fork();
	if (pid < 0) {
		close(pipefd[0]);
		close(pipefd[1]);
		return res;
	}
	if (pid == 0) {
		close(pipefd[0]);
		dup2(pipefd[1], STDOUT_FILENO);
		dup2(pipefd[1], STDERR_FILENO);
		close(pipefd[1]);
		setenv("LD_LIBRARY_PATH", "/vendor/lib64:/system/lib64", 1);
		std::vector<char*> argv;
		argv.reserve(args.size() + 1);
		for (size_t i = 0; i < args.size(); i++)
			argv.push_back(const_cast<char*>(args[i].c_str()));
		argv.push_back(NULL);
		execv(argv[0], argv.data());
		_exit(127);
	}
	close(pipefd[1]);
	fcntl(pipefd[0], F_SETFL, O_NONBLOCK);
	long long start = wlan_now_ms();
	bool exited = false;
	int status = 0;
	while (true) {
		struct pollfd pfd;
		pfd.fd = pipefd[0];
		pfd.events = POLLIN;
		pfd.revents = 0;
		int pr = poll(&pfd, 1, 50);
		if (pr > 0) {
			char buf[1024];
			ssize_t n;
			while ((n = read(pipefd[0], buf, sizeof(buf))) > 0)
				res.out.append(buf, (size_t)n);
		}
		if (!exited) {
			pid_t wr = waitpid(pid, &status, WNOHANG);
			if (wr == pid)
				exited = true;
		}
		if (exited) {
			char buf[1024];
			ssize_t n;
			while ((n = read(pipefd[0], buf, sizeof(buf))) > 0)
				res.out.append(buf, (size_t)n);
			break;
		}
		if (timeout_ms > 0 && wlan_now_ms() - start > timeout_ms) {
			kill(pid, SIGKILL);
			waitpid(pid, &status, 0);
			close(pipefd[0]);
			res.rc = -2;
			return res;
		}
	}
	close(pipefd[0]);
	if (WIFEXITED(status))
		res.rc = WEXITSTATUS(status);
	else if (WIFSIGNALED(status))
		res.rc = 128 + WTERMSIG(status);
	else
		res.rc = 1;
	return res;
}

static WlanCmdResult wlan_wpa(const std::vector<std::string>& args, int timeout_ms = 5000) {
	std::vector<std::string> cmd;
	cmd.push_back("/system/bin/wpa_cli_recovery");
	cmd.push_back("-i");
	cmd.push_back("wlan0");
	cmd.push_back("-p");
	cmd.push_back("/tmp/recovery/sockets");
	for (size_t i = 0; i < args.size(); i++)
		cmd.push_back(args[i]);
	return wlan_exec(cmd, timeout_ms);
}

static std::string wlan_trim(const std::string& s) {
	size_t a = 0, b = s.size();
	while (a < b && (s[a] == ' ' || s[a] == '\t' || s[a] == '\r' || s[a] == '\n'))
		a++;
	while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\r' || s[b - 1] == '\n'))
		b--;
	return s.substr(a, b - a);
}

static std::map<std::string, std::string> wlan_parse_kv(const std::string& out) {
	std::map<std::string, std::string> kv;
	std::istringstream iss(out);
	std::string line;
	while (std::getline(iss, line)) {
		size_t eq = line.find('=');
		if (eq == std::string::npos)
			continue;
		kv[wlan_trim(line.substr(0, eq))] = wlan_trim(line.substr(eq + 1));
	}
	return kv;
}

static bool wlan_process_running(const char* name) {
	WlanCmdResult r = wlan_exec({"/system/bin/pidof", name}, 1500);
	return r.rc == 0 && !wlan_trim(r.out).empty();
}

static std::vector<pid_t> wlan_pids(const char* name) {
	std::vector<pid_t> pids;
	WlanCmdResult r = wlan_exec({"/system/bin/pidof", name}, 1500);
	std::istringstream iss(r.out);
	pid_t p;
	while (iss >> p) {
		if (p > 0)
			pids.push_back(p);
	}
	return pids;
}

static void wlan_spawn_detached(const char* script) {
	pid_t mid = fork();
	if (mid < 0)
		return;
	if (mid == 0) {
		setsid();
		pid_t child = fork();
		if (child == 0) {
			int devnull = open("/dev/null", O_RDWR);
			if (devnull >= 0) {
				dup2(devnull, STDIN_FILENO);
				dup2(devnull, STDOUT_FILENO);
				dup2(devnull, STDERR_FILENO);
				if (devnull > 2)
					close(devnull);
			}
			setenv("LD_LIBRARY_PATH", "/vendor/lib64:/system/lib64", 1);
			execl("/system/bin/sh", "sh", script, (char*)NULL);
			_exit(127);
		}
		_exit(0);
	}
	waitpid(mid, NULL, 0);
}

static bool wlan_socket_ready() {
	struct stat st;
	return stat("/tmp/recovery/sockets/wlan0", &st) == 0;
}

static std::string wlan_decode_ssid(const std::string& in) {
	std::string out;
	for (size_t i = 0; i < in.size();) {
		if (in[i] == '\\' && i + 3 < in.size() && in[i + 1] == 'x') {
			char hi = in[i + 2], lo = in[i + 3];
			auto hex = [](char c) -> int {
				if (c >= '0' && c <= '9') return c - '0';
				if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
				if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
				return -1;
			};
			int hv = hex(hi), lv = hex(lo);
			if (hv >= 0 && lv >= 0) {
				out.push_back((char)((hv << 4) | lv));
				i += 4;
				continue;
			}
		}
		out.push_back(in[i++]);
	}
	return out;
}

static std::string wlan_quote(const std::string& s) {
	std::string out = "\"";
	for (size_t i = 0; i < s.size(); i++) {
		unsigned char c = (unsigned char)s[i];
		if (c == '"' || c == '\\') {
			out.push_back('\\');
			out.push_back((char)c);
		} else if (c < 0x20 || c == 0x7f) {
			char buf[8];
			snprintf(buf, sizeof(buf), "\\x%02x", c);
			out += buf;
		} else {
			out.push_back((char)c);
		}
	}
	out.push_back('"');
	return out;
}

static int wlan_signal_level(int dbm) {
	if (dbm >= -60) return 3;
	if (dbm >= -70) return 2;
	if (dbm >= -80) return 1;
	return 0;
}

static std::string wlan_signal_text(int level) {
	switch (level) {
	case 3: return "极好";
	case 2: return "良好";
	case 1: return "一般";
	default: return "较弱";
	}
}

static int wlan_band_flags_from_freq(int freq) {
	int flags = 0;
	if (freq >= 2400 && freq < 2500)
		flags |= 1;
	if (freq >= 4900 && freq < 5925)
		flags |= 2;
	if (freq >= 5925 && freq <= 7125)
		flags |= 4;
	return flags;
}

static std::string wlan_band_text(int flags) {
	std::string out;
	if (flags & 1) out = "2.4 GHz";
	if (flags & 2) out += (out.empty() ? "" : " / ") + std::string("5 GHz");
	if (flags & 4) out += (out.empty() ? "" : " / ") + std::string("6 GHz");
	if (out.empty())
		return "—";
	return out;
}

static std::string wlan_band_tag(int flags) {
	if (flags == 0 || flags == 1)
		return "";
	std::string out;
	if (flags & 1) out = "2.4G";
	if (flags & 2) out += (out.empty() ? "" : "/") + std::string("5G");
	if (flags & 4) out += (out.empty() ? "" : "/") + std::string("6G");
	return out;
}

static std::string wlan_security_text(const std::string& enc) {
	if (enc.empty() || enc == "Open")
		return "无";
	if (enc == "WEP")
		return "WEP";
	if (enc == "WPA3")
		return "WPA3-Personal";
	if (enc == "WPA2" || enc == "WPA")
		return "WPA/WPA2-Personal";
	if (enc == "WPA2/WPA3")
		return "WPA2/WPA3-Personal";
	if (enc == "OWE")
		return "增强开放";
	return enc;
}

static std::string wlan_security_from_keymgmt(const std::string& km) {
	if (km.empty() || km == "NONE")
		return "无";
	if (km.find("SAE") != std::string::npos)
		return "WPA3-Personal";
	if (km.find("OWE") != std::string::npos)
		return "增强开放";
	if (km.find("WPA") != std::string::npos)
		return "WPA/WPA2-Personal";
	return km;
}

static void wlan_parse_ifconfig(std::string& ip, std::string& mask) {
	ip.clear();
	mask.clear();
	WlanCmdResult r = wlan_exec({"/system/bin/ifconfig", "wlan0"}, 2000);
	std::istringstream iss(r.out);
	std::string tok;
	std::vector<std::string> toks;
	while (iss >> tok)
		toks.push_back(tok);
	for (size_t i = 0; i < toks.size(); i++) {
		const std::string& t = toks[i];
		if (t == "inet" && i + 1 < toks.size()) {
			std::string v = toks[i + 1];
			if (v.rfind("addr:", 0) == 0)
				v = v.substr(5);
			if (!v.empty() && v != "0.0.0.0")
				ip = v;
		} else if (t.rfind("addr:", 0) == 0 && ip.empty()) {
			std::string v = t.substr(5);
			if (!v.empty() && v != "0.0.0.0")
				ip = v;
		} else if (t == "netmask" && i + 1 < toks.size()) {
			mask = toks[i + 1];
		} else if (t.rfind("Mask:", 0) == 0) {
			mask = t.substr(5);
		}
	}
}

static std::string wlan_default_gateway() {
	std::ifstream f("/proc/net/route");
	std::string line;
	if (!std::getline(f, line))
		return "";
	while (std::getline(f, line)) {
		std::istringstream iss(line);
		std::string iface, dest, gw, flags;
		if (!(iss >> iface >> dest >> gw >> flags))
			continue;
		if (iface == "wlan0" && dest == "00000000") {
			unsigned int v = (unsigned int)strtoul(gw.c_str(), NULL, 16);
			unsigned char b[4] = {
				(unsigned char)(v & 0xff),
				(unsigned char)((v >> 8) & 0xff),
				(unsigned char)((v >> 16) & 0xff),
				(unsigned char)((v >> 24) & 0xff)
			};
			char buf[32];
			snprintf(buf, sizeof(buf), "%u.%u.%u.%u", b[0], b[1], b[2], b[3]);
			return buf;
		}
	}
	return "";
}

static int wlan_signal_dbm() {
	WlanCmdResult r = wlan_wpa({"signal_poll"}, 2000);
	std::map<std::string, std::string> kv = wlan_parse_kv(r.out);
	std::map<std::string, std::string>::iterator it = kv.find("RSSI");
	if (it != kv.end()) {
		int v = atoi(it->second.c_str());
		if (v != 0)
			return v;
	}
	std::ifstream f("/proc/net/wireless");
	std::string line;
	std::getline(f, line);
	std::getline(f, line);
	while (std::getline(f, line)) {
		if (line.compare(0, 6, "wlan0:") == 0) {
			std::istringstream iss(line.substr(6));
			std::string status, link, level;
			if (iss >> status >> link >> level)
				return (int)strtod(level.c_str(), NULL);
		}
	}
	return -100;
}

struct WlanSavedNet {
	std::string ssid;
	bool open;
	WlanSavedNet() : open(false) {}
};

static std::vector<WlanSavedNet> wlan_read_saved() {
	std::vector<WlanSavedNet> out;
	std::ifstream f("/persist/twrp/wpa_supplicant.conf");
	if (!f.is_open())
		return out;
	std::string line;
	bool in_net = false;
	WlanSavedNet cur;
	std::string key_mgmt;
	while (std::getline(f, line)) {
		line = wlan_trim(line);
		if (line == "network={") {
			in_net = true;
			cur = WlanSavedNet();
			key_mgmt.clear();
			continue;
		}
		if (!in_net)
			continue;
		if (line == "}") {
			cur.open = (key_mgmt == "NONE" || key_mgmt.empty());
			if (!cur.ssid.empty())
				out.push_back(cur);
			in_net = false;
			continue;
		}
		if (line.rfind("ssid=", 0) == 0) {
			std::string v = wlan_trim(line.substr(5));
			if (v.size() >= 2 && v.front() == '"' && v.back() == '"') {
				cur.ssid = v.substr(1, v.size() - 2);
			} else {
				std::string decoded;
				bool is_hex = (v.size() % 2 == 0 && !v.empty());
				for (size_t i = 0; is_hex && i < v.size(); i++) {
					if (!isxdigit((unsigned char)v[i])) {
						is_hex = false;
						break;
					}
				}
				if (is_hex) {
					for (size_t i = 0; i < v.size(); i += 2) {
						char hi = v[i], lo = v[i + 1];
						int hv = (hi >= '0' && hi <= '9') ? hi - '0' : (hi >= 'a' && hi <= 'f') ? 10 + hi - 'a' : 10 + hi - 'A';
						int lv = (lo >= '0' && lo <= '9') ? lo - '0' : (lo >= 'a' && lo <= 'f') ? 10 + lo - 'a' : 10 + lo - 'A';
						decoded.push_back((char)((hv << 4) | lv));
					}
					cur.ssid = decoded;
				} else {
					cur.ssid = v;
				}
			}
		} else if (line.rfind("key_mgmt=", 0) == 0) {
			key_mgmt = wlan_trim(line.substr(9));
		}
	}
	return out;
}

struct WlanStatus {
	bool enabled;
	bool joined;
	bool connected;
	bool locked;
	int signal_dbm;
	int level;
	int freq;
	int band_flags;
	std::string ssid;
	std::string wpa_state;
	std::string key_mgmt;
	std::string network_id;
	std::string ip;
	std::string mask;
	std::string gateway;
	std::string status_text;
	std::string summary;
	std::string band_tag;
	WlanStatus()
		: enabled(false), joined(false), connected(false), locked(false),
		  signal_dbm(-100), level(0), freq(0), band_flags(0) {}
};

static WlanStatus wlan_read_status() {
	WlanStatus s;
	s.enabled = wlan_process_running("wpa_supplicant_recovery");
	if (!s.enabled) {
		s.summary = "已关闭";
		return s;
	}
	std::map<std::string, std::string> kv;
	if (wlan_socket_ready()) {
		WlanCmdResult r = wlan_wpa({"status"}, 3000);
		kv = wlan_parse_kv(r.out);
	}
	if (kv.count("ssid"))
		s.ssid = wlan_decode_ssid(kv["ssid"]);
	if (kv.count("wpa_state"))
		s.wpa_state = kv["wpa_state"];
	if (kv.count("key_mgmt"))
		s.key_mgmt = kv["key_mgmt"];
	if (kv.count("id"))
		s.network_id = kv["id"];
	if (kv.count("freq"))
		s.freq = atoi(kv["freq"].c_str());
	wlan_parse_ifconfig(s.ip, s.mask);
	s.gateway = wlan_default_gateway();
	bool in_progress = (s.wpa_state == "ASSOCIATING" || s.wpa_state == "ASSOCIATED" ||
			    s.wpa_state == "AUTHENTICATED" || s.wpa_state == "4WAY_HANDSHAKE" ||
			    s.wpa_state == "GROUP_HANDSHAKE" || s.wpa_state == "KEY_MGMT");
	bool done = (s.wpa_state == "COMPLETED");
	s.joined = !s.ssid.empty() && (in_progress || done);
	s.connected = done && !s.ip.empty();
	if (s.joined) {
		s.signal_dbm = wlan_signal_dbm();
		s.level = wlan_signal_level(s.signal_dbm);
		s.band_flags = wlan_band_flags_from_freq(s.freq);
		s.band_tag = wlan_band_tag(s.band_flags);
		s.locked = !s.key_mgmt.empty() && s.key_mgmt != "NONE";
		if (done)
			s.status_text = s.ip.empty() ? "正在获取 IP 地址" : "已连接";
		else
			s.status_text = "正在连接…";
		if (s.connected)
			s.summary = "已连接 " + s.ssid;
		else if (done)
			s.summary = "正在获取 IP 地址";
		else
			s.summary = "正在连接…";
	} else {
		s.summary = "未连接";
	}
	return s;
}

static void wlan_apply_status(const WlanStatus& s, const std::string& notice) {
	DataManager::SetValue("tw_wlan_enabled", s.enabled ? "1" : "0");
	DataManager::SetValue("tw_wlan_joined", s.joined ? "1" : "0");
	DataManager::SetValue("tw_wlan_joined_ssid", s.joined ? s.ssid : "");
	DataManager::SetValue("tw_wlan_joined_status", s.joined ? s.status_text : "");
	DataManager::SetValue("tw_wlan_signal_level", std::to_string(s.level));
	DataManager::SetValue("tw_wlan_joined_locked", s.locked ? "1" : "0");
	DataManager::SetValue("tw_wlan_joined_band", s.band_tag);
	DataManager::SetValue("tw_wlan_joined_has_band", s.band_tag.empty() ? "0" : "1");
	DataManager::SetValue("tw_wlan_ip", s.ip);
	DataManager::SetValue("tw_wlan_mask", s.mask);
	DataManager::SetValue("tw_wlan_gateway", s.gateway);
	DataManager::SetValue("tw_wlan_summary", s.summary);
	DataManager::SetValue("tw_wlan_notice", notice);
	DataManager::SetValue("tw_wlan_connected", s.connected ? "1" : "0");
	gui_forceRender();
}

static std::vector<std::string> wlan_split_tab(const std::string& line) {
	std::vector<std::string> out;
	size_t start = 0;
	while (true) {
		size_t pos = line.find('\t', start);
		if (pos == std::string::npos) {
			out.push_back(line.substr(start));
			break;
		}
		out.push_back(line.substr(start, pos - start));
		start = pos + 1;
	}
	return out;
}

static std::string wlan_security_from_flags(const std::string& flags) {
	if (flags.find("SAE") != std::string::npos)
		return "WPA3";
	if (flags.find("WEP") != std::string::npos &&
	    flags.find("WPA") == std::string::npos && flags.find("RSN") == std::string::npos)
		return "WEP";
	if (flags.find("WPA2") != std::string::npos || flags.find("RSN") != std::string::npos)
		return "WPA2";
	if (flags.find("WPA") != std::string::npos)
		return "WPA";
	return "Open";
}

static int g_wlan_list_seq = 0;
static long long g_wlan_last_scan_ms = 0;

static void wlan_scan_and_fill(const std::string& joined_ssid) {
	struct ScanEntry {
		std::string ssid;
		int freq;
		int dbm;
		int bands;
		std::string enc;
		ScanEntry() : freq(0), dbm(-100), bands(0), enc("Open") {}
	};
	std::vector<ScanEntry> entries;

	if (wlan_process_running("wpa_supplicant_recovery") && wlan_socket_ready()) {
		wlan_wpa({"scan"}, 3000);
		usleep(800 * 1000);
		std::string results;
		for (int attempt = 0; attempt < 5; attempt++) {
			WlanCmdResult r = wlan_wpa({"scan_results"}, 3000);
			results = r.out;
			size_t first_nl = results.find('\n');
			if (first_nl != std::string::npos && results.size() > first_nl + 1)
				break;
			usleep(350 * 1000);
		}
		std::istringstream iss(results);
		std::string line;
		bool first_line = true;
		while (std::getline(iss, line)) {
			if (!line.empty() && line[line.size() - 1] == '\r')
				line.erase(line.size() - 1);
			if (line.empty())
				continue;
			if (first_line) {
				first_line = false;
				if (line.find("bssid") != std::string::npos && line.find("ssid") != std::string::npos)
					continue;
			}
			std::vector<std::string> fields = wlan_split_tab(line);
			if (fields.size() < 5)
				continue;
			int freq = atoi(wlan_trim(fields[1]).c_str());
			int dbm = atoi(wlan_trim(fields[2]).c_str());
			std::string flags = fields[3];
			std::string raw_ssid = fields[4];
			for (size_t i = 5; i < fields.size(); i++)
				raw_ssid += "\t" + fields[i];
			std::string ssid = wlan_decode_ssid(raw_ssid);
			bool all_zero = true;
			for (size_t i = 0; i < ssid.size(); i++) {
				if (ssid[i] != 0) {
					all_zero = false;
					break;
				}
			}
			if (ssid.empty() || all_zero)
				continue;
			int bands = wlan_band_flags_from_freq(freq);
			std::string enc = wlan_security_from_flags(flags);
			bool merged = false;
			for (size_t i = 0; i < entries.size(); i++) {
				if (entries[i].ssid == ssid) {
					entries[i].bands |= bands;
					if (dbm > entries[i].dbm) {
						entries[i].dbm = dbm;
						entries[i].freq = freq;
						entries[i].enc = enc;
					}
					merged = true;
					break;
				}
			}
			if (!merged) {
				ScanEntry e;
				e.ssid = ssid;
				e.freq = freq;
				e.dbm = dbm;
				e.bands = bands;
				e.enc = enc;
				entries.push_back(e);
			}
		}
	}

	std::sort(entries.begin(), entries.end(), [](const ScanEntry& a, const ScanEntry& b) {
		if (a.dbm != b.dbm)
			return a.dbm > b.dbm;
		return a.ssid < b.ssid;
	});

	std::vector<WlanSavedNet> saved = wlan_read_saved();
	auto is_saved = [&saved](const std::string& ssid) -> bool {
		for (size_t i = 0; i < saved.size(); i++) {
			if (saved[i].ssid == ssid)
				return true;
		}
		return false;
	};

	std::vector<GUIWlanList::WlanItem> items;
	int nearby_count = 0;
	for (size_t i = 0; i < entries.size(); i++) {
		if (!joined_ssid.empty() && entries[i].ssid == joined_ssid)
			continue;
		GUIWlanList::WlanItem item;
		item.ssid = entries[i].ssid;
		item.encryption = entries[i].enc;
		item.kind = 0;
		item.level = wlan_signal_level(entries[i].dbm);
		item.signal_dbm = entries[i].dbm;
		item.freq_mhz = entries[i].freq;
		item.band_flags = entries[i].bands;
		item.saved = is_saved(entries[i].ssid);
		item.locked = (entries[i].enc != "Open");
		item.subtitle = item.saved ? "已保存" : "";
		items.push_back(item);
		nearby_count++;
	}

	GUIWlanList::WlanItem add_item;
	add_item.ssid = "添加网络";
	add_item.kind = 1;
	add_item.encryption = "Open";
	items.push_back(add_item);

	std::vector<GUIWlanList::WlanItem> away;
	for (size_t i = 0; i < saved.size(); i++) {
		const std::string& ssid = saved[i].ssid;
		if (!joined_ssid.empty() && ssid == joined_ssid)
			continue;
		bool found = false;
		for (size_t j = 0; j < entries.size(); j++) {
			if (entries[j].ssid == ssid) {
				found = true;
				break;
			}
		}
		if (found)
			continue;
		GUIWlanList::WlanItem item;
		item.ssid = ssid;
		item.encryption = saved[i].open ? "Open" : "WPA2";
		item.kind = 2;
		item.level = 0;
		item.locked = !saved[i].open;
		item.saved = true;
		item.subtitle = "超出范围";
		away.push_back(item);
	}
	if (!away.empty()) {
		GUIWlanList::WlanItem label;
		label.ssid = "已保存的网络";
		label.kind = 3;
		items.push_back(label);
		for (size_t i = 0; i < away.size(); i++)
			items.push_back(away[i]);
	}

	SetWlanList(items);
	DataManager::SetValue("tw_wlan_nearby_count", std::to_string(nearby_count));
	DataManager::SetValue("tw_wlan_list_update", std::to_string(++g_wlan_list_seq));
	g_wlan_last_scan_ms = wlan_now_ms();
	gui_forceRender();
}

static void wlan_save_credentials(const std::string& ssid, const std::string& key_mgmt,
				  const std::string& password, const std::string& encryption) {
	std::string ssid_hex;
	static const char hex[] = "0123456789abcdef";
	for (size_t i = 0; i < ssid.size(); i++) {
		unsigned char c = (unsigned char)ssid[i];
		ssid_hex += hex[c >> 4];
		ssid_hex += hex[c & 0x0f];
	}
	std::string psk_escaped;
	bool psk_valid = true;
	for (size_t i = 0; i < password.size(); i++) {
		unsigned char c = (unsigned char)password[i];
		if (c < 0x20 || c == 0x7f) {
			psk_valid = false;
			break;
		}
		if (c == '\\' || c == '"')
			psk_escaped += '\\';
		psk_escaped += (char)c;
	}
	if (!psk_valid)
		return;
	std::string wconf = "ctrl_interface=/tmp/recovery/sockets\nupdate_config=1\nap_scan=1\n\nnetwork={\n";
	wconf += "\tssid=" + ssid_hex + "\n";
	wconf += "\tkey_mgmt=" + key_mgmt + "\n";
	if (!password.empty() && encryption != "Open")
		wconf += "\tpsk=\"" + psk_escaped + "\"\n";
	wconf += "}\n";
	TWFunc::Exec_Cmd("mkdir -p /persist/twrp");
	const std::string tmp_conf = "/persist/twrp/wpa_supplicant.conf.tmp";
	const std::string saved_conf = "/persist/twrp/wpa_supplicant.conf";
	int wcf = open(tmp_conf.c_str(), O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0600);
	bool write_ok = wcf >= 0 && fchmod(wcf, 0600) == 0;
	size_t written = 0;
	while (write_ok && written < wconf.size()) {
		ssize_t n = write(wcf, wconf.data() + written, wconf.size() - written);
		if (n < 0 && errno == EINTR)
			continue;
		if (n <= 0) {
			write_ok = false;
			break;
		}
		written += (size_t)n;
	}
	if (write_ok && fsync(wcf) != 0)
		write_ok = false;
	if (wcf >= 0 && close(wcf) != 0)
		write_ok = false;
	if (write_ok && rename(tmp_conf.c_str(), saved_conf.c_str()) == 0) {
		chmod(saved_conf.c_str(), 0600);
	} else {
		remove(tmp_conf.c_str());
	}
}

static void wlan_set_detail_vars(const std::string& ssid, bool joined, bool saved, bool out,
				 const std::string& status, int level, const std::string& security,
				 int band_flags, const std::string& ip, const std::string& mask,
				 const std::string& gateway) {
	DataManager::SetValue("tw_wlan_detail_title", ssid);
	DataManager::SetValue("tw_wlan_detail_joined", joined ? "1" : "0");
	DataManager::SetValue("tw_wlan_detail_saved", saved ? "1" : "0");
	DataManager::SetValue("tw_wlan_detail_out", out ? "1" : "0");
	DataManager::SetValue("tw_wlan_detail_status", status);
	DataManager::SetValue("tw_wlan_detail_signal", wlan_signal_text(level));
	DataManager::SetValue("tw_wlan_detail_security", security);
	DataManager::SetValue("tw_wlan_detail_band", wlan_band_text(band_flags));
	DataManager::SetValue("tw_wlan_detail_ip", (joined && !ip.empty()) ? ip : "—");
	DataManager::SetValue("tw_wlan_detail_mask", (joined && !mask.empty()) ? mask : "—");
	DataManager::SetValue("tw_wlan_detail_gateway", (joined && !gateway.empty()) ? gateway : "—");
}

static void wlan_remove_runtime_network(const std::string& target_ssid) {
	WlanCmdResult r = wlan_wpa({"list_networks"}, 2000);
	std::istringstream iss(r.out);
	std::string line;
	bool first = true;
	while (std::getline(iss, line)) {
		line = wlan_trim(line);
		if (line.empty())
			continue;
		if (first) {
			first = false;
			if (line.rfind("network id", 0) == 0 || line.find("ssid") != std::string::npos)
				continue;
		}
		std::vector<std::string> fields = wlan_split_tab(line);
		if (fields.size() < 2)
			continue;
		std::string id = wlan_trim(fields[0]);
		std::string ssid = wlan_decode_ssid(wlan_trim(fields[1]));
		if (target_ssid.empty() || ssid == target_ssid)
			wlan_wpa({"remove_network", id}, 1500);
	}
}

static int wlan_fail_notice(const std::string& notice, const std::string& ssid) {
	DataManager::SetValue("tw_wlan_password", "");
	DataManager::SetValue("tw_wlan_hidden_network", "0");
	WlanStatus st = wlan_read_status();
	wlan_apply_status(st, notice);
	(void)ssid;
	return -1;
}

static int wlan_power(bool on) {
	WlanStatus st = wlan_read_status();
	if (on == st.enabled) {
		wlan_apply_status(st, "");
		return 0;
	}
	if (!on) {
		DataManager::SetValue("tw_wlan_notice", "正在关闭 Wi-Fi…");
		gui_forceRender();
		std::vector<pid_t> pids = wlan_pids("wpa_supplicant_recovery");
		for (size_t i = 0; i < pids.size(); i++)
			kill(pids[i], SIGTERM);
		pids = wlan_pids("dhcpcd");
		for (size_t i = 0; i < pids.size(); i++)
			kill(pids[i], SIGTERM);
		usleep(300 * 1000);
		wlan_exec({"/system/bin/ifconfig", "wlan0", "down"}, 1500);
		SetWlanList(std::vector<GUIWlanList::WlanItem>());
		DataManager::SetValue("tw_wlan_nearby_count", "0");
		DataManager::SetValue("tw_wlan_list_update", std::to_string(++g_wlan_list_seq));
		g_wlan_last_scan_ms = 0;
		WlanStatus off;
		off.enabled = false;
		off.summary = "已关闭";
		wlan_apply_status(off, "");
		return 0;
	}
	DataManager::SetValue("tw_wlan_enabled", "1");
	DataManager::SetValue("tw_wlan_joined", "0");
	DataManager::SetValue("tw_wlan_summary", "正在开启…");
	DataManager::SetValue("tw_wlan_notice", "正在开启 Wi-Fi…");
	gui_forceRender();
	wlan_spawn_detached("/system/bin/init_wlan.sh");
	bool ready = false;
	for (int i = 0; i < 80; i++) {
		if (wlan_process_running("wpa_supplicant_recovery") && wlan_socket_ready()) {
			ready = true;
			break;
		}
		usleep(150 * 1000);
	}
	g_wlan_last_scan_ms = 0;
	WlanStatus s = wlan_read_status();
	if (!s.enabled || !ready) {
		s.enabled = s.enabled && ready;
		s.summary = s.enabled ? "未连接" : "已关闭";
		wlan_apply_status(s, s.enabled ? "" : "无法开启 Wi-Fi，请检查无线模块");
		return -1;
	}
	wlan_apply_status(s, "");
	wlan_scan_and_fill(s.joined ? s.ssid : "");
	return 0;
}

int GUIAction::wlanstart(std::string arg __unused) {
	return wlan_power(true);
}

int GUIAction::wlanstop(std::string arg __unused) {
	return wlan_power(false);
}

int GUIAction::wlantoggle(std::string arg __unused) {
	WlanStatus s = wlan_read_status();
	return wlan_power(!s.enabled);
}

int GUIAction::wlanscan(std::string arg __unused) {
	WlanStatus s = wlan_read_status();
	wlan_apply_status(s, "");
	if (s.enabled) {
		wlan_scan_and_fill(s.joined ? s.ssid : "");
	} else {
		SetWlanList(std::vector<GUIWlanList::WlanItem>());
		DataManager::SetValue("tw_wlan_nearby_count", "0");
		DataManager::SetValue("tw_wlan_list_update", std::to_string(++g_wlan_list_seq));
	}
	return 0;
}

int GUIAction::wlanrefresh(std::string arg __unused) {
	WlanStatus s = wlan_read_status();
	// Publish tw_wlan_enabled before scanning so the WLAN list widget's
	// condition is already true when tw_wlan_list_update arrives.
	wlan_apply_status(s, "");
	if (s.enabled) {
		long long now = wlan_now_ms();
		if (GetWlanList().empty() || now - g_wlan_last_scan_ms > 8000)
			wlan_scan_and_fill(s.joined ? s.ssid : "");
	} else {
		SetWlanList(std::vector<GUIWlanList::WlanItem>());
		DataManager::SetValue("tw_wlan_nearby_count", "0");
		DataManager::SetValue("tw_wlan_list_update", std::to_string(++g_wlan_list_seq));
		g_wlan_last_scan_ms = 0;
	}
	return 0;
}

int GUIAction::wlangetstatus(std::string arg __unused) {
	return wlanrefresh(arg);
}

int GUIAction::wlantest(std::string arg __unused) {
	return wlanrefresh(arg);
}

int GUIAction::wlanconnect(std::string arg __unused) {
	std::string ssid = DataManager::GetStrValue("tw_selected_wlan");
	std::string encryption = DataManager::GetStrValue("tw_selected_wlan_encryption");
	std::string password;
	DataManager::GetValue("tw_wlan_password", password);
	bool hidden = DataManager::GetIntValue("tw_wlan_hidden_network") != 0;

	WlanStatus pre = wlan_read_status();
	if (!pre.enabled)
		return wlan_fail_notice("Wi-Fi 未开启", ssid);
	if (ssid.empty())
		return wlan_fail_notice("请输入网络名称", ssid);
	if (encryption.empty())
		encryption = "WPA2";
	if (encryption == "WEP")
		return wlan_fail_notice("暂不支持 WEP 加密的网络", ssid);
	if (encryption != "Open") {
		if (password.size() < 8 || password.size() > 63)
			return wlan_fail_notice("请输入 8 到 63 位密码", ssid);
		for (size_t i = 0; i < password.size(); i++) {
			unsigned char c = (unsigned char)password[i];
			if (c < 0x20 || c == 0x7f)
				return wlan_fail_notice("密码包含不支持的字符", ssid);
		}
	}

	int level = atoi(DataManager::GetStrValue("tw_selected_wlan_level").c_str());
	int bands = atoi(DataManager::GetStrValue("tw_selected_wlan_band").c_str());
	std::string std_enc = DataManager::GetStrValue("tw_selected_wlan_encryption");
	if (std_enc.empty())
		std_enc = encryption;

	DataManager::SetValue("tw_wlan_notice", "");
	DataManager::SetValue("tw_wlan_joined", "1");
	DataManager::SetValue("tw_wlan_joined_ssid", ssid);
	DataManager::SetValue("tw_wlan_joined_status", "正在连接…");
	DataManager::SetValue("tw_wlan_joined_locked", encryption == "Open" ? "0" : "1");
	DataManager::SetValue("tw_wlan_joined_band", wlan_band_tag(bands));
	DataManager::SetValue("tw_wlan_joined_has_band", wlan_band_tag(bands).empty() ? "0" : "1");
	DataManager::SetValue("tw_wlan_signal_level", std::to_string(level));
	DataManager::SetValue("tw_wlan_summary", "正在连接…");
	gui_forceRender();

	wlan_remove_runtime_network("");
	WlanCmdResult add = wlan_wpa({"add_network"}, 3000);
	std::string net_id = wlan_trim(add.out);
	bool id_ok = !net_id.empty();
	for (size_t i = 0; id_ok && i < net_id.size(); i++) {
		if (net_id[i] < '0' || net_id[i] > '9')
			id_ok = false;
	}
	if (!id_ok) {
		wlan_remove_runtime_network(ssid);
		return wlan_fail_notice("无法创建 Wi-Fi 网络配置", ssid);
	}

	std::string key_mgmt = "WPA-PSK";
	if (encryption == "Open")
		key_mgmt = "NONE";
	else if (encryption == "WPA3")
		key_mgmt = "SAE";

	wlan_wpa({"set_network", net_id, "ssid", wlan_quote(ssid)}, 2500);
	wlan_wpa({"set_network", net_id, "key_mgmt", key_mgmt}, 2500);
	if (encryption != "Open")
		wlan_wpa({"set_network", net_id, "psk", wlan_quote(password)}, 2500);
	if (hidden)
		wlan_wpa({"set_network", net_id, "scan_ssid", "1"}, 2000);
	wlan_wpa({"enable_network", net_id}, 2500);

	bool completed = false;
	std::string state;
	for (int i = 0; i < 26; i++) {
		usleep(500 * 1000);
		WlanCmdResult sr = wlan_wpa({"status"}, 2000);
		std::map<std::string, std::string> kv = wlan_parse_kv(sr.out);
		state = kv["wpa_state"];
		if (state == "COMPLETED") {
			completed = true;
			break;
		}
		std::string stext = (state == "ASSOCIATING" || state == "ASSOCIATED" ||
				     state == "AUTHENTICATED" || state == "4WAY_HANDSHAKE" ||
				     state == "GROUP_HANDSHAKE" || state == "KEY_MGMT")
					    ? "正在连接…" : "正在连接…";
		DataManager::SetValue("tw_wlan_joined_status", stext);
		gui_forceRender();
	}
	if (!completed) {
		wlan_remove_runtime_network(ssid);
		wlan_wpa({"disconnect"}, 1500);
		WlanStatus st = wlan_read_status();
		st.joined = false;
		st.connected = false;
		st.ssid.clear();
		st.status_text.clear();
		st.summary = "未连接";
		wlan_apply_status(st, "连接失败：密码错误或信号不足");
		DataManager::SetValue("tw_wlan_password", "");
		DataManager::SetValue("tw_wlan_hidden_network", "0");
		return -1;
	}

	DataManager::SetValue("tw_wlan_joined_status", "正在获取 IP 地址");
	gui_forceRender();
	wlan_exec({"/system/bin/dhcpcd", "wlan0"}, 20000);
	std::string ip, mask;
	for (int i = 0; i < 20; i++) {
		wlan_parse_ifconfig(ip, mask);
		if (!ip.empty())
			break;
		usleep(250 * 1000);
	}

	wlan_save_credentials(ssid, key_mgmt, password, encryption);
	DataManager::SetValue("tw_wlan_password", "");
	DataManager::SetValue("tw_wlan_hidden_network", "0");
	WlanStatus st = wlan_read_status();
	std::string notice;
	if (!st.connected)
		notice = "已连接，但未能获取 IP 地址";
	wlan_apply_status(st, notice);
	g_wlan_last_scan_ms = 0;
	return 0;
}

int GUIAction::wlanjoineddetails(std::string arg __unused) {
	WlanStatus st = wlan_read_status();
	bool saved = false;
	std::vector<WlanSavedNet> saved_nets = wlan_read_saved();
	for (size_t i = 0; i < saved_nets.size(); i++) {
		if (saved_nets[i].ssid == st.ssid)
			saved = true;
	}
	int bands = st.band_flags;
	std::string sec = wlan_security_from_keymgmt(st.key_mgmt);
	std::vector<GUIWlanList::WlanItem> list = GetWlanList();
	for (size_t i = 0; i < list.size(); i++) {
		if (list[i].kind == 0 && list[i].ssid == st.ssid) {
			if (bands == 0)
				bands = list[i].band_flags;
			if (sec == "无" && !list[i].encryption.empty())
				sec = wlan_security_text(list[i].encryption);
			break;
		}
	}
	DataManager::SetValue("tw_selected_wlan", st.ssid);
	wlan_set_detail_vars(st.ssid, st.joined, saved, false, st.status_text, st.level,
			     sec, bands, st.ip, st.mask, st.gateway);
	gui_forceRender();
	return 0;
}

int GUIAction::wlaninfoselected(std::string arg __unused) {
	WlanStatus st = wlan_read_status();
	std::string ssid = DataManager::GetStrValue("tw_selected_wlan");
	std::string enc = DataManager::GetStrValue("tw_selected_wlan_encryption");
	int kind = atoi(DataManager::GetStrValue("tw_selected_wlan_kind").c_str());
	int level = atoi(DataManager::GetStrValue("tw_selected_wlan_level").c_str());
	int bands = atoi(DataManager::GetStrValue("tw_selected_wlan_band").c_str());
	bool saved = DataManager::GetStrValue("tw_selected_wlan_saved") == "1";
	if (!saved) {
		std::vector<WlanSavedNet> saved_nets = wlan_read_saved();
		for (size_t i = 0; i < saved_nets.size(); i++) {
			if (saved_nets[i].ssid == ssid)
				saved = true;
		}
	}
	bool joined = st.joined && st.ssid == ssid;
	int use_level = joined ? st.level : level;
	int use_bands = joined ? st.band_flags : bands;
	if (joined && bands != 0)
		use_bands |= bands;
	std::string sec = joined ? wlan_security_from_keymgmt(st.key_mgmt) : wlan_security_text(enc);
	if (joined && sec == "无" && !enc.empty())
		sec = wlan_security_text(enc);
	std::string status;
	if (joined)
		status = st.status_text;
	else if (kind == 2)
		status = "超出范围";
	else
		status = "未连接";
	wlan_set_detail_vars(ssid, joined, saved, kind == 2, status, use_level, sec,
			     use_bands, st.ip, st.mask, st.gateway);
	gui_forceRender();
	return 0;
}

int GUIAction::wlandisconnect(std::string arg __unused) {
	WlanStatus st = wlan_read_status();
	if (!st.network_id.empty())
		wlan_wpa({"disable_network", st.network_id}, 1500);
	wlan_wpa({"disconnect"}, 1500);
	std::vector<pid_t> pids = wlan_pids("dhcpcd");
	for (size_t i = 0; i < pids.size(); i++)
		kill(pids[i], SIGTERM);
	wlan_exec({"/system/bin/ifconfig", "wlan0", "0.0.0.0"}, 1500);
	usleep(150 * 1000);
	wlan_apply_status(wlan_read_status(), "");
	return 0;
}

int GUIAction::wlanforget(std::string arg __unused) {
	std::string ssid = DataManager::GetStrValue("tw_selected_wlan");
	if (ssid.empty())
		ssid = DataManager::GetStrValue("tw_wlan_detail_title");
	unlink("/persist/twrp/wpa_supplicant.conf");
	wlan_remove_runtime_network(ssid);
	WlanStatus st = wlan_read_status();
	if (!st.network_id.empty())
		wlan_wpa({"disable_network", st.network_id}, 1500);
	wlan_wpa({"disconnect"}, 1500);
	std::vector<pid_t> pids = wlan_pids("dhcpcd");
	for (size_t i = 0; i < pids.size(); i++)
		kill(pids[i], SIGTERM);
	wlan_exec({"/system/bin/ifconfig", "wlan0", "0.0.0.0"}, 1500);
	usleep(150 * 1000);
	wlan_apply_status(wlan_read_status(), "");
	return 0;
}
// ===== end NX819J Skyward WLAN UI backend =====
