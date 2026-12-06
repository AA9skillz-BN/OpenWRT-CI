// SPDX-License-Identifier: MIT
// ZWRT LuCI theme server-side configuration & asset revision helper.

'use strict';

import { stat, lsdir } from 'fs';
import { cursor } from 'uci';

const WALLPAPER_DIR = '/www/luci-static/zwrt/wallpapers';
const WALLPAPER_URL_PREFIX = '/luci-static/zwrt/wallpapers/';

const VALID_MODES = { system: true, light: true, dark: true };
const VALID_ACCENTS = { blue: true, teal: true, violet: true, emerald: true, amber: true };
const VALID_EXTS = { jpg: true, jpeg: true, png: true, webp: true, gif: true };

function copyStr(v) {
	return '' + v;
}

function validMode(v) {
	if (type(v) == 'string' && VALID_MODES[v])
		return copyStr(v);
	return 'system';
}

function validAccent(v) {
	if (type(v) == 'string' && VALID_ACCENTS[v])
		return copyStr(v);
	return 'blue';
}

function clampOverlay(v) {
	let n = (type(v) == 'string' || type(v) == 'int' || type(v) == 'double') ? +v : 0.30;
	if (n != n)
		n = 0.30;
	if (n < 0.0)
		n = 0.0;
	if (n > 0.85)
		n = 0.85;
	return sprintf('%.2f', n);
}

function clampBlur(v) {
	let n = (type(v) == 'string' || type(v) == 'int' || type(v) == 'double') ? int(+v) : 14;
	if (n != n)
		n = 14;
	if (n < 0)
		n = 0;
	if (n > 32)
		n = 32;
	return sprintf('%d', n);
}

function validCustomUrl(u) {
	if (type(u) != 'string' || length(u) == 0 || length(u) > 512)
		return '';
	if (substr(u, 0, 8) != 'https://' && substr(u, 0, 7) != 'http://')
		return '';
	const bad = ['"', "'", ' ', '\\', '<', '>', '`', '\n', '\r', ';', '(', ')'];
	for (let i = 0; i < length(bad); i++) {
		if (index(u, bad[i]) > -1)
			return '';
	}
	return copyStr(u);
}

function validWallpaperName(name) {
	if (type(name) != 'string' || length(name) == 0 || length(name) > 128)
		return '';
	if (substr(name, 0, 1) == '.')
		return '';
	const bad = ['/', '\\', '..', '"', "'", ' ', '<', '>', '`', '\n', '\r', '?', '#', '%'];
	for (let i = 0; i < length(bad); i++) {
		if (index(name, bad[i]) > -1)
			return '';
	}
	const parts = split(name, '.');
	if (length(parts) < 2)
		return '';
	const ext = lc(parts[length(parts) - 1]);
	if (!VALID_EXTS[ext])
		return '';
	return copyStr(name);
}

function resolveLocalWallpaper(name) {
	const safe = validWallpaperName(name);
	if (!length(safe))
		return '';
	const st = stat(WALLPAPER_DIR + '/' + safe);
	if (!st || st.type != 'file')
		return '';
	return copyStr(WALLPAPER_URL_PREFIX + safe + '?v=' + sprintf('%d', st.mtime ?? 0));
}

function resolveSlot(fileName, customUrl) {
	const local = resolveLocalWallpaper(fileName);
	if (length(local))
		return local;
	return validCustomUrl(customUrl);
}

function getConfig() {
	let raw = {};
	try {
		const c = cursor();
		raw = c.get_all('zwrt', 'theme') ?? {};
	}
	catch (e) {
		raw = {};
	}

	const enabled = (raw.wallpaper_enabled != '0');
	const pcName = validWallpaperName(raw.pc_wallpaper ?? '');
	const mobileName = validWallpaperName(raw.mobile_wallpaper ?? '');
	const pcUrl = validCustomUrl(raw.pc_url ?? '');
	const mobileUrl = validCustomUrl(raw.mobile_url ?? '');

	return {
		mode: validMode(raw.mode ?? 'system'),
		accent: validAccent(raw.accent ?? 'blue'),
		wallpaper_enabled: enabled,
		overlay: clampOverlay(raw.overlay ?? '0.30'),
		blur: clampBlur(raw.blur ?? '14'),
		pc_wallpaper: pcName,
		pc_url: pcUrl,
		mobile_wallpaper: mobileName,
		mobile_url: mobileUrl,
		pc: enabled ? resolveSlot(pcName, pcUrl) : '',
		mobile: enabled ? resolveSlot(mobileName, mobileUrl) : ''
	};
}

function scanMtime(dir, skipName, acc) {
	const entries = lsdir(dir);
	if (!entries)
		return;
	for (let i = 0; i < length(entries); i++) {
		const name = entries[i];
		if (name == skipName)
			continue;
		const full = dir + '/' + name;
		const st = stat(full);
		if (!st)
			continue;
		if (st.type == 'directory') {
			scanMtime(full, '', acc);
		}
		else if (st.type == 'file') {
			acc.count++;
			const mt = st.mtime ?? 0;
			if (mt > acc.max)
				acc.max = mt;
		}
	}
}

function assetRev(media) {
	const acc = { max: 0, count: 0 };
	const base = (type(media) == 'string' && length(media) > 0)
		? ('/www' + media)
		: '/www/luci-static/zwrt';

	try {
		scanMtime(base, 'wallpapers', acc);
		const extras = [
			'/www/luci-static/resources/menu-zwrt.js',
			'/www/luci-static/resources/view/zwrt/settings.js'
		];
		for (let i = 0; i < length(extras); i++) {
			const st = stat(extras[i]);
			if (st && st.type == 'file') {
				acc.count++;
				const mt = st.mtime ?? 0;
				if (mt > acc.max)
					acc.max = mt;
			}
		}
	}
	catch (e) {
		return '1';
	}

	if (acc.max <= 0)
		return '1';
	return copyStr(sprintf('%x-%d', acc.max, acc.count));
}

export {
	WALLPAPER_DIR,
	WALLPAPER_URL_PREFIX,
	validMode,
	validAccent,
	clampOverlay,
	clampBlur,
	validCustomUrl,
	validWallpaperName,
	getConfig,
	assetRev
};
