'use strict';
'require view';
'require rpc';
'require poll';
'require dom';

var callSummary = rpc.declare({
	object: 'luci.ap3000m_dash',
	method: 'summary',
	expect: {}
});

function fmtBytes(b) {
	var n = Number(b || 0);
	if (n < 1024) return n.toFixed(0) + ' B';
	if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
	if (n < 1073741824) return (n / 1048576).toFixed(1) + ' MB';
	return (n / 1073741824).toFixed(2) + ' GB';
}

function fmtRate(bps) {
	var bits = Number(bps || 0) * 8;
	if (bits < 1000) return bits.toFixed(0) + ' bps';
	if (bits < 1000000) return (bits / 1000).toFixed(1) + ' Kbps';
	if (bits < 1000000000) return (bits / 1000000).toFixed(2) + ' Mbps';
	return (bits / 1000000000).toFixed(2) + ' Gbps';
}

function fmtUptime(sec) {
	var s = Math.max(0, Number(sec || 0));
	var d = Math.floor(s / 86400);
	var h = Math.floor((s % 86400) / 3600);
	var m = Math.floor((s % 3600) / 60);
	if (d > 0) return d + '天 ' + h + '时 ' + m + '分';
	if (h > 0) return h + '小时 ' + m + '分';
	return m + '分钟';
}

function buildSmoothPath(vals, w, h, maxV) {
	if (!vals.length) return { line: '', area: '', lastX: 0, lastY: h - 4 };
	var step = w / Math.max(1, vals.length - 1);
	var pts = vals.map(function(v, i) {
		var x = i * step;
		var y = h - 6 - (Math.max(0, v) / maxV) * (h - 16);
		return [ x, y ];
	});
	var d = 'M' + pts[0][0].toFixed(1) + ',' + pts[0][1].toFixed(1);
	for (var i = 1; i < pts.length; i++) {
		var prev = pts[i - 1];
		var cur = pts[i];
		var cx = ((prev[0] + cur[0]) / 2).toFixed(1);
		d += ' C' + cx + ',' + prev[1].toFixed(1) + ' ' + cx + ',' + cur[1].toFixed(1) + ' ' + cur[0].toFixed(1) + ',' + cur[1].toFixed(1);
	}
	var last = pts[pts.length - 1];
	var area = d + ' L' + last[0].toFixed(1) + ',' + h + ' L0,' + h + ' Z';
	return { line: d, area: area, lastX: last[0], lastY: last[1] };
}

function renderScope(container, rxHist, txHist) {
	var w = 520, h = 82;
	var all = rxHist.concat(txHist);
	var maxV = Math.max(8192, Math.max.apply(null, all.length ? all : [ 0 ]) * 1.2);
	var rx = buildSmoothPath(rxHist, w, h, maxV);
	var tx = buildSmoothPath(txHist, w, h, maxV);

	container.innerHTML =
		'<svg viewBox="0 0 ' + w + ' ' + h + '" preserveAspectRatio="none">' +
		'<defs>' +
		'<linearGradient id="dtRxGrad" x1="0" y1="0" x2="0" y2="1">' +
		'<stop offset="0%" stop-color="var(--dt-brand,var(--brand,#0086bf))" stop-opacity="0.32"/>' +
		'<stop offset="100%" stop-color="var(--dt-brand,var(--brand,#0086bf))" stop-opacity="0.01"/>' +
		'</linearGradient>' +
		'<linearGradient id="dtTxGrad" x1="0" y1="0" x2="0" y2="1">' +
		'<stop offset="0%" stop-color="var(--dt-ok,var(--success,#10b981))" stop-opacity="0.26"/>' +
		'<stop offset="100%" stop-color="var(--dt-ok,var(--success,#10b981))" stop-opacity="0.01"/>' +
		'</linearGradient>' +
		'</defs>' +
		'<line x1="0" y1="22" x2="' + w + '" y2="22" stroke="var(--dt-border,var(--hairline))" stroke-dasharray="4 4"/>' +
		'<line x1="0" y1="50" x2="' + w + '" y2="50" stroke="var(--dt-border,var(--hairline))" stroke-dasharray="4 4"/>' +
		(rx.area ? '<path d="' + rx.area + '" fill="url(#dtRxGrad)"/>' : '') +
		(tx.area ? '<path d="' + tx.area + '" fill="url(#dtTxGrad)"/>' : '') +
		(rx.line ? '<path d="' + rx.line + '" fill="none" stroke="var(--dt-brand,var(--brand,#0086bf))" stroke-width="2.1" stroke-linecap="round"/>' : '') +
		(tx.line ? '<path d="' + tx.line + '" fill="none" stroke="var(--dt-ok,var(--success,#10b981))" stroke-width="1.8" stroke-linecap="round"/>' : '') +
		(rx.line ? '<circle cx="' + rx.lastX.toFixed(1) + '" cy="' + rx.lastY.toFixed(1) + '" r="3.2" fill="var(--dt-brand,var(--brand,#0086bf))"/>' : '') +
		(tx.line ? '<circle cx="' + tx.lastX.toFixed(1) + '" cy="' + tx.lastY.toFixed(1) + '" r="2.8" fill="var(--dt-ok,var(--success,#10b981))"/>' : '') +
		'</svg>';
}

function buildAntennaSvg(bx, by, angle, len) {
	return '' +
		'<g transform="translate(' + bx + ' ' + by + ') rotate(' + angle + ')">' +
		/* Knurled SMA barrel & swivel joint */
		'<ellipse cx="0" cy="3" rx="6.5" ry="3.4" fill="#475569" stroke="var(--dt-al-rim)" stroke-width="0.6"/>' +
		'<rect x="-4.5" y="-6" width="9" height="9" rx="2" fill="url(#dtAntGrad)" stroke="var(--dt-ant-hi)" stroke-width="0.6"/>' +
		'<circle cx="0" cy="-6" r="4.8" fill="#1e293b" stroke="var(--dt-ant-hi)" stroke-width="0.7"/>' +
		'<circle cx="0" cy="-6" r="1.6" fill="#94a3b8"/>' +
		/* Tapered CNC-matched folding paddle blade */
		'<path d="M-4.6,-8 L-6.8,-' + (len - 10) + ' Q-7.2,-' + len + ' 0,-' + len + ' Q7.2,-' + len + ' 6.8,-' + (len - 10) + ' L4.6,-8 Z" fill="url(#dtAntGrad)" stroke="var(--dt-ant-hi)" stroke-width="0.8"/>' +
		/* Machined edge chamfer highlight */
		'<line x1="-2.2" y1="-14" x2="-3.4" y2="-' + (len - 10) + '" stroke="var(--dt-ant-hi)" stroke-width="1" stroke-linecap="round"/>' +
		/* Subtle 5G antenna band notch */
		'<line x1="-4.5" y1="-' + Math.round(len * 0.72) + '" x2="4.5" y2="-' + Math.round(len * 0.72) + '" stroke="rgba(56,189,248,0.45)" stroke-width="1.1"/>' +
		'</g>';
}

