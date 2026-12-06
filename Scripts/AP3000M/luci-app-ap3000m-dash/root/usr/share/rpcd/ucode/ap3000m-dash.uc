'use strict';

import { readfile, popen, access } from 'fs';
import { cursor } from 'uci';

function trimStr(s) {
	return s ? trim(s) : '';
}

function readNum(path) {
	let raw = readfile(path);
	if (raw == null)
		return null;
	let n = int(trim(raw));
	return n;
}

function runCmd(cmd) {
	let fd = popen(cmd, 'r');
	if (!fd)
		return '';
	let out = fd.read('all') || '';
	fd.close();
	return out;
}

function readMemInfo() {
	let raw = readfile('/proc/meminfo') || '';
	let info = {};
	for (let line in split(raw, '\n')) {
		let m = match(line, /^(\w+):\s+(\d+)/);
		if (m)
			info[m[1]] = int(m[2]);
	}
	let total = info.MemTotal || 0;
	let avail = info.MemAvailable != null ? info.MemAvailable : ((info.MemFree || 0) + (info.Buffers || 0) + (info.Cached || 0));
	let used = total > avail ? total - avail : 0;
	return {
		total_kb: total,
		avail_kb: avail,
		used_kb: used,
		used_pct: total > 0 ? int((used * 100) / total) : 0
	};
}

function readCpuStat() {
	let raw = readfile('/proc/stat') || '';
	let first = split(raw, '\n')[0] || '';
	let parts = split(replace(trim(first), /\s+/g, ' '), ' ');
	if (parts[0] != 'cpu' || length(parts) < 5)
		return { total: 0, idle: 0 };
	let total = 0;
	for (let i = 1; i < length(parts); i++)
		total += int(parts[i]);
	let idle = int(parts[4]) + (length(parts) > 5 ? int(parts[5]) : 0);
	return { total, idle };
}

function readDiskOverlay() {
	let mount = access('/overlay') != null ? '/overlay' : '/';
	let out = runCmd(`df -Pk ${mount} 2>/dev/null || df -Pk / 2>/dev/null`);
	let lines = split(trimStr(out), '\n');
	if (length(lines) < 2)
		return { mount, total_kb: 0, used_kb: 0, avail_kb: 0, used_pct: 0 };
	let cols = split(replace(trim(lines[1]), /\s+/g, ' '), ' ');
	let total = int(cols[1] || 0);
	let used = int(cols[2] || 0);
	let avail = int(cols[3] || 0);
	return {
		mount,
		total_kb: total,
		used_kb: used,
		avail_kb: avail,
		used_pct: total > 0 ? int((used * 100) / total) : 0
	};
}

