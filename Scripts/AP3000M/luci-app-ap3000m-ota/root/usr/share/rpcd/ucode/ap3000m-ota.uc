'use strict';

import { popen, readfile, writefile, unlink, chmod } from 'fs';
import { cursor } from 'uci';

const CLI = '/usr/sbin/ap3000m-ota';
const POST_SCRIPT = '/etc/ap3000m-ota-post.sh';
const POST_LOG = '/etc/ap3000m-ota-post.log';
const MAX_SCRIPT_BYTES = 32768;

function run(args) {
	let p = popen(CLI + ' ' + args + ' 2>&1', 'r');
	if (!p)
		return { code: -1, output: '无法启动 OTA 命令' };
	let out = p.read('all') ?? '';
	let code = p.close();
	return { code: code, output: out };
}

function enabled() {
	let c = cursor();
	return c.get('ap3000m_ota', 'main', 'enabled') != '0';
}

function start(args) {
	if (!enabled())
		return { error: 'OTA 页面操作已关闭；仍可在命令行手动执行' };
	let r = run(args);
	if (r.code != 0 || trim(r.output) != 'started')
		return { error: trim(r.output) || '后台任务启动失败', started: false };
	return { started: true };
}

function valid_tag(tag) {
	return length(tag) > 0 && match(tag, /^[A-Za-z0-9._-]+$/);
}

function valid_mode(m) {
	return m == 'full' || m == 'custom' || m == 'wipe';
}

function valid_item(id) {
	return type(id) == 'string' && length(id) > 0 && length(id) <= 64 && match(id, /^[A-Za-z0-9._-]+$/);
}

function parse_json(s, fallback) {
	if (!s || length(trim(s)) == 0)
		return fallback;

	try {
		return json(s);
	}
	catch (e) {
		return fallback;
	}
}

function current_version() {
	let t = readfile('/etc/ap3000m-build.tag');

	return t ? trim(t) : null;
}

function normalize_script(raw) {
	if (type(raw) != 'string')
		return '';
	return replace(raw, /\r\n?/g, '\n');
}

function run_with_temp_script(subcmd, raw) {
	let content = normalize_script(raw);
	if (length(content) == 0)
		return { ok: false, error: '脚本内容为空' };
	if (length(content) > MAX_SCRIPT_BYTES)
		return { ok: false, error: '脚本体积超过 32KB 上限' };
	let tmp = '/tmp/ap3000m-ota-uc-' + subcmd + '.sh';
	if (!writefile(tmp, content))
		return { ok: false, error: '无法写入临时脚本文件' };
	let r = run(subcmd + ' ' + tmp);
	unlink(tmp);
	let parsed = parse_json(r.output, null);
	if (!parsed)
		return { ok: false, error: trim(r.output) || '脚本检查执行失败' };
	return parsed;
}