function buildFanBladesSvg() {
	var out = '';
	for (var i = 0; i < 7; i++) {
		var deg = Math.round(i * (360 / 7));
		out += '<path d="M0,-6 C11,-12 24,-24 38,-14 C44,-9 40,3 24,5 C14,6 6,2 0,0 Z" fill="url(#dtBladeGrad)" transform="rotate(' + deg + ')"/>';
	}
	return out;
}

function buildChassisSvg(hasModem, hasFan) {
	var antennas = hasModem ? (
		buildAntennaSvg(134, 128, -16, 94) +
		buildAntennaSvg(186, 102, -6, 92) +
		buildAntennaSvg(274, 102, 6, 92) +
		buildAntennaSvg(326, 128, 16, 94)
	) : (
		buildAntennaSvg(160, 115, -12, 82) +
		buildAntennaSvg(300, 115, 12, 82)
	);

	var rfWaves = hasModem ? (
		'<g id="dt-rf-waves" transform="translate(230 28)">' +
		'<path class="dt-rf-arc" d="M-28,12 Q0,-6 28,12" fill="none" stroke="var(--dt-ok,var(--success,#10b981))" stroke-width="1.6" stroke-linecap="round" opacity="0.65"/>' +
		'<path class="dt-rf-arc dt-rf-arc-2" d="M-44,6 Q0,-18 44,6" fill="none" stroke="var(--dt-brand,var(--brand,#0086bf))" stroke-width="1.4" stroke-linecap="round" opacity="0.45"/>' +
		'</g>'
	) : '';

	/* Parallel CNC milled cooling fins on left & right wings of top surface */
	var fins = '';
	for (var f = -4; f <= 4; f++) {
		if (Math.abs(f) <= 1) continue;
		var off = f * 18;
		var x1 = 176 + off;
		var y1 = 125 - off * 0.5;
		var x2 = 284 + off;
		var y2 = 179 - off * 0.5;
		fins += '<line x1="' + x1 + '" y1="' + y1 + '" x2="' + x2 + '" y2="' + y2 + '" stroke="var(--dt-al-groove)" stroke-width="3.2" stroke-linecap="round"/>';
		fins += '<line x1="' + (x1 + 1) + '" y1="' + (y1 - 1) + '" x2="' + (x2 + 1) + '" y2="' + (y2 - 1) + '" stroke="var(--dt-al-rim)" stroke-width="0.7" opacity="0.55" stroke-linecap="round"/>';
	}

	var fanBay = hasFan ? (
		'<g transform="translate(230 152) scale(1 0.52)">' +
		/* Machined recessed circular chamber */
		'<circle cx="0" cy="0" r="50" fill="var(--dt-chamber)" stroke="var(--dt-al-rim)" stroke-width="1.6"/>' +
		'<circle cx="0" cy="0" r="46" fill="none" stroke="rgba(0,0,0,0.5)" stroke-width="2"/>' +
		/* Live spinning 7-blade PWM rotor */
		'<g id="dt-fan-rotor" class="dt-fan-rotor">' + buildFanBladesSvg() + '</g>' +
		/* Concentric CNC machined grille rings & struts */
		'<circle cx="0" cy="0" r="39" fill="none" stroke="var(--dt-al-top-1)" stroke-width="1.8" opacity="0.75"/>' +
		'<circle cx="0" cy="0" r="27" fill="none" stroke="var(--dt-al-top-1)" stroke-width="1.6" opacity="0.72"/>' +
		'<line x1="-47" y1="0" x2="47" y2="0" stroke="var(--dt-al-top-1)" stroke-width="1.5" opacity="0.6"/>' +
		'<line x1="0" y1="-47" x2="0" y2="47" stroke="var(--dt-al-top-1)" stroke-width="1.5" opacity="0.6"/>' +
		/* Center aluminum rotor hub */
		'<circle cx="0" cy="0" r="13" fill="url(#dtTopGrad)" stroke="var(--dt-al-rim)" stroke-width="1.4"/>' +
		'<circle cx="0" cy="0" r="4.5" fill="var(--brand,#3b82f6)" opacity="0.85"/>' +
		'</g>'
	) : (
		'<g transform="translate(230 152) scale(1 0.52)">' +
		'<circle cx="0" cy="0" r="34" fill="none" stroke="var(--dt-al-rim)" stroke-width="1.5" opacity="0.55"/>' +
		'<circle cx="0" cy="0" r="14" fill="var(--brand,#3b82f6)" opacity="0.22"/>' +
		'</g>'
	);

	return '' +
		'<svg class="dt-model-svg" viewBox="0 0 460 296" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="AirPi AP3000M CNC Aluminum 5G CPE">' +
		'<defs>' +
		'<linearGradient id="dtTopGrad" x1="0%" y1="0%" x2="100%" y2="100%">' +
		'<stop offset="0%" stop-color="var(--dt-al-top-1)"/>' +
		'<stop offset="100%" stop-color="var(--dt-al-top-2)"/>' +
		'</linearGradient>' +
		'<linearGradient id="dtLeftGrad" x1="0%" y1="0%" x2="0%" y2="100%">' +
		'<stop offset="0%" stop-color="var(--dt-al-left-1)"/>' +
		'<stop offset="100%" stop-color="var(--dt-al-left-2)"/>' +
		'</linearGradient>' +
		'<linearGradient id="dtRightGrad" x1="0%" y1="0%" x2="0%" y2="100%">' +
		'<stop offset="0%" stop-color="var(--dt-al-right-1)"/>' +
		'<stop offset="100%" stop-color="var(--dt-al-right-2)"/>' +
		'</linearGradient>' +
		'<linearGradient id="dtAntGrad" x1="0%" y1="0%" x2="100%" y2="0%">' +
		'<stop offset="0%" stop-color="var(--dt-ant-1)"/>' +
		'<stop offset="100%" stop-color="var(--dt-ant-2)"/>' +
		'</linearGradient>' +
		'<linearGradient id="dtBladeGrad" x1="0%" y1="0%" x2="100%" y2="100%">' +
		'<stop offset="0%" stop-color="var(--dt-blade-1)"/>' +
		'<stop offset="100%" stop-color="var(--dt-blade-2)"/>' +
		'</linearGradient>' +
		'<radialGradient id="dtFloorGlow" cx="50%" cy="50%" r="50%">' +
		'<stop offset="0%" stop-color="var(--brand,#3b82f6)" stop-opacity="0.28"/>' +
		'<stop offset="100%" stop-color="var(--brand,#3b82f6)" stop-opacity="0"/>' +
		'</radialGradient>' +
		'<clipPath id="dtTopClip"><polygon points="230,90 356,152 230,214 104,152"/></clipPath>' +
		'</defs>' +

		/* Ambient studio floor aura */
		'<ellipse id="dt-floor-glow" cx="230" cy="238" rx="158" ry="44" fill="url(#dtFloorGlow)"/>' +

		/* Folding 5G / Wi-Fi 6 Paddle Antennas behind chassis */
		rfWaves +
		antennas +

		/* CNC Anodized Aluminum Main Chassis (2:1 Isometric) */
		/* Front-Left Face (LEDs + SIM + Cooling Intake) */
		'<polygon points="102,152 230,216 230,272 102,208" fill="url(#dtLeftGrad)" stroke="var(--dt-al-rim)" stroke-width="0.9"/>' +
		/* Front-Right Face (2.5G LAN + 1G WAN + USB-C PD I/O) */
		'<polygon points="230,216 358,152 358,208 230,272" fill="url(#dtRightGrad)" stroke="var(--dt-al-rim)" stroke-width="0.9"/>' +
		/* Top Machined Face */
		'<polygon points="230,88 358,152 230,216 102,152" fill="url(#dtTopGrad)" stroke="var(--dt-al-rim)" stroke-width="1.2"/>' +

		/* Machined CNC cooling fins clipped neatly inside top face */
		'<g clip-path="url(#dtTopClip)">' + fins + '</g>' +

		/* Center Isometric Spinning PWM Fan Grille */
		fanBay +

		/* Subtle CNC laser-etched badge on front-left top bevel */
		'<g transform="matrix(1 0.5 -1 0.5 174 180)">' +
		'<text x="0" y="0" font-size="8.5" font-weight="700" letter-spacing="1.6" fill="var(--dt-etch)" font-family="ui-monospace,monospace">AP3000M · CNC</text>' +
		'</g>' +

		/* Front-Left Face Hardware Details (projected on left face plane) */
		'<g transform="matrix(1 0.5 0 1 102 152)">' +
		/* Machined side intake vent slits */
		'<rect x="14" y="16" width="38" height="3.2" rx="1.6" fill="var(--dt-port-recess)" opacity="0.72"/>' +
		'<rect x="14" y="23" width="38" height="3.2" rx="1.6" fill="var(--dt-port-recess)" opacity="0.72"/>' +
		'<rect x="14" y="30" width="38" height="3.2" rx="1.6" fill="var(--dt-port-recess)" opacity="0.72"/>' +
		/* Internal M.2 5G light-pipe glow inside vent */
		'<rect id="dt-led-5g-bar" x="18" y="23.8" width="30" height="1.6" rx="0.8" fill="var(--dt-ok,var(--success,#10b981))" opacity="0.75"/>' +
		/* Micro-SIM tray slot + eject pinhole */
		'<rect x="62" y="22" width="20" height="6.5" rx="2" fill="none" stroke="var(--dt-al-rim)" stroke-width="0.8" opacity="0.6"/>' +
		'<circle cx="79" cy="25.2" r="1.1" fill="var(--dt-port-recess)"/>' +
		/* Live Physical Status LEDs: 2.4G (Amber), 5G (Cyan/White), 5G NR (Emerald) */
		'<circle id="dt-led-2g" cx="94" cy="24" r="2.6" fill="#f59e0b"/>' +
		'<circle id="dt-led-5g" cx="104" cy="24" r="2.6" fill="#38bdf8"/>' +
		'<circle id="dt-led-nr" cx="114" cy="24" r="2.8" fill="#10b981"/>' +
		'<text x="90" y="37" font-size="6.2" font-weight="600" fill="var(--dt-etch)" font-family="ui-monospace,monospace">2G 5G NR</text>' +
		/* Bottom machined corner screw */
		'<circle cx="8" cy="48" r="2.1" fill="var(--dt-port-recess)" stroke="var(--dt-al-rim)" stroke-width="0.5" opacity="0.6"/>' +
		'</g>' +

		/* Front-Right I/O Panel (projected flush on right face plane) */
		'<g transform="matrix(1 -0.5 0 1 230 216)">' +
		/* 2.5G LAN (eth0) RJ45 Port */
		'<rect x="14" y="13" width="28" height="23" rx="2.5" fill="var(--dt-port-recess)" stroke="var(--dt-al-rim)" stroke-width="0.85"/>' +
		'<rect x="18" y="17" width="20" height="14" rx="1" fill="#020617"/>' +
		'<line x1="21" y1="18" x2="21" y2="23" stroke="#eab308" stroke-width="1"/>' +
		'<line x1="25" y1="18" x2="25" y2="23" stroke="#eab308" stroke-width="1"/>' +
		'<line x1="29" y1="18" x2="29" y2="23" stroke="#eab308" stroke-width="1"/>' +
		'<line x1="33" y1="18" x2="33" y2="23" stroke="#eab308" stroke-width="1"/>' +
		'<rect id="dt-port-eth0-led" x="17" y="32" width="6" height="2.4" rx="1" fill="#475569"/>' +
		'<text x="17" y="45" font-size="6.5" font-weight="700" fill="var(--dt-etch)" font-family="ui-monospace,monospace">2.5G</text>' +

		/* 1G WAN (eth1) RJ45 Port */
		'<rect x="50" y="13" width="28" height="23" rx="2.5" fill="var(--dt-port-recess)" stroke="var(--dt-al-rim)" stroke-width="0.85"/>' +
		'<rect x="54" y="17" width="20" height="14" rx="1" fill="#020617"/>' +
		'<line x1="57" y1="18" x2="57" y2="23" stroke="#eab308" stroke-width="1"/>' +
		'<line x1="61" y1="18" x2="61" y2="23" stroke="#eab308" stroke-width="1"/>' +
		'<line x1="65" y1="18" x2="65" y2="23" stroke="#eab308" stroke-width="1"/>' +
		'<line x1="69" y1="18" x2="69" y2="23" stroke="#eab308" stroke-width="1"/>' +
		'<rect id="dt-port-eth1-led" x="53" y="32" width="6" height="2.4" rx="1" fill="#475569"/>' +
		'<text x="55" y="45" font-size="6.5" font-weight="700" fill="var(--dt-etch)" font-family="ui-monospace,monospace">WAN</text>' +

		/* USB-C PD Power Port */
		'<rect x="88" y="21" width="21" height="9" rx="4.5" fill="var(--dt-port-recess)" stroke="var(--dt-al-rim)" stroke-width="0.9"/>' +
		'<rect x="92" y="24.5" width="13" height="2" rx="1" fill="#94a3b8"/>' +
		'<circle cx="98.5" cy="15.5" r="1.8" fill="var(--ok,#10b981)"/>' +
		'<text x="90" y="41" font-size="6.2" font-weight="700" fill="var(--dt-etch)" font-family="ui-monospace,monospace">USB-C</text>' +

		/* Reset pinhole & corner screw */
		'<circle cx="117" cy="25.5" r="1.7" fill="var(--dt-port-recess)" stroke="var(--dt-al-rim)" stroke-width="0.5"/>' +
		'<circle cx="120" cy="48" r="2.1" fill="var(--dt-port-recess)" stroke="var(--dt-al-rim)" stroke-width="0.5" opacity="0.6"/>' +
		'</g>' +

		/* Crisp vertical front corner chamfer glint */
		'<line x1="230" y1="216" x2="230" y2="272" stroke="var(--dt-al-rim)" stroke-width="1.2" opacity="0.8"/>' +
		'</svg>';
}

