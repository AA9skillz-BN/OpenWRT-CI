'use strict';
'require view';
'require poll';
'require rpc';

var callSummary = rpc.declare({
	object: 'luci.ap3000m_dash',
	method: 'summary',
	expect: {}
});

function loadDashCss() {
	if (document.getElementById('ap3000m-dash-styles'))
		return;
	var href = (typeof L !== 'undefined' && typeof L.resource === 'function')
		? L.resource('view/ap3000m-dash/overview.css')
		: '/luci-static/resources/view/ap3000m-dash/overview.css';
	var link = document.createElement('link');
	link.id = 'ap3000m-dash-styles';
	link.rel = 'stylesheet';
	link.href = href;
	document.head.appendChild(link);
}

function fmtBytes(b) {
	var n = Number(b || 0);
	if (n >= 1073741824) return (n / 1073741824).toFixed(2) + ' GB';
	if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MB';
	if (n >= 1024) return (n / 1024).toFixed(0) + ' KB';
	return n + ' B';
}

function fmtRate(bps) {
	var mbps = (Number(bps || 0) * 8) / 1000000;
	if (mbps >= 100) return mbps.toFixed(0) + ' Mbps';
	if (mbps >= 1) return mbps.toFixed(2) + ' Mbps';
	var kbps = (Number(bps || 0) * 8) / 1000;
	return kbps.toFixed(0) + ' Kbps';
}

function fmtUptime(sec) {
	var s = Math.max(0, Number(sec || 0));
	var d = Math.floor(s / 86400);
	var h = Math.floor((s % 86400) / 3600);
	var m = Math.floor((s % 3600) / 60);
	if (d > 0) return d + ' 天 ' + h + ' 小时 ' + m + ' 分';
	if (h > 0) return h + ' 小时 ' + m + ' 分';
	return m + ' 分钟';
}

function renderSparkline(svgWrap, rxHist, txHist) {
	var w = 320;
	var h = 70;
	var maxVal = 125000; // 1 Mbps floor for clean scale
	for (var i = 0; i < rxHist.length; i++) {
		if (rxHist[i] > maxVal) maxVal = rxHist[i];
		if (txHist[i] > maxVal) maxVal = txHist[i];
	}
	function points(arr) {
		var len = arr.length;
		if (len === 0) return '';
		var out = [];
		for (var j = 0; j < len; j++) {
			var x = len > 1 ? (j / (len - 1)) * w : w;
			var y = h - 4 - (Math.min(arr[j], maxVal) / maxVal) * (h - 10);
			out.push(x.toFixed(1) + ',' + y.toFixed(1));
		}
		return out.join(' ');
	}
	var rxPts = points(rxHist);
	var txPts = points(txHist);
	var rxArea = rxPts ? ('0,' + h + ' ' + rxPts + ' ' + w + ',' + h) : '';
	svgWrap.innerHTML =
		'<svg viewBox="0 0 ' + w + ' ' + h + '" preserveAspectRatio="none">' +
		'<defs>' +
		'<linearGradient id="apRxGrad" x1="0" y1="0" x2="0" y2="1">' +
		'<stop offset="0%" stop-color="var(--brand,#2563eb)" stop-opacity="0.28"/>' +
		'<stop offset="100%" stop-color="var(--brand,#2563eb)" stop-opacity="0.01"/>' +
		'</linearGradient>' +
		'</defs>' +
		(rxArea ? '<polygon points="' + rxArea + '" fill="url(#apRxGrad)"/>' : '') +
		(txPts ? '<polyline points="' + txPts + '" fill="none" stroke="var(--ok,#10b981)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" opacity="0.85"/>' : '') +
		(rxPts ? '<polyline points="' + rxPts + '" fill="none" stroke="var(--brand,#2563eb)" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>' : '') +
		'</svg>';
}