return {
	'luci.ap3000m_ota': {
		status: {
			call: function() {
				let st = parse_json(run('ui-status').output, null) ?? {};
				st['build_tag'] = current_version();
				return st;
			}
		},

		plugins: {
			call: function() {
				let list = parse_json(run('scan-plugins').output, null);
				if (!list)
					return { error: '无法扫描已安装插件列表', plugins: [] };
				return { plugins: list };
			}
		},

		preflight: {
			args: { tag: '', mode: '' },
			call: function(req) {
				let tag = req.args.tag ?? '';
				let mode = req.args.mode ?? '';
				if (tag != '' && !valid_tag(tag))
					return { error: '非法版本号' };
				if (mode != '' && !valid_mode(mode))
					return { error: '非法保留模式' };
				let args = 'preflight' + (tag ? ' --tag ' + tag : '') + (mode ? ' --mode ' + mode : '');
				let r = run(args);
				let parsed = parse_json(r.output, null);
				if (!parsed)
					return { error: trim(r.output) || '刷前检查无输出' };
				return parsed;
			}
		},

		check: {
			call: function() {
				if (!enabled())
					return { error: 'OTA 页面操作已关闭' };
				let result = run('check --json');
				let raw = result.output;
				let r = result.code == 0 ? parse_json(raw, null) : null;

				if (!r)
					return { error: raw ? trim(raw) : '检查失败：无输出（检查 DNS / 网络）' };

				return r;
			}
		},

		download: {
			args: { tag: '' },
			call: function(req) {
				let tag = req.args.tag ?? '';
				if (tag != '' && !valid_tag(tag))
					return { error: '非法版本号' };
				return start('download --background' + (tag ? ' --tag ' + tag : ''));
			}
		},

		upgrade: {
			args: { keep: true, tag: '', mode: '' },
			call: function(req) {
				let mode = req.args.mode ?? '';
				let flag;
				if (mode != '') {
					if (!valid_mode(mode))
						return { error: '非法保留模式' };
					flag = '--mode ' + mode;
				}
				else {
					flag = (req.args.keep == true) ? '--keep' : '--wipe';
				}
				let tag = req.args.tag ?? '';
				if (tag != '' && !valid_tag(tag))
					return { error: '非法版本号' };
				return start('upgrade --background ' + flag + ' --yes' + (tag ? ' --tag ' + tag : ''));
			}
		},

		/* 指定版本（回滚）：只允许 tag 形状，防止把参数拼进 shell */
		upgrade_tag: {
			args: { tag: '', keep: true, mode: '' },
			call: function(req) {
				let tag = req.args.tag ?? '';

				if (!valid_tag(tag))
					return { error: '非法版本号' };

				let mode = req.args.mode ?? '';
				let flag;
				if (mode != '') {
					if (!valid_mode(mode))
						return { error: '非法保留模式' };
					flag = '--mode ' + mode;
				}
				else {
					flag = (req.args.keep == true) ? '--keep' : '--wipe';
				}
				return start('upgrade --background --tag ' + tag + ' ' + flag + ' --yes');
			}
		},

		set_settings: {
			args: { keep_config: true, use_mirror: true },
			call: function(req) {
				let c = cursor();
				c.set('ap3000m_ota', 'main', 'keep_config', req.args.keep_config ? '1' : '0');
				c.set('ap3000m_ota', 'main', 'use_mirror', req.args.use_mirror ? '1' : '0');
				if (!req.args.keep_config) {
					c.set('ap3000m_ota', 'main', 'keep_mode', 'wipe');
				}
				else if (c.get('ap3000m_ota', 'main', 'keep_mode') == 'wipe') {
					c.set('ap3000m_ota', 'main', 'keep_mode', 'custom');
				}
				c.commit('ap3000m_ota');
				return {};
			}
		},

		save_keep: {
			args: { mode: '', items: [] },
			call: function(req) {
				if (!enabled())
					return { error: 'OTA 页面操作已关闭' };
				let mode = req.args.mode ?? 'custom';
				if (!valid_mode(mode))
					return { error: '非法保留模式' };
				let raw_items = req.args.items;
				let clean = [];
				if (type(raw_items) == 'array') {
					for (let i = 0; i < length(raw_items); i++) {
						if (!valid_item(raw_items[i]))
							return { error: '包含非法配置项名称' };
						push(clean, raw_items[i]);
					}
				}
				let c = cursor();
				c.set('ap3000m_ota', 'main', 'keep_mode', mode);
				c.set('ap3000m_ota', 'main', 'keep_config', mode == 'wipe' ? '0' : '1');
				c.set('ap3000m_ota', 'main', 'keep_items_set', '1');
				c.delete('ap3000m_ota', 'main', 'keep_item');
				if (length(clean) > 0)
					c.set('ap3000m_ota', 'main', 'keep_item', clean);
				c.commit('ap3000m_ota');
				return { ok: true, mode: mode, count: length(clean) };
			}
		},

		script_get: {
			call: function() {
				let c = cursor();
				let en = c.get('ap3000m_ota', 'main', 'post_script_enable') == '1';
				let content = readfile(POST_SCRIPT) ?? '';
				let last_log = readfile(POST_LOG) ?? '';
				return { enabled: en, content: content, last_log: last_log };
			}
		},

		script_save: {
			args: { enabled: false, content: '' },
			call: function(req) {
				if (!enabled())
					return { error: 'OTA 页面操作已关闭' };
				let content = normalize_script(req.args.content ?? '');
				if (length(content) > MAX_SCRIPT_BYTES)
					return { ok: false, error: '脚本体积超过 32KB 上限' };
				let c = cursor();
				let en = req.args.enabled == true;
				if (length(trim(content)) == 0) {
					unlink(POST_SCRIPT);
					c.set('ap3000m_ota', 'main', 'post_script_enable', '0');
					c.commit('ap3000m_ota');
					return { ok: true, enabled: false, check: null };
				}
				if (!writefile(POST_SCRIPT, content))
					return { ok: false, error: '无法保存更新后脚本' };
				chmod(POST_SCRIPT, 448); /* 0700 */
				let chk = parse_json(run('script-check ' + POST_SCRIPT).output, null);
				if (en && chk && chk.syntax_ok != true) {
					c.set('ap3000m_ota', 'main', 'post_script_enable', '0');
					c.commit('ap3000m_ota');
					return { ok: false, error: '脚本存在语法错误，已保存草稿但未启用自动执行', enabled: false, check: chk };
				}
				c.set('ap3000m_ota', 'main', 'post_script_enable', en ? '1' : '0');
				c.commit('ap3000m_ota');
				return { ok: true, enabled: en, check: chk };
			}
		},

		script_check: {
			args: { content: '' },
			call: function(req) {
				if (!enabled())
					return { error: 'OTA 页面操作已关闭' };
				return run_with_temp_script('script-check', req.args.content ?? '');
			}
		},

		script_dryrun: {
			args: { content: '' },
			call: function(req) {
				if (!enabled())
					return { error: 'OTA 页面操作已关闭' };
				return run_with_temp_script('script-dryrun', req.args.content ?? '');
			}
		}
	}
};