function makeDonutGauge(title, initialSub, accentClass) {
	var r = 31;
	var c = 2 * Math.PI * r;
	var pctEl = E('div', { 'class': 'dt-gauge-pct' }, '0%');
	var subEl = E('div', { 'class': 'dt-gauge-sub' }, initialSub || '—');
	var ringWrap = E('div', { 'class': 'dt-gauge-ring' });
	ringWrap.innerHTML =
		'<svg viewBox="0 0 76 76">' +
		'<circle class="dt-gauge-bg" cx="38" cy="38" r="' + r + '"/>' +
		'<circle class="dt-gauge-fg ' + (accentClass || '') + '" cx="38" cy="38" r="' + r + '" stroke-dasharray="' + c.toFixed(1) + '" stroke-dashoffset="' + c.toFixed(1) + '"/>' +
		'</svg>';
	ringWrap.appendChild(pctEl);
	var fg = ringWrap.querySelector('.dt-gauge-fg');

	return {
		el: E('div', { 'class': 'dt-gauge' }, [
			ringWrap,
			E('div', { 'class': 'dt-gauge-name' }, title),
			subEl
		]),
		set: function(pct, subText, warnThreshold) {
			var p = Math.max(0, Math.min(100, Math.round(Number(pct || 0))));
			fg.setAttribute('stroke-dashoffset', (c * (1 - p / 100)).toFixed(1));
			var cls = 'dt-gauge-fg ' + (accentClass || '');
			if (p >= (warnThreshold || 85)) cls = 'dt-gauge-fg is-err';
			else if (p >= ((warnThreshold || 85) - 15)) cls = 'dt-gauge-fg is-warn';
			fg.setAttribute('class', cls);
			pctEl.textContent = p + '%';
			if (subText != null) subEl.textContent = subText;
		}
	};
}