return view.extend({
	load: function() {
		return callSummary().catch(function() { return {}; });
	},

	render: function(initial) {
		loadDashCss();

		var prevCpu = null;
		var prevNet = null;
		var rxHist = [ 0, 0, 0, 0, 0, 0 ];
		var txHist = [ 0, 0, 0, 0, 0, 0 ];

		/* 1. Topology Hero */
		var heroTitle = E('h3', { 'class': 'dash-card-title' }, '网络总览');
		var statusPill = E('span', { 'class': 'dash-pill is-ok' }, '● 在线运行');
		var quickLinks = E('div', { 'class': 'dash-quick-links' });
		var topoUplinkIcon = E('div', { 'class': 'dash-node-icon is-ok' }, 'WAN');
		var topoCellTitle = E('div', { 'class': 'dash-node-title' }, '广域网上行');
		var topoCellSub = E('div', { 'class': 'dash-node-sub' }, '检测中…');
		var topoWire1Line = E('div', { 'class': 'dash-wire-line' });
		var topoWire1Label = E('div', { 'class': 'dash-wire-label' }, 'WAN');
		var topoRouterTitle = E('div', { 'class': 'dash-node-title' }, 'Router');
		var topoRouterSub = E('div', { 'class': 'dash-node-sub' }, '—');
		var topoLanWireLabel = E('div', { 'class': 'dash-wire-label' }, 'LAN / Wi-Fi');
		var topoLanTitle = E('div', { 'class': 'dash-node-title' }, 'Wi-Fi / LAN');
		var topoLanSub = E('div', { 'class': 'dash-node-sub' }, '0 台设备');

		var heroCard = E('div', { 'class': 'dash-card dash-hero' }, [
			E('div', { 'class': 'dash-hero-top' }, [
				E('div', { 'style': 'display:flex;align-items:center;gap:10px;flex-wrap:wrap' }, [
					heroTitle,
					statusPill
				]),
				quickLinks
			]),
			E('div', { 'class': 'dash-topo' }, [
				E('div', { 'class': 'dash-node' }, [
					topoUplinkIcon,
					E('div', { 'class': 'dash-node-text' }, [ topoCellTitle, topoCellSub ])
				]),
				E('div', { 'class': 'dash-wire' }, [ topoWire1Line, topoWire1Label ]),
				E('div', { 'class': 'dash-node' }, [
					E('div', { 'class': 'dash-node-icon' }, '⌘'),
					E('div', { 'class': 'dash-node-text' }, [ topoRouterTitle, topoRouterSub ])
				]),
				E('div', { 'class': 'dash-wire' }, [
					E('div', { 'class': 'dash-wire-line' }),
					topoLanWireLabel
				]),
				E('div', { 'class': 'dash-node' }, [
					E('div', { 'class': 'dash-node-icon is-ok' }, '◎'),
					E('div', { 'class': 'dash-node-text' }, [ topoLanTitle, topoLanSub ])
				])
			])
		]);

		/* 2. Uplink Card (5G Cellular OR Generic WAN) */
		var uplinkCardTitle = E('h3', { 'class': 'dash-card-title' }, '上行链路');
		var sigGradePill = E('span', { 'class': 'dash-pill is-ok' }, '—');
		var sigCarrier = E('div', { 'class': 'dash-5g-carrier' }, '检测中…');
		var sigSub = E('div', { 'class': 'dash-5g-sub' }, '正在读取网络状态…');
		var bars = [];
		var barHeights = [ 8, 12, 17, 22, 27 ];
		for (var b = 0; b < 5; b++) {
			bars.push(E('span', { 'class': 'dash-bar', 'style': 'height:' + barHeights[b] + 'px' }));
		}
		var barsWrap = E('div', { 'class': 'dash-bars', 'title': '信号强度' }, bars);
		var mK1 = E('div', { 'class': 'dash-metric-k' }, 'RSRP');
		var mK2 = E('div', { 'class': 'dash-metric-k' }, 'SINR');
		var mK3 = E('div', { 'class': 'dash-metric-k' }, 'RSRQ');
		var mK4 = E('div', { 'class': 'dash-metric-k' }, '模组温度');
		var mRsrp = E('div', { 'class': 'dash-metric-v' }, '—');
		var mSinr = E('div', { 'class': 'dash-metric-v' }, '—');
		var mRsrq = E('div', { 'class': 'dash-metric-v' }, '—');
		var mTemp = E('div', { 'class': 'dash-metric-v' }, '—');
		var sigChips = E('div', { 'class': 'dash-chips' });

		var cellCard = E('div', { 'class': 'dash-card' }, [
			E('div', { 'class': 'dash-card-head' }, [
				uplinkCardTitle,
				sigGradePill
			]),
			E('div', { 'class': 'dash-5g-top' }, [
				E('div', {}, [ sigCarrier, sigSub ]),
				barsWrap
			]),
			E('div', { 'class': 'dash-metrics' }, [
				E('div', { 'class': 'dash-metric' }, [ mK1, mRsrp ]),
				E('div', { 'class': 'dash-metric' }, [ mK2, mSinr ]),
				E('div', { 'class': 'dash-metric' }, [ mK3, mRsrq ]),
				E('div', { 'class': 'dash-metric' }, [ mK4, mTemp ])
			]),
			sigChips
		]);

		/* 3. Live Throughput & Services Card */
		var speedIfacePill = E('span', { 'class': 'dash-pill is-brand' }, 'WAN 实时');
		var rxRateEl = E('div', { 'class': 'dash-speed-val is-rx' }, '0 Kbps');
		var txRateEl = E('div', { 'class': 'dash-speed-val is-tx' }, '0 Kbps');
		var rxTotalEl = E('span', {}, '累计 0 MB');
		var txTotalEl = E('span', {}, '累计 0 MB');
		var sparkWrap = E('div', { 'class': 'dash-spark-wrap' });
		var svcPills = E('div', { 'class': 'dash-chips' });

		var speedCard = E('div', { 'class': 'dash-card' }, [
			E('div', { 'class': 'dash-card-head' }, [
				E('h3', { 'class': 'dash-card-title' }, '实时吞吐与加速'),
				speedIfacePill
			]),
			E('div', { 'class': 'dash-speed-row' }, [
				E('div', { 'class': 'dash-speed-box' }, [
					E('div', { 'class': 'dash-speed-label' }, [ E('span', {}, '↓ 下载速率'), rxTotalEl ]),
					rxRateEl
				]),
				E('div', { 'class': 'dash-speed-box' }, [
					E('div', { 'class': 'dash-speed-label' }, [ E('span', {}, '↑ 上传速率'), txTotalEl ]),
					txRateEl
				])
			]),
			sparkWrap,
			svcPills
		]);

		/* 4. Hardware & Thermal Card */
		var cpuVal = E('span', { 'class': 'dash-meter-val' }, '—');
		var cpuBar = E('div', { 'class': 'dash-meter-fill' });
		var memVal = E('span', { 'class': 'dash-meter-val' }, '—');
		var memBar = E('div', { 'class': 'dash-meter-fill is-ok' });
		var diskLabel = E('span', {}, '存储空间 (/overlay)');
		var diskVal = E('span', { 'class': 'dash-meter-val' }, '—');
		var diskBar = E('div', { 'class': 'dash-meter-fill' });
		var fanPill = E('span', { 'class': 'dash-pill is-brand' }, '');
		var thermalChips = E('div', { 'class': 'dash-chips', 'style': 'margin-top:12px' });

		var hwCard = E('div', { 'class': 'dash-card' }, [
			E('div', { 'class': 'dash-card-head' }, [
				E('h3', { 'class': 'dash-card-title' }, '硬件与散热'),
				fanPill
			]),
			E('div', { 'class': 'dash-meter-list' }, [
				E('div', {}, [
					E('div', { 'class': 'dash-meter-head' }, [ E('span', {}, 'CPU 占用'), cpuVal ]),
					E('div', { 'class': 'dash-meter-track' }, [ cpuBar ])
				]),
				E('div', {}, [
					E('div', { 'class': 'dash-meter-head' }, [ E('span', {}, '内存占用'), memVal ]),
					E('div', { 'class': 'dash-meter-track' }, [ memBar ])
				]),
				E('div', {}, [
					E('div', { 'class': 'dash-meter-head' }, [ diskLabel, diskVal ]),
					E('div', { 'class': 'dash-meter-track' }, [ diskBar ])
				])
			]),
			thermalChips
		]);

		/* 5. System & Wi-Fi Info Card */
		var sysArchPill = E('span', { 'class': 'dash-pill' }, 'OpenWrt');
		var sysKv = E('div', { 'class': 'dash-kv-list' });
		var sysCard = E('div', { 'class': 'dash-card' }, [
			E('div', { 'class': 'dash-card-head' }, [
				E('h3', { 'class': 'dash-card-title' }, '系统与无线'),
				sysArchPill
			]),
			sysKv
		]);

		/* 6. Active Clients Card */
		var clientPill = E('span', { 'class': 'dash-pill is-ok' }, '0 台');
		var clientList = E('div', { 'class': 'dash-client-list' });
		var clientCard = E('div', { 'class': 'dash-card' }, [
			E('div', { 'class': 'dash-card-head' }, [
				E('h3', { 'class': 'dash-card-title' }, '活跃终端'),
				clientPill
			]),
			clientList
		]);

		function update(d) {
			if (!d || !d.system)
				return;
			var sys = d.system;
			var caps = d.capabilities || {};
			var fm = d.fm350 || {};
			var wan = d.wan || {};
			var th = d.thermal || {};
			var sv = d.services || {};
			var wf = d.wifi || {};
			var hasModem = !!(caps.modem || fm.available);
			var netDev = hasModem ? fm : wan;

			/* Dynamic Hero Title & Quick Links */
			heroTitle.textContent = (sys.hostname || 'Router') + (hasModem ? ' 5G 网络总览' : ' 网络总览');
			quickLinks.innerHTML = '';
			if (caps.ota)
				quickLinks.appendChild(E('a', { 'class': 'dash-qlink', 'href': L.url('admin/system/ap3000m-ota') }, '固件 OTA'));
			if (hasModem)
				quickLinks.appendChild(E('a', { 'class': 'dash-qlink', 'href': L.url('admin/modem/fm350') }, 'FM350 5G'));
			if (caps.openbox)
				quickLinks.appendChild(E('a', { 'class': 'dash-qlink', 'href': L.url('admin/services/openbox') }, 'Open-Box'));
			if (caps.fan)
				quickLinks.appendChild(E('a', { 'class': 'dash-qlink', 'href': L.url('admin/status/airpi-fancontrol') }, '风扇温控'));
			quickLinks.appendChild(E('a', { 'class': 'dash-qlink', 'href': L.url('admin/network/network') }, '网络接口'));
			quickLinks.appendChild(E('a', { 'class': 'dash-qlink', 'href': L.url('admin/status/overview') }, '原生详览'));

			/* Topology */
			var online = hasModem ? (!!fm.active && !!fm.ipv4) : (!!wan.up || !!wan.ipv4);
			statusPill.className = 'dash-pill ' + (online ? 'is-ok' : 'is-warn');
			statusPill.textContent = hasModem ? (online ? '● 5G 在线运行' : '● 等待拨号') : (online ? '● WAN 已连接' : '● 等待联网');
			topoUplinkIcon.textContent = hasModem ? '5G' : 'WAN';
			topoUplinkIcon.className = 'dash-node-icon ' + (online ? 'is-ok' : '');
			if (hasModem) {
				topoCellTitle.textContent = (fm.operator || 'FM350-GL') + (fm.rat ? (' · ' + fm.rat) : '');
				topoCellSub.textContent = (fm.band ? (fm.band + (fm.bandwidth ? ' ' + fm.bandwidth : '') + ' · ') : '') + (fm.ipv4 || '未获取 IP');
				topoWire1Label.textContent = fm.usb_speed ? ('USB ' + fm.usb_speed + 'M') : (fm.iface || 'eth2');
			}
			else {
				topoCellTitle.textContent = 'WAN (' + (wan.proto ? String(wan.proto).toUpperCase() : 'DHCP') + ')';
				topoCellSub.textContent = wan.ipv4 || '未获取 IP';
				topoWire1Label.textContent = wan.iface || 'wan';
			}
			topoWire1Line.className = 'dash-wire-line' + (online ? '' : ' is-off');
			topoRouterTitle.textContent = sys.hostname || 'Router';
			topoRouterSub.textContent = '已运行 ' + fmtUptime(sys.uptime);
			var hasWifi = (wf.radios || []).length > 0;
			topoLanWireLabel.textContent = hasWifi ? 'Wi-Fi / LAN' : 'LAN';
			topoLanTitle.textContent = hasWifi ? 'Wi-Fi / LAN' : '内网 LAN';
			topoLanSub.textContent = (d.clients_count || 0) + ' 台租约' + (hasWifi ? (' · ' + (wf.stations || 0) + ' 无线在线') : '');

			/* Uplink Card: 5G Cellular OR Generic WAN */
			if (hasModem) {
				uplinkCardTitle.textContent = 'FM350-GL 蜂窝信号';
				barsWrap.style.display = '';
				sigCarrier.textContent = (fm.operator || 'FM350-GL') + (fm.rat ? (' ' + fm.rat) : '');
				sigSub.textContent = [ fm.band ? ('频段 ' + fm.band) : '', fm.bandwidth || '', fm.apn ? ('APN ' + fm.apn) : '' ].filter(Boolean).join(' · ') || '等待模组上报';
				var lvl = Number(fm.overall_level || 0);
				sigGradePill.className = 'dash-pill ' + (lvl >= 4 ? 'is-ok' : (lvl >= 2 ? 'is-warn' : 'is-err'));
				sigGradePill.textContent = fm.overall_grade ? (fm.overall_grade + (fm.overall != null ? (' · ' + Number(fm.overall).toFixed(0) + '分') : '')) : (online ? '已连接' : '离线');
				for (var i = 0; i < 5; i++)
					bars[i].classList.toggle('is-on', i < lvl);

				mK1.textContent = 'RSRP'; mK2.textContent = 'SINR'; mK3.textContent = 'RSRQ'; mK4.textContent = '模组温度';
				mRsrp.textContent = fm.rsrp != null ? (fm.rsrp + ' dBm') : '—';
				mSinr.textContent = fm.sinr != null ? (Number(fm.sinr).toFixed(1) + ' dB') : '—';
				mRsrq.textContent = fm.rsrq != null ? (Number(fm.rsrq).toFixed(1) + ' dB') : '—';
				mTemp.textContent = fm.modem_c != null ? (Number(fm.modem_c).toFixed(1) + ' °C') : '—';

				sigChips.innerHTML = '';
				if (fm.ipv4) sigChips.appendChild(E('span', { 'class': 'dash-chip' }, 'IP ' + fm.ipv4));
				if (fm.usb_speed) sigChips.appendChild(E('span', { 'class': 'dash-chip' }, 'USB3 ' + fm.usb_speed + 'M' + (fm.usb_lpm === '0' ? ' · U0锁' : '')));
				sigChips.appendChild(E('span', { 'class': 'dash-chip' }, '误码 ' + ((fm.rx_errors || 0) + (fm.tx_errors || 0))));
			}
			else {
				uplinkCardTitle.textContent = 'WAN 广域网上行';
				barsWrap.style.display = 'none';
				sigCarrier.textContent = wan.ipv4 || '未获取 IPv4';
				sigSub.textContent = [ '接口 ' + (wan.iface || '—'), wan.proto ? ('协议 ' + String(wan.proto).toUpperCase()) : '' ].filter(Boolean).join(' · ');
				sigGradePill.className = 'dash-pill ' + (online ? 'is-ok' : 'is-warn');
				sigGradePill.textContent = online ? '已连接' : '未连接';
				mK1.textContent = '物理接口'; mK2.textContent = '默认网关'; mK3.textContent = '累计下行'; mK4.textContent = '累计上行';
				mRsrp.textContent = wan.iface || '—';
				mSinr.textContent = wan.gateway || '—';
				mRsrq.textContent = fmtBytes(wan.rx_bytes);
				mTemp.textContent = fmtBytes(wan.tx_bytes);
				sigChips.innerHTML = '';
				sigChips.appendChild(E('span', { 'class': 'dash-chip' }, '误码 ' + ((wan.rx_errors || 0) + (wan.tx_errors || 0))));
			}

			/* Throughput & Sparkline */
			speedIfacePill.textContent = (netDev.iface || 'WAN') + ' 实时';
			var nowTs = Number(d.ts || (Date.now() / 1000));
			if (prevNet && nowTs > prevNet.ts) {
				var dt = Math.max(1, nowTs - prevNet.ts);
				var rxBps = Math.max(0, ((netDev.rx_bytes || 0) - prevNet.rx) / dt);
				var txBps = Math.max(0, ((netDev.tx_bytes || 0) - prevNet.tx) / dt);
				rxRateEl.textContent = fmtRate(rxBps);
				txRateEl.textContent = fmtRate(txBps);
				rxHist.push(rxBps);
				txHist.push(txBps);
				if (rxHist.length > 28) { rxHist.shift(); txHist.shift(); }
			}
			prevNet = { ts: nowTs, rx: netDev.rx_bytes || 0, tx: netDev.tx_bytes || 0 };
			rxTotalEl.textContent = '累计 ' + fmtBytes(netDev.rx_bytes);
			txTotalEl.textContent = '累计 ' + fmtBytes(netDev.tx_bytes);
			renderSparkline(sparkWrap, rxHist, txHist);

			svcPills.innerHTML = '';
			if (caps.openbox) {
				svcPills.appendChild(E('span', { 'class': 'dash-pill ' + (sv.openbox ? 'is-ok' : '') },
					'Open-Box ' + (sv.openbox ? (sv.openbox_tun ? '运行中 (TUN)' : '面板运行中') : '未启动')));
			}
			svcPills.appendChild(E('span', { 'class': 'dash-pill is-brand' },
				'TurboACC ' + (sv.fastpath === 'flow_offloading' ? (sv.hw_offload ? '硬件卸载' : '软件卸载') : '已关闭')));
			svcPills.appendChild(E('span', { 'class': 'dash-pill' }, 'TCP ' + String(sv.tcpcca || 'cubic').toUpperCase()));

			/* Hardware & Thermal */
			var cpuPct = 0;
			if (prevCpu && sys.cpu && sys.cpu.total > prevCpu.total) {
				var dtCpu = sys.cpu.total - prevCpu.total;
				var diCpu = sys.cpu.idle - prevCpu.idle;
				cpuPct = Math.max(0, Math.min(100, Math.round(((dtCpu - diCpu) * 100) / dtCpu)));
			}
			prevCpu = sys.cpu || prevCpu;
			cpuVal.textContent = cpuPct + '% · 负载 ' + (sys.load ? sys.load[0] : '0.00');
			cpuBar.style.width = cpuPct + '%';
			cpuBar.className = 'dash-meter-fill' + (cpuPct >= 80 ? ' is-warn' : '');

			var mem = sys.mem || {};
			memVal.textContent = (mem.used_pct || 0) + '% · 可用 ' + Math.round((mem.avail_kb || 0) / 1024) + ' MB';
			memBar.style.width = (mem.used_pct || 0) + '%';

			var disk = sys.disk || {};
			diskLabel.textContent = '存储空间 (' + (disk.mount || '/overlay') + ')';
			diskVal.textContent = (disk.used_pct || 0) + '% · 剩余 ' + (Number(disk.avail_kb || 0) / 1048576).toFixed(1) + ' GB';
			diskBar.style.width = (disk.used_pct || 0) + '%';

			if (th.has_fan || th.fan_pct != null) {
				fanPill.style.display = '';
				fanPill.textContent = '风扇 ' + (th.fan_mode_cn || '智能') + (th.fan_pct != null ? (' ' + th.fan_pct + '%') : '');
			}
			else {
				fanPill.style.display = 'none';
			}
			thermalChips.innerHTML = '';
			if (th.cpu_c != null) thermalChips.appendChild(E('span', { 'class': 'dash-chip' }, 'SoC ' + Number(th.cpu_c).toFixed(1) + '°C'));
			if (th.wifi_c != null) thermalChips.appendChild(E('span', { 'class': 'dash-chip' }, '无线 PHY ' + Number(th.wifi_c).toFixed(1) + '°C'));
			if (th.phy_c != null) thermalChips.appendChild(E('span', { 'class': 'dash-chip' }, '网口 PHY ' + Number(th.phy_c).toFixed(1) + '°C'));
			if (th.fan_pwm != null) thermalChips.appendChild(E('span', { 'class': 'dash-chip' }, 'PWM ' + th.fan_pwm + '/255'));

			/* System & Wi-Fi */
			sysArchPill.textContent = sys.arch || 'OpenWrt';
			var shortTag = (sys.build_tag || '—').replace(/^AP3000M-/, '');
			var wifiNames = (wf.radios || []).map(function(r) { return r.ssid + (r.band ? (' (' + r.band + ')') : ''); }).join(' / ') || '未启用';
			sysKv.innerHTML = '';
			var rows = [
				[ '设备型号', sys.model || 'OpenWrt' ],
				[ '固件版本', shortTag ],
				[ '内核版本', sys.kernel || '—' ],
				[ '在线时长', fmtUptime(sys.uptime) ],
				[ '系统负载', (sys.load || []).join(' / ') ]
			];
			if (hasWifi)
				rows.push([ 'Wi-Fi 广播', wifiNames ]);
			rows.forEach(function(pair) {
				sysKv.appendChild(E('div', { 'class': 'dash-kv' }, [
					E('span', { 'class': 'dash-kv-k' }, pair[0]),
					E('span', { 'class': 'dash-kv-v' }, pair[1])
				]));
			});

			/* Active Clients */
			var clients = d.clients || [];
			clientPill.textContent = (d.clients_count || clients.length) + ' 台';
			clientList.innerHTML = '';
			if (clients.length === 0) {
				clientList.appendChild(E('div', { 'style': 'font-size:12.5px;color:var(--text-muted,#64748b);padding:12px 0;text-align:center' }, '暂无 DHCP 活跃租约'));
			}
			else {
				clients.forEach(function(c) {
					clientList.appendChild(E('div', { 'class': 'dash-client-row', 'title': c.mac }, [
						E('span', { 'class': 'dash-client-name' }, c.name || c.ip),
						E('span', { 'class': 'dash-client-ip' }, c.ip)
					]));
				});
			}
		}

		update(initial);
		poll.add(function() {
			return callSummary().then(update);
		}, 3);

		return E('div', { 'class': 'dash-page' }, [
			heroCard,
			E('div', { 'class': 'dash-grid-2' }, [ cellCard, speedCard ]),
			E('div', { 'class': 'dash-grid-3' }, [ hwCard, sysCard, clientCard ])
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