function readThermalAndFan() {
	let cpu_c = null;
	let wifi_c = null;
	let phy_c = null;
	let tz0 = readNum('/sys/class/thermal/thermal_zone0/temp');
	if (tz0 != null && tz0 > 0)
		cpu_c = tz0 > 1000 ? (tz0 / 1000.0) : tz0;
	for (let idx in [0, 1, 2, 3, 4, 5]) {
		let base = `/sys/class/hwmon/hwmon${idx}`;
		let name = trimStr(readfile(`${base}/name`));
		if (!name)
			continue;
		let t = readNum(`${base}/temp1_input`);
		if (t != null && t > 0) {
			let deg = t / 1000.0;
			if (index(name, 'mt7915') >= 0 && (wifi_c == null || deg > wifi_c))
				wifi_c = deg;
			else if (index(name, 'mdio') >= 0)
				phy_c = deg;
			else if (cpu_c == null && (index(name, 'cpu') >= 0 || index(name, 'coretemp') >= 0 || index(name, 'k10temp') >= 0 || index(name, 'soc') >= 0))
				cpu_c = deg;
		}
	}

	let has_zwrt_fan = access('/usr/bin/zwrt-fanctl', 'x') != null;
	let has_fan = has_zwrt_fan || access('/usr/bin/airpi-fanctl', 'x') != null;
	let pwm = has_fan ? readNum('/sys/class/hwmon/hwmon2/pwm1') : null;
	let fan_mode = 'auto';
	let fan_mode_cn = '智能';
	let fan_daemon = false;
	if (has_zwrt_fan) {
		let jraw = runCmd('/usr/bin/zwrt-fanctl status --json 2>/dev/null');
		try {
			let jst = json(jraw);
			if (jst && jst.fan) {
				if (jst.fan.duty != null)
					pwm = int(jst.fan.duty);
				fan_mode = jst.fan.mode_effective || (jst.config && jst.config.mode) || 'auto';
				fan_mode_cn = (fan_mode == 'auto') ? '智能' : (fan_mode == 'manual' ? '手动' : (fan_mode == 'crit_guard' ? '高温守护' : (fan_mode == 'selftest' ? '自检' : '兜底')));
				fan_daemon = !!jst.daemon_running;
			}
		} catch (e) {}
	} else if (has_fan) {
		let fout = runCmd('/usr/bin/airpi-fanctl status 2>/dev/null');
		for (let line in split(fout, '\n')) {
			let kv = split(trim(line), '=');
			if (length(kv) != 2)
				continue;
			if (kv[0] == 'fanspd' && kv[1] != 'na')
				pwm = int(kv[1]);
			else if (kv[0] == 'mode')
				fan_mode = kv[1];
			else if (kv[0] == 'mode_cn')
				fan_mode_cn = kv[1];
			else if (kv[0] == 'daemon')
				fan_daemon = (kv[1] == '1');
		}
	}
	return {
		cpu_c,
		wifi_c,
		phy_c,
		has_fan,
		fan_pwm: pwm,
		fan_pct: pwm != null ? int((pwm * 100 + 127) / 255) : null,
		fan_mode,
		fan_mode_cn,
		fan_daemon
	};
}

function detectDefaultRouteIface() {
	let raw = readfile('/proc/net/route') || '';
	for (let line in split(raw, '\n')) {
		let cols = split(replace(trim(line), /\s+/g, ' '), ' ');
		if (length(cols) >= 2 && cols[1] == '00000000' && cols[0] != 'Iface')
			return cols[0];
	}
	return '';
}

function readWanSummary(preferredDev) {
	let iface = preferredDev || '';
	let up = false;
	let proto = '';
	let ipv4 = '';
	let gateway = '';
	let raw = runCmd('ubus call network.interface.wan status 2>/dev/null');
	if (raw) {
		try {
			let st = json(raw);
			if (st) {
				up = !!st.up;
				proto = st.proto || '';
				if (!iface)
					iface = st.l3_device || st.device || '';
				if (st['ipv4-address'] && length(st['ipv4-address']) > 0)
					ipv4 = st['ipv4-address'][0].address || '';
				if (st.route) {
					for (let r in st.route) {
						if (r.target == '0.0.0.0' && r.nexthop) {
							gateway = r.nexthop;
							break;
						}
					}
				}
			}
		} catch (e) {}
	}
	if (!iface)
		iface = detectDefaultRouteIface() || 'eth0';
	return {
		iface,
		up,
		proto,
		ipv4,
		gateway,
		rx_bytes: readNum(`/sys/class/net/${iface}/statistics/rx_bytes`) || 0,
		tx_bytes: readNum(`/sys/class/net/${iface}/statistics/tx_bytes`) || 0,
		rx_errors: readNum(`/sys/class/net/${iface}/statistics/rx_errors`) || 0,
		tx_errors: readNum(`/sys/class/net/${iface}/statistics/tx_errors`) || 0
	};
}