function buildPhotoDigitalTwin(imgSrc) {
	/* ViewBox matches ap3000m-model.png exact 640x477 aspect ratio (1000 x 745.3) */
	var overlay =
		'<svg class="dt-photo-overlay" viewBox="0 0 1000 745" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">' +
		'<defs>' +
		'<radialGradient id="dtHaloPink"><stop offset="0%" stop-color="#f43f5e" stop-opacity="0.95"/><stop offset="100%" stop-color="#f43f5e" stop-opacity="0"/></radialGradient>' +
		'<radialGradient id="dtHaloBlue"><stop offset="0%" stop-color="#3b82f6" stop-opacity="0.95"/><stop offset="100%" stop-color="#3b82f6" stop-opacity="0"/></radialGradient>' +
		'<radialGradient id="dtHaloAmber"><stop offset="0%" stop-color="#facc15" stop-opacity="0.95"/><stop offset="100%" stop-color="#facc15" stop-opacity="0"/></radialGradient>' +
		'<radialGradient id="dtHaloWhite"><stop offset="0%" stop-color="#e0f2fe" stop-opacity="0.95"/><stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/></radialGradient>' +
		'<radialGradient id="dtHaloPort"><stop offset="0%" stop-color="#10b981" stop-opacity="0.92"/><stop offset="100%" stop-color="#10b981" stop-opacity="0"/></radialGradient>' +
		'<linearGradient id="dtVentGrad" x1="0%" y1="100%" x2="100%" y2="0%">' +
		'<stop offset="0%" stop-color="#38bdf8" stop-opacity="0"/>' +
		'<stop offset="50%" stop-color="#38bdf8" stop-opacity="0.75"/>' +
		'<stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>' +
		'</linearGradient>' +
		'</defs>' +

		/* Live breathing glow halos pinned to the 4 exact physical LEDs on the right CNC side */
		'<circle id="dt-halo-nr" class="dt-led-halo" cx="884.6" cy="398.1" r="17" fill="url(#dtHaloPink)"/>' +
		'<circle id="dt-halo-sys" class="dt-led-halo" cx="896.7" cy="379.7" r="17" fill="url(#dtHaloBlue)" style="animation-delay:.4s"/>' +
		'<circle id="dt-halo-2g" class="dt-led-halo" cx="909.9" cy="360.0" r="17" fill="url(#dtHaloAmber)" style="animation-delay:.8s"/>' +
		'<circle id="dt-halo-5g" class="dt-led-halo" cx="922.8" cy="339.6" r="17" fill="url(#dtHaloWhite)" style="animation-delay:1.2s"/>' +

		/* Subtle side exhaust vent thermal airflow shimmer driven by airpi-fanctl PWM */
		'<line id="dt-vent-glow" class="dt-vent-glow" x1="802" y1="615" x2="948" y2="412" stroke="url(#dtVentGrad)" stroke-width="5" stroke-linecap="round"/>' +

		/* Live RJ45 physical link LED halos on front-left titanium faceplate (hidden when unplugged) */
		'<circle id="dt-port-eth0-halo" class="dt-led-halo is-off" cx="238" cy="532" r="22" fill="url(#dtHaloPort)"/>' +
		'<circle id="dt-port-eth1-halo" class="dt-led-halo is-off" cx="422" cy="583" r="22" fill="url(#dtHaloPort)"/>' +
		'</svg>';

	return '' +
		'<div class="dt-photo-stage">' +
		'<div class="dt-photo-aura"></div>' +
		'<div class="dt-photo-frame">' +
		'<img class="dt-photo-img" src="' + imgSrc + '" alt="AirPi AP3000M CNC Aluminum 5G CPE">' +
		overlay +
		'</div>' +
		'</div>';
}

return view.extend({
	load: function() {
		return callSummary().catch(function() { return {}; });
	},

	render: function(initial) {
		if (!document.getElementById('ap3000m-dash-css')) {
			document.head.appendChild(E('link', {
				'id': 'ap3000m-dash-css',
				'rel': 'stylesheet',
				'href': L.resource('view/ap3000m-dash/overview.css') + '?v=6.0.0'
			}));
		}

		var prevCpu = null;
		var prevNet = null;
		var rxHist = [];
		var txHist = [];
		var initCaps = (initial && initial.capabilities) || {};
		var initSys = (initial && initial.system) || {};
		var initHasModem = !!(initCaps.modem || (initial && initial.fm350 && initial.fm350.available));
		var initHasFan = !!(initCaps.fan || (initial && initial.thermal && initial.thermal.has_fan));
		var isAp3000m = /ap3000m/i.test(String(initSys.model || '') + ' ' + String(initSys.hostname || '')) || initHasModem;

		/* ==================== Tier 1: Hardware Digital Twin Stage ==================== */
		var stageTitle = E('h2', { 'class': 'dt-stage-title' }, 'AirPi AP3000M');
		var liveBadge = E('span', { 'class': 'dt-live-badge' }, [
			E('span', { 'class': 'dt-live-dot' }),
			E('span', {}, '正在读取…')
		]);
		var uptimeTag = E('span', { 'class': 'dt-uptime-tag' }, '');
		var quickNav = E('div', { 'class': 'dt-quick-nav' });

		/* Left HUD: Uplink (5G or WAN) + Physical Ports */
		var uplinkKickerText = E('span', {}, '5G 蜂窝上行');
		var uplinkScoreEl = E('span', { 'class': 'dt-hud-accent' }, '—');
		var carrierEl = E('div', { 'class': 'dt-5g-carrier' }, 'FM350-GL');
		var carrierSubEl = E('div', { 'class': 'dt-5g-sub' }, '正在读取信号…');
		var bars = [];
		var barHeights = [ 6, 10, 14, 19, 24 ];
		for (var b = 0; b < 5; b++)
			bars.push(E('span', { 'class': 'dt-sig-bar', 'style': 'height:' + barHeights[b] + 'px' }));
		var barsWrap = E('div', { 'class': 'dt-sig-bars' }, bars);

		var rfK1 = E('div', { 'class': 'dt-rf-k' }, 'RSRP');
		var rfK2 = E('div', { 'class': 'dt-rf-k' }, 'SINR');
		var rfK3 = E('div', { 'class': 'dt-rf-k' }, 'RSRQ');
		var rfV1 = E('div', { 'class': 'dt-rf-v' }, '—');
		var rfV2 = E('div', { 'class': 'dt-rf-v' }, '—');
		var rfV3 = E('div', { 'class': 'dt-rf-v' }, '—');
		var uplinkMeta = E('div', { 'class': 'dt-meta-line' });
		var portList = E('div', { 'class': 'dt-port-list' });
		var portsStateEl = E('span', { 'class': 'dt-hud-accent is-brand' }, '实时链路');

		/* Center Hardware Model (Real AirPi AP3000M CNC Photo + Live Overlay, or Generic SVG for other models) */
		var modelHost = E('div', { 'class': 'dt-model-wrap' });
		if (isAp3000m) {
			modelHost.innerHTML = buildPhotoDigitalTwin(L.resource('view/ap3000m-dash/ap3000m-model.png') + '?v=1');
		} else {
			modelHost.innerHTML = buildChassisSvg(initHasModem, initHasFan);
		}
		var modelCaption = E('div', { 'class': 'dt-model-caption' }, isAp3000m ? 'AIRPI AP3000M · CNC 5G CPE' : 'Hardware Digital Twin');
		modelHost.appendChild(modelCaption);

		/* Right HUD: Thermal & Fan + Wireless & LAN */
		var fanStateEl = E('span', { 'class': 'dt-hud-accent is-brand' }, '—');
		var thermalGrid = E('div', { 'class': 'dt-thermal-grid' });
		var wifiCountEl = E('span', { 'class': 'dt-hud-accent' }, '0 在线');
		var wifiList = E('div', { 'class': 'dt-wifi-list' });

		var stage = E('section', { 'class': 'dt-stage' }, [
			E('div', { 'class': 'dt-stage-top' }, [
				E('div', { 'class': 'dt-stage-id' }, [ stageTitle, liveBadge, uptimeTag ]),
				quickNav
			]),
			E('div', { 'class': 'dt-stage-grid' }, [
				E('div', { 'class': 'dt-hud-col' }, [
					E('div', { 'class': 'dt-hud-block' }, [
						E('div', { 'class': 'dt-hud-kicker' }, [ uplinkKickerText, uplinkScoreEl ]),
						E('div', { 'class': 'dt-5g-headline' }, [
							E('div', {}, [ carrierEl, carrierSubEl ]),
							barsWrap
						]),
						E('div', { 'class': 'dt-rf-grid' }, [
							E('div', { 'class': 'dt-rf-cell' }, [ rfK1, rfV1 ]),
							E('div', { 'class': 'dt-rf-cell' }, [ rfK2, rfV2 ]),
							E('div', { 'class': 'dt-rf-cell' }, [ rfK3, rfV3 ])
						]),
						uplinkMeta
					]),
					E('div', { 'class': 'dt-hud-block' }, [
						E('div', { 'class': 'dt-hud-kicker' }, [ E('span', {}, '物理接口状态'), portsStateEl ]),
						portList
					])
				]),
				modelHost,
				E('div', { 'class': 'dt-hud-col' }, [
					E('div', { 'class': 'dt-hud-block' }, [
						E('div', { 'class': 'dt-hud-kicker' }, [ E('span', {}, '核心散热与风扇'), fanStateEl ]),
						thermalGrid
					]),
					E('div', { 'class': 'dt-hud-block' }, [
						E('div', { 'class': 'dt-hud-kicker' }, [ E('span', {}, '无线与局域网'), wifiCountEl ]),
						wifiList
					])
				])
			])
		]);

		/* ==================== Tier 2: Full-Width Telemetry Oscilloscope Ribbon ==================== */
		var rxRateEl = E('div', { 'class': 'dt-speed-num is-rx' }, '0 Kbps');
		var txRateEl = E('div', { 'class': 'dt-speed-num is-tx' }, '0 Kbps');
		var rxSumEl = E('div', { 'class': 'dt-speed-sum' }, '累计 0 MB');
		var txSumEl = E('div', { 'class': 'dt-speed-sum' }, '累计 0 MB');
		var scopeWrap = E('div', { 'class': 'dt-scope-wrap' });
		var railLeft = E('div', { 'class': 'dt-rail-group' });
		var railRight = E('div', { 'class': 'dt-rail-group' });

		var ribbon = E('section', { 'class': 'dt-ribbon' }, [
			E('div', { 'class': 'dt-ribbon-main' }, [
				E('div', { 'class': 'dt-speed-pair' }, [
					E('div', { 'class': 'dt-speed-col' }, [
						E('div', { 'class': 'dt-speed-tag' }, '↓ 实时下载'),
						rxRateEl,
						rxSumEl
					]),
					E('div', { 'class': 'dt-speed-col' }, [
						E('div', { 'class': 'dt-speed-tag' }, '↑ 实时上传'),
						txRateEl,
						txSumEl
					])
				]),
				scopeWrap
			]),
			E('div', { 'class': 'dt-status-rail' }, [ railLeft, railRight ])
		]);

		/* ==================== Tier 3: Minimalist 3-Column Hairline Console ==================== */
		var cpuGauge = makeDonutGauge('CPU', '负载 —', '');
		var memGauge = makeDonutGauge('内存', '可用 —', 'is-ok');
		var diskGauge = makeDonutGauge('存储', '剩余 —', 'is-violet');
		var clientsBadge = E('span', { 'class': 'dt-col-badge' }, '0 台');
		var clientsBox = E('div', { 'class': 'dt-clients' });
		var archBadge = E('span', { 'class': 'dt-col-badge' }, 'aarch64');
		var specsBox = E('div', { 'class': 'dt-specs' });

		var consoleBar = E('section', { 'class': 'dt-console' }, [
			E('div', { 'class': 'dt-col' }, [
				E('div', { 'class': 'dt-col-head' }, [
					E('h3', { 'class': 'dt-col-title' }, '系统资源'),
					E('span', { 'class': 'dt-col-badge' }, '实时采样')
				]),
				E('div', { 'class': 'dt-gauges' }, [ cpuGauge.el, memGauge.el, diskGauge.el ])
			]),
			E('div', { 'class': 'dt-col' }, [
				E('div', { 'class': 'dt-col-head' }, [
					E('h3', { 'class': 'dt-col-title' }, '活跃终端'),
					clientsBadge
				]),
				clientsBox
			]),
			E('div', { 'class': 'dt-col' }, [
				E('div', { 'class': 'dt-col-head' }, [
					E('h3', { 'class': 'dt-col-title' }, '设备铭牌'),
					archBadge
				]),
				specsBox
			])
		]);

		function update(d) {
			if (!d || !d.system) return;
			var sys = d.system;
			var caps = d.capabilities || {};
			var fm = d.fm350 || {};
			var wan = d.wan || {};
			var th = d.thermal || {};
			var sv = d.services || {};
			var wf = d.wifi || {};
			var ports = d.ports || [];
			var hasModem = !!(caps.modem || fm.available);
			var netDev = hasModem ? fm : wan;
			var online = hasModem ? (!!fm.active && !!fm.ipv4) : (!!wan.up || !!wan.ipv4);

			/* Stage Top Bar */
			stageTitle.textContent = sys.model || sys.hostname || 'Router';
			liveBadge.className = 'dt-live-badge' + (online ? '' : ' is-warn');
			liveBadge.lastChild.textContent = hasModem ? (online ? '5G NR 在线' : '等待拨号') : (online ? 'WAN 在线' : '等待联网');
			uptimeTag.textContent = '已运行 ' + fmtUptime(sys.uptime);

			quickNav.innerHTML = '';
			if (hasModem) quickNav.appendChild(E('a', { 'class': 'dt-qlink', 'href': L.url('admin/modem/fm350') }, 'FM350'));
			if (caps.openbox) quickNav.appendChild(E('a', { 'class': 'dt-qlink', 'href': L.url('admin/services/openbox') }, 'Open-Box'));
			if (caps.turboacc) quickNav.appendChild(E('a', { 'class': 'dt-qlink', 'href': L.url(caps.turboacc_path || 'admin/network/zwrt-turboacc') }, '加速'));
			if (caps.fan) quickNav.appendChild(E('a', { 'class': 'dt-qlink', 'href': L.url(caps.fan_path || 'admin/status/zwrt-fancontrol') }, '风扇'));
			if (caps.ota) quickNav.appendChild(E('a', { 'class': 'dt-qlink', 'href': L.url(caps.ota_path || 'admin/system/zwrt-ota') }, 'OTA'));
			quickNav.appendChild(E('a', { 'class': 'dt-qlink', 'href': L.url('admin/network/network') }, '接口'));
			quickNav.appendChild(E('a', { 'class': 'dt-qlink', 'href': L.url('admin/status/overview') }, '原生详览'));

			/* Drive Live Digital Twin Overlay (Photo LEDs/Vent/Ports + Fallback SVG) */
			var pwm = th.fan_pwm != null ? Number(th.fan_pwm) : 0;
			var fanDur = Math.max(0.45, 3.2 - (pwm / 255) * 2.75).toFixed(2) + 's';

			var ventGlow = modelHost.querySelector('#dt-vent-glow');
			if (ventGlow) {
				ventGlow.classList.toggle('is-stopped', pwm <= 5);
				if (pwm > 5) ventGlow.style.setProperty('--fan-dur', fanDur);
			}
			var rotor = modelHost.querySelector('#dt-fan-rotor');
			if (rotor) {
				rotor.classList.toggle('is-stopped', pwm <= 5);
				if (pwm > 5) rotor.style.setProperty('--fan-dur', fanDur);
			}
			var rfWaveGroup = modelHost.querySelector('#dt-rf-waves');
			if (rfWaveGroup)
				rfWaveGroup.classList.toggle('dt-rf-off', !online);

			var has2g = (wf.radios || []).some(function(r) { return r.band === '2.4 GHz'; });
			var has5g = (wf.radios || []).some(function(r) { return r.band === '5 GHz'; });

			var haloNr = modelHost.querySelector('#dt-halo-nr');
			var haloSys = modelHost.querySelector('#dt-halo-sys');
			var halo2g = modelHost.querySelector('#dt-halo-2g');
			var halo5g = modelHost.querySelector('#dt-halo-5g');
			if (haloNr) haloNr.classList.toggle('is-off', !online);
			if (haloSys) haloSys.classList.toggle('is-off', false);
			if (halo2g) halo2g.classList.toggle('is-off', !has2g);
			if (halo5g) halo5g.classList.toggle('is-off', !has5g);

			var ledNr = modelHost.querySelector('#dt-led-nr');
			var ledBar = modelHost.querySelector('#dt-led-5g-bar');
			if (ledNr) ledNr.setAttribute('fill', online ? '#10b981' : '#f59e0b');
			if (ledBar) ledBar.setAttribute('opacity', online ? '0.85' : '0.18');

			var led2g = modelHost.querySelector('#dt-led-2g');
			var led5g = modelHost.querySelector('#dt-led-5g');
			if (led2g) led2g.setAttribute('fill', has2g ? '#f59e0b' : '#475569');
			if (led5g) led5g.setAttribute('fill', has5g ? '#38bdf8' : '#475569');

			ports.forEach(function(p) {
				var pLed = modelHost.querySelector('#dt-port-' + p.dev + '-led');
				if (pLed) pLed.setAttribute('fill', p.up ? '#10b981' : '#475569');
				var pHalo = modelHost.querySelector('#dt-port-' + p.dev + '-halo');
				if (pHalo) pHalo.classList.toggle('is-off', !p.up);
			});

			/* Left HUD: 5G or WAN Uplink */
			if (hasModem) {
				uplinkKickerText.textContent = '5G 蜂窝上行';
				barsWrap.style.display = '';
				carrierEl.textContent = (fm.operator || 'FM350-GL') + (fm.rat ? (' · ' + fm.rat) : '');
				carrierSubEl.textContent = [ fm.band ? ('频段 ' + fm.band) : '', fm.bandwidth || '', fm.apn ? ('APN ' + fm.apn) : '' ].filter(Boolean).join(' · ') || '等待模组上报';
				var lvl = Number(fm.overall_level || 0);
				uplinkScoreEl.className = 'dt-hud-accent ' + (lvl >= 4 ? '' : (lvl >= 2 ? 'is-warn' : 'is-err'));
				uplinkScoreEl.textContent = fm.overall_grade ? (fm.overall_grade + (fm.overall != null ? (' · ' + Number(fm.overall).toFixed(0) + '分') : '')) : (online ? '已连接' : '离线');
				barsWrap.className = 'dt-sig-bars' + (lvl >= 4 ? '' : (lvl >= 2 ? ' is-warn' : ' is-err'));
				for (var i = 0; i < 5; i++)
					bars[i].classList.toggle('is-on', i < lvl);

				rfK1.textContent = 'RSRP'; rfK2.textContent = 'SINR'; rfK3.textContent = 'RSRQ';
				rfV1.textContent = fm.rsrp != null ? (fm.rsrp + ' dBm') : '—';
				rfV2.textContent = fm.sinr != null ? (Number(fm.sinr).toFixed(1) + ' dB') : '—';
				rfV3.textContent = fm.rsrq != null ? (Number(fm.rsrq).toFixed(1) + ' dB') : '—';

				uplinkMeta.innerHTML = '';
				if (fm.ipv4) uplinkMeta.appendChild(E('span', {}, [ 'IP ', E('strong', {}, fm.ipv4) ]));
				if (fm.usb_speed) uplinkMeta.appendChild(E('span', {}, [ 'USB3 ', E('strong', {}, fm.usb_speed + 'M' + (fm.usb_lpm === '0' ? ' U0' : '')) ]));
			} else {
				uplinkKickerText.textContent = 'WAN 广域网上行';
				barsWrap.style.display = 'none';
				carrierEl.textContent = wan.ipv4 || '未获取 IPv4';
				carrierSubEl.textContent = [ '接口 ' + (wan.iface || '—'), wan.proto ? String(wan.proto).toUpperCase() : '' ].filter(Boolean).join(' · ');
				uplinkScoreEl.className = 'dt-hud-accent ' + (online ? '' : 'is-warn');
				uplinkScoreEl.textContent = online ? '已连接' : '未连接';
				rfK1.textContent = '物理接口'; rfK2.textContent = '默认网关'; rfK3.textContent = '协议';
				rfV1.textContent = wan.iface || '—';
				rfV2.textContent = wan.gateway || '—';
				rfV3.textContent = wan.proto ? String(wan.proto).toUpperCase() : 'DHCP';
				uplinkMeta.innerHTML = '';
			}

			/* Left HUD: Physical Ports */
			portList.innerHTML = '';
			if (hasModem) {
				portList.appendChild(E('div', { 'class': 'dt-port-row' }, [
					E('span', { 'class': 'dt-port-name' }, [ E('span', { 'class': 'dt-port-dot' + (online ? ' is-up' : '') }), 'M.2 5G (' + (fm.iface || 'eth2') + ')' ]),
					E('span', { 'class': 'dt-port-val' + (online ? ' is-up' : '') }, online ? ((fm.usb_speed ? fm.usb_speed + 'M' : 'UP')) : '待机')
				]));
			}
			ports.forEach(function(p) {
				var spdText = p.up ? (p.speed >= 1000 ? ((p.speed / 1000).toFixed(p.speed % 1000 ? 1 : 0) + 'G') : (p.speed > 0 ? p.speed + 'M' : 'UP')) : '未插线';
				portList.appendChild(E('div', { 'class': 'dt-port-row' }, [
					E('span', { 'class': 'dt-port-name' }, [ E('span', { 'class': 'dt-port-dot' + (p.up ? ' is-up' : '') }), p.label + ' (' + p.dev + ')' ]),
					E('span', { 'class': 'dt-port-val' + (p.up ? ' is-up' : '') }, spdText)
				]));
			});

			/* Right HUD: Thermal & Fan */
			if (th.has_fan || th.fan_pct != null) {
				fanStateEl.textContent = (th.fan_mode_cn || '智能') + ' · ' + (th.fan_pct != null ? th.fan_pct + '%' : '—') + (th.fan_pwm != null ? (' (PWM ' + th.fan_pwm + ')') : '');
			} else {
				fanStateEl.textContent = '被动散热';
			}
			thermalGrid.innerHTML = '';
			var tItems = [];
			function tempClass(deg) {
				var v = Number(deg);
				if (v >= 72) return ' is-hot';
				if (v >= 62) return ' is-warm';
				if (v < 48) return ' is-cool';
				return '';
			}
			if (hasModem && fm.modem_c != null) tItems.push([ '5G 模组', Number(fm.modem_c).toFixed(1) + '°C', tempClass(fm.modem_c) ]);
			if (th.cpu_c != null) tItems.push([ 'SoC 核心', Number(th.cpu_c).toFixed(1) + '°C', tempClass(th.cpu_c) ]);
			if (th.wifi_c != null) tItems.push([ '无线 PHY', Number(th.wifi_c).toFixed(1) + '°C', tempClass(th.wifi_c) ]);
			if (th.phy_c != null) tItems.push([ '网口 PHY', Number(th.phy_c).toFixed(1) + '°C', tempClass(th.phy_c) ]);
			if (tItems.length % 2 === 1 && th.fan_pct != null) tItems.push([ '风扇占空', th.fan_pct + '%', '' ]);
			if (!tItems.length) tItems.push([ '温度传感', '正常', ' is-cool' ]);
			tItems.forEach(function(it) {
				thermalGrid.appendChild(E('div', { 'class': 'dt-thermal-item' + (it[2] || '') }, [
					E('span', {}, it[0]),
					E('strong', {}, it[1])
				]));
			});

			/* Right HUD: Wireless & LAN */
			var radios = wf.radios || [];
			wifiCountEl.textContent = (wf.stations || 0) + ' 无线 · ' + (d.clients_count || 0) + ' 租约';
			wifiList.innerHTML = '';
			if (radios.length) {
				radios.forEach(function(r) {
					var is5 = r.band === '5 GHz';
					wifiList.appendChild(E('div', { 'class': 'dt-wifi-row' }, [
						E('span', { 'class': 'dt-wifi-ssid' }, [
							E('span', { 'class': 'dt-led-pip ' + (is5 ? 'is-5g' : 'is-2g') }),
							r.ssid || 'Wi-Fi'
						]),
						E('span', { 'class': 'dt-wifi-band' }, r.band || 'Wi-Fi')
					]));
				});
			} else {
				wifiList.appendChild(E('div', { 'class': 'dt-wifi-row' }, [
					E('span', { 'class': 'dt-wifi-ssid' }, '仅限有线局域网'),
					E('span', { 'class': 'dt-wifi-band' }, 'LAN')
				]));
			}

			/* Tier 2: Oscilloscope Ribbon */
			var nowTs = Number(d.ts || (Date.now() / 1000));
			if (prevNet && nowTs > prevNet.ts) {
				var dt = Math.max(1, nowTs - prevNet.ts);
				var rxBps = Math.max(0, ((netDev.rx_bytes || 0) - prevNet.rx) / dt);
				var txBps = Math.max(0, ((netDev.tx_bytes || 0) - prevNet.tx) / dt);
				rxRateEl.textContent = fmtRate(rxBps);
				txRateEl.textContent = fmtRate(txBps);
				rxHist.push(rxBps);
				txHist.push(txBps);
				if (rxHist.length > 36) { rxHist.shift(); txHist.shift(); }
			}
			prevNet = { ts: nowTs, rx: netDev.rx_bytes || 0, tx: netDev.tx_bytes || 0 };
			rxSumEl.textContent = '累计 ' + fmtBytes(netDev.rx_bytes);
			txSumEl.textContent = '累计 ' + fmtBytes(netDev.tx_bytes);
			renderScope(scopeWrap, rxHist, txHist);

			railLeft.innerHTML = '';
			if (caps.openbox) {
				railLeft.appendChild(E('span', { 'class': 'dt-rail-item' }, [
					E('span', { 'class': 'dt-rail-dot' + (sv.openbox ? ' is-ok' : '') }),
					'Open-Box ' + (sv.openbox ? (sv.openbox_tun ? 'TUN 运行中' : '面板运行中') : '未启动')
				]));
			}
			railLeft.appendChild(E('span', { 'class': 'dt-rail-item' }, [
				E('span', { 'class': 'dt-rail-dot is-brand' }),
				'TurboACC ' + (sv.fastpath === 'flow_offloading' ? (sv.hw_offload ? '硬件卸载' : '软件卸载') : '已关闭')
			]));
			railLeft.appendChild(E('span', { 'class': 'dt-rail-item' }, [
				E('span', { 'class': 'dt-rail-dot is-ok' }),
				'TCP ' + String(sv.tcpcca || 'cubic').toUpperCase()
			]));

			railRight.innerHTML = '';
			railRight.appendChild(E('span', { 'class': 'dt-rail-item' }, '接口 ' + (netDev.iface || 'WAN')));
			railRight.appendChild(E('span', { 'class': 'dt-rail-item' }, '误码 ' + ((netDev.rx_errors || 0) + (netDev.tx_errors || 0))));

			/* Tier 3: Donut Gauges, Active Clients & Spec Sheet */
			var cpuPct = 0;
			if (prevCpu && sys.cpu && sys.cpu.total > prevCpu.total) {
				var dtCpu = sys.cpu.total - prevCpu.total;
				var diCpu = sys.cpu.idle - prevCpu.idle;
				cpuPct = Math.max(0, Math.min(100, Math.round(((dtCpu - diCpu) * 100) / dtCpu)));
			}
			prevCpu = sys.cpu || prevCpu;
			cpuGauge.set(cpuPct, '负载 ' + (sys.load ? sys.load[0] : '0.00'), 85);

			var mem = sys.mem || {};
			memGauge.set(mem.used_pct || 0, '可用 ' + Math.round((mem.avail_kb || 0) / 1024) + ' MB', 88);

			var disk = sys.disk || {};
			diskGauge.set(disk.used_pct || 0, '剩 ' + (Number(disk.avail_kb || 0) / 1048576).toFixed(1) + ' GB', 90);

			var clients = d.clients || [];
			clientsBadge.textContent = (d.clients_count || clients.length) + ' 台';
			clientsBox.innerHTML = '';
			if (!clients.length) {
				clientsBox.appendChild(E('div', { 'style': 'font-size:12px;color:var(--text-muted);padding:16px 0;text-align:center' }, '暂无 DHCP 活跃租约'));
			} else {
				clients.forEach(function(c) {
					clientsBox.appendChild(E('div', { 'class': 'dt-client-row', 'title': c.mac }, [
						E('span', { 'class': 'dt-client-left' }, [
							E('span', { 'class': 'dt-port-dot is-up' }),
							E('span', { 'class': 'dt-client-name' }, c.name || c.ip)
						]),
						E('span', { 'class': 'dt-client-ip' }, c.ip)
					]));
				});
			}

			archBadge.textContent = sys.arch || 'OpenWrt';
			var shortTag = (sys.build_tag || '—').replace(/^AP3000M-/, '');
			specsBox.innerHTML = '';
			[
				[ '设备型号', sys.model || 'OpenWrt' ],
				[ '内核版本', sys.kernel || '—' ],
				[ '固件版本', shortTag ],
				[ '系统负载', (sys.load || []).join(' / ') ],
				[ '存储挂载', disk.mount || '/overlay' ]
			].forEach(function(pair) {
				specsBox.appendChild(E('div', { 'class': 'dt-spec-row' }, [
					E('span', { 'class': 'dt-spec-k' }, pair[0]),
					E('span', { 'class': 'dt-spec-v' }, pair[1])
				]));
			});
		}

		update(initial);
		poll.add(function() {
			return callSummary().then(update);
		}, 3);

		return E('div', { 'class': 'dt-page' }, [ stage, ribbon, consoleBar ]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