function readFm350(dev) {
	let res = {
		available: false,
		active: false,
		operator: '',
		rat: '',
		band: '',
		bandwidth: '',
		rsrp: null,
		rsrq: null,
		sinr: null,
		overall: null,
		overall_grade: '',
		overall_level: 0,
		apn: '',
		ipv4: '',
		modem_c: null,
		firmware: '',
		usb_speed: trimStr(readfile('/sys/bus/usb/devices/2-1/speed')),
		usb_lpm: trimStr(readfile('/sys/bus/usb/devices/usb2/2-0:1.0/usb2-port1/usb3_lpm_permit')),
		rx_bytes: readNum(`/sys/class/net/${dev}/statistics/rx_bytes`) || 0,
		tx_bytes: readNum(`/sys/class/net/${dev}/statistics/tx_bytes`) || 0,
		rx_errors: readNum(`/sys/class/net/${dev}/statistics/rx_errors`) || 0,
		tx_errors: readNum(`/sys/class/net/${dev}/statistics/tx_errors`) || 0,
		iface: dev
	};

	if (access('/usr/sbin/fm350d', 'x') == null && access('/usr/bin/fm350d', 'x') == null)
		return res;

	let raw = runCmd('timeout 3 fm350d status 2>/dev/null');
	if (raw) {
		try {
			let parsed = json(raw);
			let st = parsed && parsed.status;
			if (st) {
				res.available = true;
				let sig = st.signal || {};
				let pdp = st.pdp || {};
				let info = st.info || {};
				let tmp = st.temperature || {};
				res.active = !!pdp.active;
				res.operator = sig.operator_name || sig.operator || '';
				res.rat = sig.rat || '';
				res.band = sig.band || '';
				res.bandwidth = sig.bandwidth || '';
				res.rsrp = sig.rsrp;
				res.rsrq = sig.rsrq;
				res.sinr = sig.sinr;
				res.overall = sig.overall;
				res.overall_grade = sig.overall_grade || '';
				res.overall_level = sig.overall_level || 0;
				res.apn = pdp.apn || '';
				res.ipv4 = pdp.ipv4 || '';
				res.modem_c = tmp.modem;
				res.firmware = info.firmware || '';
			}
		} catch (e) {}
	}
	return res;
}

function readClients() {
	let raw = readfile('/tmp/dhcp.leases') || '';
	let list = [];
	for (let line in split(raw, '\n')) {
		let t = trim(line);
		if (!t)
			continue;
		let p = split(replace(t, /\s+/g, ' '), ' ');
		if (length(p) >= 4) {
			push(list, {
				mac: p[1],
				ip: p[2],
				name: (p[3] && p[3] != '*') ? p[3] : p[2]
			});
		}
	}
	return list;
}

function readWifiSummary() {
	let u = cursor();
	let radios = [];
	u.foreach('wireless', 'wifi-iface', (s) => {
		if (s.disabled == '1')
			return;
		let dev = s.device || '';
		let band = u.get('wireless', dev, 'band') || '';
		push(radios, {
			ssid: s.ssid || '',
			band: band == '5g' ? '5 GHz' : (band == '2g' ? '2.4 GHz' : band),
			encryption: s.encryption || 'none'
		});
	});
	let sta_out = runCmd('for d in /sys/class/net/phy*-ap*; do [ -d "$d" ] && iw dev "${d##*/}" station dump 2>/dev/null; done | grep -c "^Station "');
	return {
		radios,
		stations: int(trimStr(sta_out) || 0)
	};
}

function readPortState(dev, label) {
	if (access(`/sys/class/net/${dev}`) == null)
		return null;
	let carrier = readNum(`/sys/class/net/${dev}/carrier`);
	let speed = readNum(`/sys/class/net/${dev}/speed`);
	let oper = trimStr(readfile(`/sys/class/net/${dev}/operstate`));
	return {
		dev,
		label,
		up: carrier == 1 || oper == 'up',
		speed: (speed != null && speed > 0) ? speed : 0
	};
}

function readPhysicalPorts() {
	let list = [];
	for (let spec in [ ['eth0', '2.5G LAN'], ['eth1', '1G WAN'], ['lan1', 'LAN1'], ['lan2', 'LAN2'], ['wan', 'WAN'] ]) {
		let p = readPortState(spec[0], spec[1]);
		if (p)
			push(list, p);
	}
	return list;
}

const methods = {
	summary: {
		call: function() {
			let u = cursor();
			let has_modem = access('/usr/sbin/fm350d', 'x') != null || access('/usr/bin/fm350d', 'x') != null;
			let has_zwrt_fan = access('/usr/share/luci/menu.d/luci-app-zwrt-fancontrol.json') != null || access('/usr/bin/zwrt-fanctl', 'x') != null;
			let has_fan = has_zwrt_fan || access('/usr/bin/airpi-fanctl', 'x') != null;
			let fan_path = has_zwrt_fan ? 'admin/status/zwrt-fancontrol' : 'admin/status/airpi-fancontrol';
			let has_zwrt_ota = access('/usr/share/luci/menu.d/luci-app-zwrt-ota.json') != null;
			let has_ota = has_zwrt_ota || access('/usr/share/luci/menu.d/luci-app-ap3000m-ota.json') != null;
			let ota_path = has_zwrt_ota ? 'admin/system/zwrt-ota' : 'admin/system/ap3000m-ota';
			let has_zwrt_turboacc = access('/usr/share/luci/menu.d/luci-app-zwrt-turboacc.json') != null;
			let has_turboacc = has_zwrt_turboacc || access('/usr/share/luci/menu.d/luci-app-turboacc.json') != null;
			let turboacc_path = has_zwrt_turboacc ? 'admin/network/zwrt-turboacc' : 'admin/network/turboacc';
			let has_openbox = access('/etc/init.d/openbox') != null;
			let fm_dev = has_modem ? (u.get('network', 'fm350', 'device') || 'eth2') : '';
			let wan = readWanSummary(fm_dev);
			let up_raw = trimStr(readfile('/proc/uptime'));
			let load_raw = trimStr(readfile('/proc/loadavg'));
			let load_parts = split(load_raw, ' ');
			let model = replace(trimStr(readfile('/tmp/sysinfo/model') || readfile('/proc/device-tree/model') || ''), /\x00/g, '') || 'OpenWrt';
			let arch = trimStr(runCmd('uname -m')) || '';

			let openbox_running = has_openbox && trimStr(runCmd('pgrep -f "openbox-panel" >/dev/null 2>&1 && echo 1 || echo 0')) == '1';
			let openbox_tun = access('/sys/class/net/openbox-tun') != null;

			let fastpath = u.get('turboacc', 'config', 'fastpath') || 'disabled';
			let hw_offload = u.get('turboacc', 'config', 'fastpath_fo_hw') == '1';
			let tcpcca = trimStr(readfile('/proc/sys/net/ipv4/tcp_congestion_control')) || 'cubic';
			let clients = readClients();

			return {
				ts: time(),
				capabilities: {
					modem: has_modem,
					fan: has_fan,
					fan_path,
					ota: has_ota,
					ota_path,
					turboacc: has_turboacc,
					turboacc_path,
					openbox: has_openbox
				},
				system: {
					hostname: trimStr(readfile('/proc/sys/kernel/hostname')) || 'Router',
					model,
					arch,
					kernel: trimStr(runCmd('uname -r')),
					build_tag: trimStr(readfile('/etc/ap3000m-build.tag')),
					uptime: int(split(up_raw, ' ')[0] || 0),
					load: [ load_parts[0] || '0.00', load_parts[1] || '0.00', load_parts[2] || '0.00' ],
					cpu: readCpuStat(),
					mem: readMemInfo(),
					disk: readDiskOverlay()
				},
				thermal: readThermalAndFan(),
				ports: readPhysicalPorts(),
				wan,
				fm350: readFm350(wan.iface),
				services: {
					openbox: openbox_running,
					openbox_tun,
					fastpath,
					hw_offload,
					tcpcca
				},
				wifi: readWifiSummary(),
				clients_count: length(clients),
				clients: slice(clients, 0, 8)
			};
		}
	}
};

return { 'luci.ap3000m_dash': methods };
