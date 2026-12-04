'use strict';
'require view';
'require poll';
'require rpc';
'require ui';

var callStatus = rpc.declare({ object: 'luci.ap3000m_ota', method: 'status', expect: {} });
var callPlugins = rpc.declare({ object: 'luci.ap3000m_ota', method: 'plugins', expect: {} });
var callPreflight = rpc.declare({ object: 'luci.ap3000m_ota', method: 'preflight', params: [ 'tag', 'mode' ], expect: {} });
var callCheck = rpc.declare({ object: 'luci.ap3000m_ota', method: 'check', expect: {} });
var callDownload = rpc.declare({ object: 'luci.ap3000m_ota', method: 'download', params: [ 'tag' ], expect: {} });
var callUpgrade = rpc.declare({ object: 'luci.ap3000m_ota', method: 'upgrade', params: [ 'keep', 'tag', 'mode' ], expect: {} });
var callUpgradeTag = rpc.declare({ object: 'luci.ap3000m_ota', method: 'upgrade_tag', params: [ 'tag', 'keep', 'mode' ], expect: {} });
var callSettings = rpc.declare({ object: 'luci.ap3000m_ota', method: 'set_settings', params: [ 'keep_config', 'use_mirror' ], expect: {} });
var callSaveKeep = rpc.declare({ object: 'luci.ap3000m_ota', method: 'save_keep', params: [ 'mode', 'items' ], expect: {} });
var callScriptGet = rpc.declare({ object: 'luci.ap3000m_ota', method: 'script_get', expect: {} });
var callScriptSave = rpc.declare({ object: 'luci.ap3000m_ota', method: 'script_save', params: [ 'enabled', 'content' ], expect: {} });
var callScriptCheck = rpc.declare({ object: 'luci.ap3000m_ota', method: 'script_check', params: [ 'content' ], expect: {} });
var callScriptDryrun = rpc.declare({ object: 'luci.ap3000m_ota', method: 'script_dryrun', params: [ 'content' ], expect: {} });

var SCRIPT_TEMPLATES = {
	openbox_tune: [
		'#!/bin/sh',
		'# 固件升级后首次开机自动应用 Open-Box 配套优化',
		'if [ -x /usr/sbin/ap3000m ]; then',
		'    /usr/sbin/ap3000m apply',
		'fi'
	].join('\n'),
	net_check: [
		'#!/bin/sh',
		'# 固件升级后首次开机记录 FM350 与网络状态',
		'echo "=== 升级后首次开机巡检 $(date) ==="',
		'[ -x /usr/sbin/ap3000m-net-tune ] && /usr/sbin/ap3000m-net-tune apply',
		'[ -x /usr/sbin/ap3000m ] && /usr/sbin/ap3000m status'
	].join('\n')
};

function mb(bytes) {
	return (Number(bytes || 0) / 1048576).toFixed(2) + ' MB';
}

function kbHuman(kb) {
	var n = Number(kb || 0);
	if (n >= 1024)
		return (n / 1024).toFixed(1) + ' MB';
	return n + ' KB';
}

function shortTag(tag, prefix) {
	if (!tag)
		return '—';
	return (prefix && tag.indexOf(prefix) === 0) ? tag.substring(prefix.length) : tag;
}

function fmtTime(epoch) {
	if (!epoch)
		return '';
	var d = new Date(Number(epoch) * 1000);
	return isNaN(d.getTime()) ? '' : d.toLocaleString();
}

function fmtLastResult(raw, prefix) {
	if (!raw)
		return null;
	var parts = String(raw).trim().split(/\s+/);
	if (parts[0] === 'success' && parts.length >= 3) {
		var t = fmtTime(parts[parts.length - 1]);
		return {
			ok: true,
			text: '上次升级成功：' + shortTag(parts[1], prefix) + (t ? '（' + t + '）' : '')
		};
	}
	if (parts[0] === 'failed' && parts.length >= 2) {
		var ts = fmtTime(parts[parts.length - 1]);
		var detail = parts.slice(1, ts ? -1 : parts.length).join(' ');
		return {
			ok: false,
			text: '上次升级异常：' + detail + (ts ? '（' + ts + '）' : '')
		};
	}
	return { ok: true, text: '上次升级结果：' + raw };
}

function modeLabel(mode) {
	if (mode === 'full') return '保存整份系统配置';
	if (mode === 'wipe') return '清空全部配置';
	return '手动选择插件配置';
}

function copyText(text, triggerEl, doneLabel) {
	if (!text)
		return;
	var orig = triggerEl ? triggerEl.textContent : '';
	function flash() {
		if (!triggerEl)
			return;
		triggerEl.textContent = doneLabel || '已复制';
		setTimeout(function() { triggerEl.textContent = orig; }, 1600);
	}
	if (navigator.clipboard && navigator.clipboard.writeText) {
		navigator.clipboard.writeText(text).then(flash).catch(function() {});
		return;
	}
	try {
		var ta = document.createElement('textarea');
		ta.value = text;
		ta.style.position = 'fixed';
		ta.style.opacity = '0';
		document.body.appendChild(ta);
		ta.select();
		document.execCommand('copy');
		document.body.removeChild(ta);
		flash();
	} catch (e) {}
}

function injectStyles() {
	if (document.getElementById('ap3000m-ota-styles'))
		return;
	var css = [
		'.ota-page{--ota-bg:var(--surface,rgba(127,127,127,.06));--ota-sub:var(--control-bg,rgba(127,127,127,.08));--ota-line:var(--hairline,rgba(127,127,127,.22));--ota-fg:var(--text,inherit);--ota-muted:var(--text-muted,rgba(127,127,127,.85));--ota-brand:var(--brand,#2563eb);--ota-on-brand:var(--on-brand,#fff);--ota-ok:#10b981;--ota-warn:#f59e0b;--ota-err:var(--danger,#dc2626);max-width:1060px;margin:0 auto;display:flex;flex-direction:column;gap:16px;color:var(--ota-fg);font-size:14px;line-height:1.5}',
		'.ota-card{background:var(--ota-bg);border:1px solid var(--ota-line);border-radius:16px;padding:20px;box-shadow:var(--app-shadow-md,0 2px 12px rgba(0,0,0,.04))}',
		'.ota-hero{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:16px;position:relative;overflow:hidden}',
		'.ota-hero::before{content:"";position:absolute;inset:0;pointer-events:none;background:radial-gradient(circle at 0% 0%,color-mix(in srgb,var(--ota-brand) 10%,transparent),transparent 52%)}',
		'.ota-hero-left{display:flex;align-items:center;gap:16px;min-width:0;flex:1 1 280px;position:relative}',
		'.ota-orb{width:52px;height:52px;border-radius:15px;display:flex;align-items:center;justify-content:center;flex-shrink:0;font-size:24px;font-weight:700;border:1px solid var(--ota-line);background:var(--ota-sub);transition:background .25s,color .25s,border-color .25s}',
		'.ota-orb.is-ok{color:var(--ota-ok);border-color:color-mix(in srgb,var(--ota-ok) 35%,transparent);background:color-mix(in srgb,var(--ota-ok) 12%,transparent)}',
		'.ota-orb.is-update{color:var(--ota-brand);border-color:color-mix(in srgb,var(--ota-brand) 40%,transparent);background:color-mix(in srgb,var(--ota-brand) 14%,transparent)}',
		'.ota-orb.is-busy{color:var(--ota-brand);border-color:color-mix(in srgb,var(--ota-brand) 45%,transparent);background:color-mix(in srgb,var(--ota-brand) 16%,transparent);animation:ota-pulse 1.6s ease-in-out infinite}',
		'.ota-orb.is-err{color:var(--ota-err);border-color:color-mix(in srgb,var(--ota-err) 40%,transparent);background:color-mix(in srgb,var(--ota-err) 12%,transparent)}',
		'@keyframes ota-pulse{0%,100%{transform:scale(1);opacity:1}50%{transform:scale(1.04);opacity:.78}}',
		'.ota-hero-text{min-width:0}',
		'.ota-title-row{display:flex;flex-wrap:wrap;align-items:center;gap:8px}',
		'.ota-title{margin:0;font-size:18px;font-weight:700;letter-spacing:-.01em}',
		'.ota-pill{display:inline-flex;align-items:center;gap:5px;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;border:1px solid var(--ota-line);background:var(--ota-sub);color:var(--ota-muted)}',
		'.ota-pill.is-ok{color:var(--ota-ok);border-color:color-mix(in srgb,var(--ota-ok) 35%,transparent);background:color-mix(in srgb,var(--ota-ok) 12%,transparent)}',
		'.ota-pill.is-update{color:var(--ota-brand);border-color:color-mix(in srgb,var(--ota-brand) 38%,transparent);background:color-mix(in srgb,var(--ota-brand) 12%,transparent)}',
		'.ota-pill.is-warn{color:var(--ota-warn);border-color:color-mix(in srgb,var(--ota-warn) 38%,transparent);background:color-mix(in srgb,var(--ota-warn) 12%,transparent)}',
		'.ota-pill.is-err{color:var(--ota-err);border-color:color-mix(in srgb,var(--ota-err) 38%,transparent);background:color-mix(in srgb,var(--ota-err) 12%,transparent)}',
		'.ota-sub{margin-top:4px;font-size:13px;color:var(--ota-muted);word-break:break-word}',
		'.ota-sub.is-err{color:var(--ota-err)}',
		'.ota-actions{display:flex;flex-wrap:wrap;align-items:center;gap:8px;position:relative}',
		'.ota-btn{appearance:none;border-radius:10px;padding:9px 15px;font-size:13px;font-weight:600;cursor:pointer;border:1px solid var(--ota-line);background:var(--ota-sub);color:var(--ota-fg);transition:transform .12s,opacity .15s,background .15s,border-color .15s;line-height:1.2}',
		'.ota-btn:hover:not(:disabled){opacity:.92;border-color:var(--ota-brand)}',
		'.ota-btn:active:not(:disabled){transform:translateY(1px)}',
		'.ota-btn:disabled{opacity:.42;cursor:not-allowed}',
		'.ota-btn-primary{background:var(--ota-brand);border-color:var(--ota-brand);color:var(--ota-on-brand)}',
		'.ota-btn-danger{color:var(--ota-err);border-color:color-mix(in srgb,var(--ota-err) 38%,transparent);background:color-mix(in srgb,var(--ota-err) 10%,transparent)}',
		'.ota-btn-danger:hover:not(:disabled){border-color:var(--ota-err);background:color-mix(in srgb,var(--ota-err) 16%,transparent)}',
		'.ota-btn-warn{color:var(--ota-warn);border-color:color-mix(in srgb,var(--ota-warn) 42%,transparent);background:color-mix(in srgb,var(--ota-warn) 10%,transparent)}',
		'.ota-btn-sm{padding:6px 12px;font-size:12px;border-radius:8px}',
		'.ota-compare{display:grid;grid-template-columns:1fr auto 1fr;gap:12px;align-items:stretch}',
		'.ota-ver-card{background:var(--ota-sub);border:1px solid var(--ota-line);border-radius:13px;padding:15px 16px;display:flex;flex-direction:column;justify-content:space-between;gap:8px;min-width:0}',
		'.ota-ver-head{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:12px;color:var(--ota-muted)}',
		'.ota-ver-main{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:15px;font-weight:700;word-break:break-all}',
		'.ota-ver-full{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;color:var(--ota-muted);word-break:break-all}',
		'.ota-meta-row{display:flex;flex-wrap:wrap;gap:6px;margin-top:2px}',
		'.ota-chip{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:6px;font-size:12px;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--ota-bg);border:1px solid var(--ota-line);color:var(--ota-muted)}',
		'.ota-chip-copy{cursor:pointer;color:var(--ota-fg)}',
		'.ota-chip-copy:hover{border-color:var(--ota-brand);color:var(--ota-brand)}',
		'.ota-arrow{display:flex;align-items:center;justify-content:center;color:var(--ota-muted);font-size:20px;padding:0 2px}',
		'.ota-steps{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:14px}',
		'.ota-step{display:flex;align-items:center;gap:8px;padding:8px 10px;border-radius:10px;background:var(--ota-sub);border:1px solid var(--ota-line);font-size:12px;color:var(--ota-muted);min-width:0}',
		'.ota-step-dot{width:20px;height:20px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:700;flex-shrink:0;border:1px solid var(--ota-line);background:var(--ota-bg)}',
		'.ota-step.is-done{color:var(--ota-fg);border-color:color-mix(in srgb,var(--ota-ok) 35%,transparent)}',
		'.ota-step.is-done .ota-step-dot{background:var(--ota-ok);border-color:var(--ota-ok);color:#fff}',
		'.ota-step.is-active{color:var(--ota-fg);border-color:color-mix(in srgb,var(--ota-brand) 48%,transparent);background:color-mix(in srgb,var(--ota-brand) 10%,transparent)}',
		'.ota-step.is-active .ota-step-dot{background:var(--ota-brand);border-color:var(--ota-brand);color:var(--ota-on-brand)}',
		'.ota-step.is-err{color:var(--ota-err);border-color:color-mix(in srgb,var(--ota-err) 40%,transparent)}',
		'.ota-step.is-err .ota-step-dot{background:var(--ota-err);border-color:var(--ota-err);color:#fff}',
		'.ota-prog-head{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:12px;color:var(--ota-muted);margin-bottom:6px}',
		'.ota-prog-track{height:8px;border-radius:999px;background:var(--ota-sub);border:1px solid var(--ota-line);overflow:hidden}',
		'.ota-prog-fill{height:100%;width:0%;border-radius:999px;background:linear-gradient(90deg,var(--ota-brand),color-mix(in srgb,var(--ota-brand) 65%,#38bdf8));transition:width .35s ease}',
		'.ota-sec-head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-bottom:12px}',
		'.ota-sec-title{margin:0;font-size:15px;font-weight:700}',
		'.ota-seg{display:inline-flex;padding:3px;border-radius:10px;background:var(--ota-sub);border:1px solid var(--ota-line);gap:3px}',
		'.ota-seg-btn{appearance:none;border:none;border-radius:8px;padding:6px 14px;font-size:12px;font-weight:600;cursor:pointer;background:transparent;color:var(--ota-muted);transition:background .15s,color .15s}',
		'.ota-seg-btn.is-active{background:var(--ota-brand);color:var(--ota-on-brand)}',
		'.ota-toolbar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;margin-bottom:12px;padding:10px 12px;border-radius:11px;background:var(--ota-sub);border:1px solid var(--ota-line);font-size:12px}',
		'.ota-plugin-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}',
		'.ota-plugin-item{display:flex;align-items:flex-start;gap:10px;padding:12px;border-radius:12px;background:var(--ota-sub);border:1px solid var(--ota-line);cursor:pointer;transition:border-color .15s,background .15s;min-width:0}',
		'.ota-plugin-item:hover{border-color:color-mix(in srgb,var(--ota-brand) 45%,transparent)}',
		'.ota-plugin-item.is-checked{border-color:color-mix(in srgb,var(--ota-brand) 55%,transparent);background:color-mix(in srgb,var(--ota-brand) 7%,var(--ota-sub))}',
		'.ota-plugin-item input[type="checkbox"]{margin-top:2px;width:16px;height:16px;accent-color:var(--ota-brand);flex-shrink:0;cursor:pointer}',
		'.ota-plugin-body{min-width:0;flex:1}',
		'.ota-plugin-top{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:6px}',
		'.ota-plugin-name{font-size:13px;font-weight:700}',
		'.ota-plugin-desc{font-size:12px;color:var(--ota-muted);margin-top:2px}',
		'.ota-path-list{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}',
		'.ota-path-tag{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:11px;padding:1px 6px;border-radius:5px;background:var(--ota-bg);border:1px solid var(--ota-line);color:var(--ota-muted);word-break:break-all}',
		'.ota-adv-grid{display:flex;flex-direction:column;gap:14px}',
		'.ota-adv-box{padding:14px 16px;border-radius:13px;background:var(--ota-sub);border:1px solid var(--ota-line);display:flex;flex-direction:column;gap:10px}',
		'.ota-textarea{width:100%;min-height:150px;box-sizing:border-box;padding:12px;border-radius:10px;border:1px solid var(--ota-line);background:var(--ota-bg);color:var(--ota-fg);font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px;line-height:1.55;resize:vertical}',
		'.ota-textarea:focus{outline:none;border-color:var(--ota-brand)}',
		'.ota-console{padding:11px 12px;border-radius:10px;border:1px solid var(--ota-line);background:var(--ota-bg);font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;white-space:pre-wrap;word-break:break-word;max-height:220px;overflow:auto}',
		'.ota-console.is-ok{border-color:color-mix(in srgb,var(--ota-ok) 40%,transparent)}',
		'.ota-console.is-err{border-color:color-mix(in srgb,var(--ota-err) 45%,transparent);color:var(--ota-err)}',
		'.ota-pf-list{display:flex;flex-direction:column;gap:8px}',
		'.ota-pf-row{display:flex;align-items:flex-start;gap:10px;padding:10px 12px;border-radius:11px;background:var(--ota-sub);border:1px solid var(--ota-line);font-size:12.5px}',
		'.ota-pf-row.is-block{border-color:color-mix(in srgb,var(--ota-err) 45%,transparent);background:color-mix(in srgb,var(--ota-err) 8%,var(--ota-sub))}',
		'.ota-pf-row.is-warn{border-color:color-mix(in srgb,var(--ota-warn) 45%,transparent);background:color-mix(in srgb,var(--ota-warn) 8%,var(--ota-sub))}',
		'.ota-pf-badge{flex-shrink:0;padding:2px 8px;border-radius:6px;font-size:11px;font-weight:700}',
		'.ota-pf-badge.is-pass{color:var(--ota-ok);background:color-mix(in srgb,var(--ota-ok) 14%,transparent)}',
		'.ota-pf-badge.is-warn{color:var(--ota-warn);background:color-mix(in srgb,var(--ota-warn) 16%,transparent)}',
		'.ota-pf-badge.is-block{color:var(--ota-err);background:color-mix(in srgb,var(--ota-err) 16%,transparent)}',
		'.ota-bottom{display:grid;grid-template-columns:1.15fr 1fr;gap:16px;align-items:start}',
		'.ota-img-list{display:flex;flex-direction:column;gap:8px}',
		'.ota-img-row{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 12px;border-radius:11px;background:var(--ota-sub);border:1px solid var(--ota-line)}',
		'.ota-img-name{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:13px;font-weight:600;word-break:break-all}',
		'.ota-img-empty{padding:18px 12px;text-align:center;border-radius:11px;border:1px dashed var(--ota-line);color:var(--ota-muted);font-size:13px}',
		'.ota-pref-row{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:12px 0;border-bottom:1px solid var(--ota-line)}',
		'.ota-pref-row:last-of-type{border-bottom:none}',
		'.ota-pref-title{font-size:13px;font-weight:600}',
		'.ota-pref-desc{font-size:12px;color:var(--ota-muted);margin-top:2px}',
		'.ota-switch{position:relative;display:inline-flex;align-items:center;width:44px;height:24px;flex-shrink:0;cursor:pointer}',
		'.ota-switch input{opacity:0;width:0;height:0;position:absolute}',
		'.ota-slider{position:absolute;inset:0;border-radius:999px;background:var(--ota-sub);border:1px solid var(--ota-line);transition:background .2s,border-color .2s}',
		'.ota-slider::after{content:"";position:absolute;left:2px;top:2px;width:18px;height:18px;border-radius:50%;background:var(--ota-fg);opacity:.7;transition:transform .2s,background .2s,opacity .2s}',
		'.ota-switch input:checked+.ota-slider{background:var(--ota-brand);border-color:var(--ota-brand)}',
		'.ota-switch input:checked+.ota-slider::after{transform:translateX(20px);background:var(--ota-on-brand);opacity:1}',
		'.ota-cli-bar{margin-top:12px;padding:9px 12px;border-radius:10px;background:var(--ota-sub);border:1px solid var(--ota-line);display:flex;align-items:center;justify-content:space-between;gap:10px;font-size:12px}',
		'.ota-cli-code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--ota-muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}',
		'.ota-banner{padding:10px 12px;border-radius:10px;font-size:12.5px;border:1px solid var(--ota-line);background:var(--ota-sub)}',
		'.ota-banner.is-warn{border-color:color-mix(in srgb,var(--ota-warn) 45%,transparent);background:color-mix(in srgb,var(--ota-warn) 10%,transparent);color:var(--ota-fg)}',
		'.ota-banner.is-err{border-color:color-mix(in srgb,var(--ota-err) 45%,transparent);background:color-mix(in srgb,var(--ota-err) 10%,transparent);color:var(--ota-err)}',
		'@media(max-width:780px){.ota-compare{grid-template-columns:1fr}.ota-arrow{transform:rotate(90deg);padding:0}.ota-steps{grid-template-columns:repeat(2,1fr)}.ota-plugin-grid{grid-template-columns:1fr}.ota-bottom{grid-template-columns:1fr}}'
	].join('\n');
	var style = document.createElement('style');
	style.id = 'ap3000m-ota-styles';
	style.textContent = css;
	document.head.appendChild(style);
}

function makeToggle(inputEl) {
	return E('label', { 'class': 'ota-switch' }, [
		inputEl,
		E('span', { 'class': 'ota-slider' })
	]);
}

function renderPreflightRows(container, pf) {
	container.innerHTML = '';
	if (!pf || pf.error) {
		container.appendChild(E('div', { 'class': 'ota-banner is-err' },
			'刷前检查失败：' + ((pf && pf.error) || '未收到有效响应')));
		return;
	}
	var checks = pf.checks || [];
	if (pf.blocked_count > 0) {
		container.appendChild(E('div', { 'class': 'ota-banner is-err', 'style': 'margin-bottom:8px' },
			'检测到 ' + pf.blocked_count + ' 项阻止条件，已禁止继续刷写。请根据下方红标项目修复后重试。'));
	}
	else if (pf.warn_count > 0) {
		container.appendChild(E('div', { 'class': 'ota-banner is-warn', 'style': 'margin-bottom:8px' },
			'无阻止项，但存在 ' + pf.warn_count + ' 条风险提示，请确认无误后再提交升级。'));
	}
	checks.forEach(function(item) {
		var st = item.status || 'pass';
		var badgeText = st === 'block' ? '阻止' : (st === 'warn' ? '提示' : '通过');
		container.appendChild(E('div', { 'class': 'ota-pf-row is-' + st }, [
			E('span', { 'class': 'ota-pf-badge is-' + st }, badgeText),
			E('div', { 'style': 'min-width:0;flex:1' }, [
				E('div', { 'style': 'font-weight:600' }, item.title || item.id),
				E('div', { 'style': 'color:var(--text-muted,rgba(127,127,127,.85));margin-top:2px' }, item.detail || '')
			])
		]));
	});
}

function openSimpleConfirmModal(title, message, warningText, confirmLabel, isDanger) {
	return new Promise(function(resolve) {
		function finish(ok) {
			ui.hideModal();
			resolve(ok);
		}
		ui.showModal(title, [
			E('p', { 'style': 'margin:0 0 10px;font-size:14px;line-height:1.6' }, message),
			E('div', {
				'style': 'padding:10px 12px;border-radius:10px;font-size:12.5px;margin-bottom:14px;border:1px solid ' +
					(isDanger ? 'color-mix(in srgb,var(--danger,#dc2626) 42%,transparent);background:color-mix(in srgb,var(--danger,#dc2626) 10%,transparent);color:var(--danger,#dc2626)'
						: 'color-mix(in srgb,#f59e0b 45%,transparent);background:color-mix(in srgb,#f59e0b 10%,transparent)')
			}, warningText),
			E('div', { 'class': 'right', 'style': 'display:flex;justify-content:flex-end;gap:8px' }, [
				E('button', {
					'class': 'cbi-button',
					'type': 'button',
					'click': function() { finish(false); }
				}, '取消'),
				E('button', {
					'class': isDanger ? 'cbi-button cbi-button-remove' : 'cbi-button cbi-button-apply',
					'type': 'button',
					'click': function() { finish(true); }
				}, confirmLabel || '确认')
			])
		]);
	});
}

function openPreflightUpgradeModal(title, subtitle, tag, mode, isDanger) {
	return new Promise(function(resolve) {
		function finish(ok) {
			ui.hideModal();
			resolve(ok);
		}
		var pfBox = E('div', { 'class': 'ota-pf-list', 'style': 'margin:10px 0 14px' }, [
			E('div', { 'class': 'ota-banner' }, '正在执行刷前安全检查（镜像校验 / 内存与空间 / 保留策略 / 更新后脚本）…')
		]);
		var btnGo = E('button', {
			'class': isDanger ? 'cbi-button cbi-button-remove' : 'cbi-button cbi-button-apply',
			'type': 'button',
			'disabled': 'disabled',
			'click': function() { finish(true); }
		}, '检查中…');

		ui.showModal(title, [
			E('p', { 'style': 'margin:0 0 8px;font-size:14px;line-height:1.6' }, subtitle),
			pfBox,
			E('div', { 'style': 'font-size:12px;color:var(--text-muted,rgba(127,127,127,.85));margin-bottom:14px' },
				'刷写期间设备将自动重启，请勿断电或拔电源。'),
			E('div', { 'class': 'right', 'style': 'display:flex;justify-content:flex-end;gap:8px' }, [
				E('button', {
					'class': 'cbi-button',
					'type': 'button',
					'click': function() { finish(false); }
				}, '取消'),
				btnGo
			])
		]);

		callPreflight(tag || '', mode || '').then(function(pf) {
			renderPreflightRows(pfBox, pf);
			if (pf && pf.can_proceed === true) {
				btnGo.disabled = false;
				btnGo.textContent = isDanger ? '确认清空并升级' : '通过检查，确认刷写';
			}
			else {
				btnGo.disabled = true;
				btnGo.textContent = '存在阻止项，无法刷写';
			}
		}).catch(function(err) {
			pfBox.innerHTML = '';
			pfBox.appendChild(E('div', { 'class': 'ota-banner is-err' }, '刷前检查请求异常：' + err));
			btnGo.disabled = true;
			btnGo.textContent = '检查失败';
		});
	});
}

return view.extend({
	load: function() {
		return Promise.all([
			callStatus(),
			callPlugins().catch(function() { return { plugins: [] }; }),
			callScriptGet().catch(function() { return { enabled: false, content: '', last_log: '' }; })
		]);
	},

	render: function(loaded) {
		injectStyles();

		var st = (loaded && loaded[0]) || {};
		var pluginData = (loaded && loaded[1] && loaded[1].plugins) || [];
		var scriptData = (loaded && loaded[2]) || { enabled: false, content: '', last_log: '' };

		var latest = null;
		var prefix = st.tag_prefix || 'AP3000M-';
		var customMsg = '';
		var customMsgErr = false;
		var currentKeepMode = st.keep_mode || (st.keep_config === false ? 'wipe' : 'custom');
		var activeCfgTab = 'manual';

		/* 1. Hero elements */
		var heroOrb = E('div', { 'class': 'ota-orb' }, '⟳');
		var heroTitle = E('h2', { 'class': 'ota-title' }, 'AP3000M 固件更新');
		var heroPill = E('span', { 'class': 'ota-pill' }, '等待检查');
		var heroSub = E('div', { 'class': 'ota-sub' }, '点击右侧按钮检查 GitHub 正式版固件');

		var btnCheck = E('button', { 'class': 'ota-btn ota-btn-primary', 'type': 'button' }, '检查更新');
		var btnDownload = E('button', { 'class': 'ota-btn ota-btn-primary', 'type': 'button', 'style': 'display:none' }, '下载并校验');
		var btnKeep = E('button', { 'class': 'ota-btn ota-btn-primary', 'type': 'button', 'style': 'display:none' }, '立即升级');
		var btnWipe = E('button', { 'class': 'ota-btn ota-btn-danger', 'type': 'button', 'style': 'display:none' }, '清空配置升级');
		var btnRunPreflight = E('button', { 'class': 'ota-btn', 'type': 'button' }, '刷前检查');

		/* 2. Version compare elements */
		var curShort = E('div', { 'class': 'ota-ver-main' }, '—');
		var curFull = E('div', { 'class': 'ota-ver-full' }, '');
		var lastBadge = E('div', { 'style': 'margin-top:4px' }, '');

		var newBadge = E('span', { 'class': 'ota-pill' }, '待检查');
		var newShort = E('div', { 'class': 'ota-ver-main' }, '尚未检查');
		var newFull = E('div', { 'class': 'ota-ver-full' }, '—');
		var newMeta = E('div', { 'class': 'ota-meta-row' }, '');

		/* 3. 4-step pipeline */
		function makeStep(num, label) {
			var dot = E('span', { 'class': 'ota-step-dot' }, String(num));
			var el = E('div', { 'class': 'ota-step' }, [ dot, E('span', {}, label) ]);
			return { el: el, dot: dot, num: String(num) };
		}
		var steps = [
			makeStep(1, '检查版本'),
			makeStep(2, '下载镜像'),
			makeStep(3, 'SHA-256 校验'),
			makeStep(4, '刷前检并重启')
		];
		var progLabel = E('span', {}, '当前空闲');
		var progPct = E('span', { 'style': 'font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-weight:600' }, '0%');
		var barFill = E('div', { 'class': 'ota-prog-fill' }, '');
		var inlinePfWrap = E('div', { 'class': 'ota-pf-list', 'style': 'margin-top:12px;display:none' }, '');

		/* 4. Custom backup card (Manual selection + Advanced processing) */
		var keepModePill = E('span', { 'class': 'ota-pill is-update' }, modeLabel(currentKeepMode));
		var tabBtnManual = E('button', { 'type': 'button', 'class': 'ota-seg-btn is-active' }, '手动选择');
		var tabBtnAdvanced = E('button', { 'type': 'button', 'class': 'ota-seg-btn' }, '高阶处理');

		var manualSummary = E('span', {}, '正在统计已安装插件…');
		var manualSaveNote = E('span', { 'class': 'ota-pill' }, '自动保存');
		var btnToggleAllInstalled = E('button', {
			'type': 'button', 'class': 'ota-btn ota-btn-sm',
			'click': function() {
				var installed = pluginData.filter(function(p) { return p.installed; });
				var allSelected = installed.length > 0 && installed.every(function(p) { return !!p.selected; });
				installed.forEach(function(p) { p.selected = !allSelected; });
				currentKeepMode = 'custom';
				persistKeepSelection();
			}
		}, '全选已装');
		var btnInvertInstalled = E('button', {
			'type': 'button', 'class': 'ota-btn ota-btn-sm',
			'click': function() {
				pluginData.forEach(function(p) { if (p.installed) p.selected = !p.selected; });
				currentKeepMode = 'custom';
				persistKeepSelection();
			}
		}, '反选');
		var pluginGrid = E('div', { 'class': 'ota-plugin-grid' }, '');
		var uninstalledDetails = E('details', { 'style': 'margin-top:10px;display:none' }, [
			E('summary', { 'style': 'cursor:pointer;font-size:12px;color:var(--text-muted,rgba(127,127,127,.85))' }, '查看未安装的可选插件'),
			E('div', { 'class': 'ota-plugin-grid', 'style': 'margin-top:8px' }, '')
		]);
		var fullModeNotice = E('div', { 'class': 'ota-banner is-warn', 'style': 'margin-bottom:10px;display:none' },
			'当前处于「保存整份系统配置」模式。如需改为按下方勾选项精准保留，请点击任意勾选项或切回手动选择。');

		var manualPane = E('div', {}, [
			fullModeNotice,
			E('div', { 'class': 'ota-toolbar' }, [
				manualSummary,
				E('div', { 'style': 'display:flex;flex-wrap:wrap;gap:6px;align-items:center' }, [
					manualSaveNote,
					btnToggleAllInstalled,
					btnInvertInstalled,
					E('button', {
						'type': 'button', 'class': 'ota-btn ota-btn-sm',
						'click': function() {
							pluginData.forEach(function(p) {
								if (p.installed) p.selected = (p.id !== 'network_wifi');
							});
							currentKeepMode = 'custom';
							persistKeepSelection();
						}
					}, '仅留插件(重置系统)'),
					E('button', {
						'type': 'button', 'class': 'ota-btn ota-btn-sm',
						'click': function() {
							manualSaveNote.textContent = '扫描中…';
							callPlugins().then(function(r) {
								pluginData = (r && r.plugins) || [];
								renderPluginGrid();
								manualSaveNote.textContent = '已刷新';
							}).catch(function() { manualSaveNote.textContent = '刷新失败'; });
						}
					}, '重新扫描')
				])
			]),
			pluginGrid,
			uninstalledDetails
		]);

		/* Advanced tab: Post-upgrade script + Full system config toggle */
		var chkPostEnable = E('input', { 'type': 'checkbox', 'checked': scriptData.enabled ? 'checked' : null });
		var scriptArea = E('textarea', {
			'class': 'ota-textarea',
			'spellcheck': 'false',
			'placeholder': '#!/bin/sh\n# 在这里编写固件更新后首次开机自动执行的初始化脚本，例如：\n# /usr/sbin/ap3000m apply'
		}, scriptData.content || '');
		var scriptOut = E('div', { 'class': 'ota-console', 'style': 'display:none' }, '');
		var scriptStatusPill = E('span', { 'class': 'ota-pill' }, scriptData.enabled ? '已启用' : '未启用');

		var btnTplOpenbox = E('button', { 'type': 'button', 'class': 'ota-btn ota-btn-sm' }, '模板：Open-Box 优化');
		var btnTplNet = E('button', { 'type': 'button', 'class': 'ota-btn ota-btn-sm' }, '模板：开机自检');
		var btnScriptCheck = E('button', { 'type': 'button', 'class': 'ota-btn ota-btn-sm' }, '语法检查');
		var btnScriptDry = E('button', { 'type': 'button', 'class': 'ota-btn ota-btn-sm' }, '模拟运行');
		var btnScriptSave = E('button', { 'type': 'button', 'class': 'ota-btn ota-btn-primary ota-btn-sm' }, '保存脚本');

		var postLogBox = E('details', { 'style': scriptData.last_log ? 'margin-top:4px' : 'display:none' }, [
			E('summary', { 'style': 'cursor:pointer;font-size:12px;color:var(--text-muted,rgba(127,127,127,.85))' }, '查看上次更新后脚本执行日志'),
			E('div', { 'class': 'ota-console', 'style': 'margin-top:8px' }, scriptData.last_log || '')
		]);

		var fullSysStatePill = E('span', { 'class': 'ota-pill' }, currentKeepMode === 'full' ? '已启用整份备份' : '当前为手动选择');
		var btnToggleFullSys = E('button', { 'type': 'button', 'class': 'ota-btn ota-btn-warn ota-btn-sm' },
			currentKeepMode === 'full' ? '切回手动选择插件' : '切换为保存整份系统配置');

		var advancedPane = E('div', { 'class': 'ota-adv-grid', 'style': 'display:none' }, [
			E('div', { 'class': 'ota-adv-box' }, [
				E('div', { 'style': 'display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px' }, [
					E('div', {}, [
						E('div', { 'style': 'display:flex;align-items:center;gap:8px' }, [
							E('span', { 'style': 'font-size:14px;font-weight:700' }, '更新后自动执行脚本（首次开机一次性运行）'),
							scriptStatusPill
						]),
						E('div', { 'class': 'ota-pref-desc' }, '保存在 /etc/ap3000m-ota-post.sh，升级成功重启后由 S99ap3000m-ota-boot 自动执行一次并记录日志（上限 32KB）')
					]),
					makeToggle(chkPostEnable)
				]),
				E('div', { 'style': 'display:flex;flex-wrap:wrap;gap:6px;align-items:center' }, [
					E('span', { 'style': 'font-size:12px;color:var(--text-muted,rgba(127,127,127,.85))' }, '快捷模板：'),
					btnTplOpenbox, btnTplNet
				]),
				scriptArea,
				E('div', { 'style': 'display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px' }, [
					E('span', { 'style': 'font-size:12px;color:var(--text-muted,rgba(127,127,127,.85))' },
						'模拟运行会在隔离沙箱中拦截 uci/rm/reboot/sysupgrade/服务重启 等变更操作，不改动真实系统'),
					E('div', { 'style': 'display:flex;flex-wrap:wrap;gap:6px' }, [
						btnScriptCheck, btnScriptDry, btnScriptSave
					])
				]),
				scriptOut,
				postLogBox
			]),
			E('div', { 'class': 'ota-adv-box' }, [
				E('div', { 'style': 'display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px' }, [
					E('div', { 'style': 'min-width:0;flex:1' }, [
						E('div', { 'style': 'display:flex;align-items:center;gap:8px' }, [
							E('span', { 'style': 'font-size:14px;font-weight:700' }, '保存整份系统配置（原生全量 sysupgrade）'),
							fullSysStatePill
						]),
						E('div', { 'class': 'ota-pref-desc' }, '完整保留 /etc/ 下全部修改文件与 /etc/sysupgrade.conf 清单。适合同分支小版本平移；跨大版本升级建议优先使用「手动选择」，切换需二次确认。')
					]),
					btnToggleFullSys
				])
			])
		]);

		/* 5. Bottom left: local rollback list */
		var imgCountPill = E('span', { 'class': 'ota-pill' }, '0 个本地镜像');
		var imgListWrap = E('div', { 'class': 'ota-img-list' }, '');

		/* 6. Bottom right: general preferences */
		var chkKeep = E('input', { 'type': 'checkbox', 'checked': st.keep_config ? 'checked' : null });
		var chkMirror = E('input', { 'type': 'checkbox', 'checked': st.use_mirror ? 'checked' : null });
		var cliCopyBtn = E('button', { 'class': 'ota-btn ota-btn-sm', 'type': 'button' }, '复制命令');
		cliCopyBtn.addEventListener('click', function() {
			copyText('ap3000m-ota preflight', cliCopyBtn, '已复制');
		});

		function switchCfgTab(tab) {
			activeCfgTab = tab;
			tabBtnManual.className = 'ota-seg-btn' + (tab === 'manual' ? ' is-active' : '');
			tabBtnAdvanced.className = 'ota-seg-btn' + (tab === 'advanced' ? ' is-active' : '');
			manualPane.style.display = tab === 'manual' ? '' : 'none';
			advancedPane.style.display = tab === 'advanced' ? '' : 'none';
		}
		tabBtnManual.addEventListener('click', function() { switchCfgTab('manual'); });
		tabBtnAdvanced.addEventListener('click', function() { switchCfgTab('advanced'); });

		function selectedIds() {
			return pluginData.filter(function(p) { return p.selected; }).map(function(p) { return p.id; });
		}

		function updateModeIndicators() {
			keepModePill.textContent = modeLabel(currentKeepMode);
			keepModePill.className = 'ota-pill ' + (currentKeepMode === 'full' ? 'is-warn' : (currentKeepMode === 'wipe' ? 'is-err' : 'is-update'));
			fullModeNotice.style.display = currentKeepMode === 'full' ? '' : 'none';
			fullSysStatePill.textContent = currentKeepMode === 'full' ? '已启用整份备份' : '当前为' + modeLabel(currentKeepMode);
			fullSysStatePill.className = 'ota-pill ' + (currentKeepMode === 'full' ? 'is-warn' : '');
			btnToggleFullSys.textContent = currentKeepMode === 'full' ? '切回手动选择插件' : '切换为保存整份系统配置';
			btnKeep.textContent = currentKeepMode === 'full' ? '立即升级（整份配置）' : '立即升级（按已选保留）';
		}

		function persistKeepSelection() {
			manualSaveNote.textContent = '保存中…';
			updateModeIndicators();
			renderPluginGrid();
			callSaveKeep(currentKeepMode, selectedIds()).then(function(r) {
				if (r && r.ok) {
					manualSaveNote.textContent = '已保存';
					chkKeep.checked = currentKeepMode !== 'wipe';
				}
				else {
					manualSaveNote.textContent = (r && r.error) || '保存失败';
				}
			}).catch(function() {
				manualSaveNote.textContent = '保存失败';
			});
		}

		function makePluginCard(item) {
			var cb = E('input', { 'type': 'checkbox', 'checked': item.selected ? 'checked' : null });
			var card = E('label', { 'class': 'ota-plugin-item' + (item.selected ? ' is-checked' : '') }, [
				cb,
				E('div', { 'class': 'ota-plugin-body' }, [
					E('div', { 'class': 'ota-plugin-top' }, [
						E('span', { 'class': 'ota-plugin-name' }, item.name || item.id),
						E('span', { 'class': 'ota-pill ' + (item.installed ? 'is-ok' : '') },
							item.installed ? ('已装 · ' + kbHuman(item.size_kb)) : '未安装')
					]),
					E('div', { 'class': 'ota-plugin-desc' }, item.desc || ''),
					E('div', { 'class': 'ota-path-list' },
						(item.paths || []).map(function(p) {
							return E('span', { 'class': 'ota-path-tag' }, p);
						}))
				])
			]);
			cb.addEventListener('change', function() {
				item.selected = cb.checked;
				currentKeepMode = 'custom';
				persistKeepSelection();
			});
			return card;
		}

		function renderPluginGrid() {
			pluginGrid.innerHTML = '';
			var uninstGrid = uninstalledDetails.lastChild;
			uninstGrid.innerHTML = '';
			var installedCount = 0;
			var selectedCount = 0;
			var totalKb = 0;
			var uninstCount = 0;

			pluginData.forEach(function(item) {
				if (item.installed) {
					installedCount++;
					if (item.selected) {
						selectedCount++;
						totalKb += Number(item.size_kb || 0);
					}
					pluginGrid.appendChild(makePluginCard(item));
				}
				else {
					uninstCount++;
					uninstGrid.appendChild(makePluginCard(item));
				}
			});

			if (installedCount === 0) {
				pluginGrid.appendChild(E('div', { 'class': 'ota-img-empty', 'style': 'grid-column:1/-1' },
					'未检测到已安装插件配置，可点击「重新扫描」重试'));
			}
			uninstalledDetails.style.display = uninstCount > 0 ? '' : 'none';
			var allInstalledSelected = installedCount > 0 && selectedCount === installedCount;
			btnToggleAllInstalled.textContent = allInstalledSelected ? '取消全选' : '全选已装';
			manualSummary.textContent = '已勾选 ' + selectedCount + ' / ' + installedCount + ' 个已安装模块 · 预计保留约 ' + kbHuman(totalKb);
		}

		/* Script actions */
		function showScriptConsole(text, mode) {
			scriptOut.style.display = '';
			scriptOut.className = 'ota-console' + (mode ? ' is-' + mode : '');
			scriptOut.textContent = text;
		}

		btnTplOpenbox.addEventListener('click', function() { scriptArea.value = SCRIPT_TEMPLATES.openbox_tune; });
		btnTplNet.addEventListener('click', function() { scriptArea.value = SCRIPT_TEMPLATES.net_check; });

		btnScriptCheck.addEventListener('click', function() {
			showScriptConsole('正在运行 sh -n 语法与安全扫描…', '');
			callScriptCheck(scriptArea.value).then(function(r) {
				if (!r || r.error) {
					showScriptConsole('检查失败：' + ((r && r.error) || '无响应'), 'err');
					return;
				}
				var lines = [];
				if (r.syntax_ok) {
					lines.push('✓ 语法检查通过（' + r.lines + ' 行 / ' + r.bytes + ' 字节）');
				}
				else {
					lines.push('✕ 语法错误：\n' + (r.syntax_error || '未知语法问题'));
				}
				(r.warnings || []).forEach(function(w) { lines.push('⚠ ' + w); });
				showScriptConsole(lines.join('\n'), r.syntax_ok ? 'ok' : 'err');
			}).catch(function(e) { showScriptConsole('检查异常：' + e, 'err'); });
		});

		btnScriptDry.addEventListener('click', function() {
			showScriptConsole('正在隔离沙箱中模拟运行（最长 10 秒）…', '');
			callScriptDryrun(scriptArea.value).then(function(r) {
				if (!r || r.error) {
					showScriptConsole('模拟运行失败：' + ((r && r.error) || '无响应'), 'err');
					return;
				}
				var out = [];
				out.push((r.ok ? '✓ 模拟运行完成' : '✕ 模拟运行返回异常') +
					'（退出码 ' + r.exit_code + (r.timed_out ? ' · 已超时中止' : '') + '）');
				var ints = r.intercepted || [];
				if (ints.length > 0) {
					out.push('\n--- 已安全拦截的变更命令 (' + ints.length + ' 条) ---');
					ints.forEach(function(line) { out.push(line); });
				}
				if (r.stdout) {
					out.push('\n--- 标准输出 ---\n' + r.stdout.trim());
				}
				if (r.stderr) {
					out.push('\n--- 错误输出 ---\n' + r.stderr.trim());
				}
				showScriptConsole(out.join('\n'), r.ok ? 'ok' : 'err');
			}).catch(function(e) { showScriptConsole('模拟运行异常：' + e, 'err'); });
		});

		function doSaveScript() {
			showScriptConsole('正在校验并保存脚本…', '');
			callScriptSave(chkPostEnable.checked, scriptArea.value).then(function(r) {
				if (!r) {
					showScriptConsole('保存失败：无响应', 'err');
					return;
				}
				chkPostEnable.checked = !!r.enabled;
				scriptStatusPill.textContent = r.enabled ? '已启用' : '未启用';
				scriptStatusPill.className = 'ota-pill ' + (r.enabled ? 'is-ok' : '');
				if (r.ok) {
					var msg = r.enabled ? '✓ 已保存并启用更新后自动执行脚本' : '✓ 已保存脚本草稿（当前未启用自动执行）';
					if (r.check && r.check.warnings && r.check.warnings.length) {
						msg += '\n⚠ ' + r.check.warnings.join('\n⚠ ');
					}
					showScriptConsole(msg, 'ok');
				}
				else {
					var errMsg = '✕ ' + (r.error || '保存失败');
					if (r.check && r.check.syntax_error)
						errMsg += '\n' + r.check.syntax_error;
					showScriptConsole(errMsg, 'err');
				}
			}).catch(function(e) { showScriptConsole('保存异常：' + e, 'err'); });
		}
		btnScriptSave.addEventListener('click', doSaveScript);
		chkPostEnable.addEventListener('change', doSaveScript);

		btnToggleFullSys.addEventListener('click', function() {
			if (currentKeepMode === 'full') {
				currentKeepMode = 'custom';
				persistKeepSelection();
				return;
			}
			openSimpleConfirmModal(
				'二次确认：保存整份系统配置',
				'确定要切换为「保存整份系统配置（原生全量 sysupgrade）」模式吗？',
				'该模式将在升级时保留 /etc/ 下全部修改文件及 /etc/sysupgrade.conf 中的所有目录（包括可能跨大版本不兼容的旧系统配置与大体积目录）。如仅需保留部分插件，推荐继续使用「手动选择」。',
				'确认切换为整份系统配置',
				false
			).then(function(ok) {
				if (ok) {
					currentKeepMode = 'full';
					persistKeepSelection();
				}
			});
		});

		/* Standalone Pre-Flight Check button */
		btnRunPreflight.addEventListener('click', function() {
			inlinePfWrap.style.display = '';
			inlinePfWrap.innerHTML = '';
			inlinePfWrap.appendChild(E('div', { 'class': 'ota-banner' }, '正在运行刷前检查…'));
			var targetTag = (latest && latest.latest) || '';
			callPreflight(targetTag, currentKeepMode).then(function(pf) {
				renderPreflightRows(inlinePfWrap, pf);
			}).catch(function(e) {
				inlinePfWrap.innerHTML = '';
				inlinePfWrap.appendChild(E('div', { 'class': 'ota-banner is-err' }, '刷前检查失败：' + e));
			});
		});

		function setStepState(idx, mode) {
			var s = steps[idx];
			s.el.className = 'ota-step' + (mode ? ' is-' + mode : '');
			s.dot.textContent = mode === 'done' ? '✓' : (mode === 'err' ? '!' : s.num);
		}

		function setMsg(text, isError) {
			customMsg = text || '';
			customMsgErr = !!isError;
			renderHeroSub();
		}

		function renderHeroSub() {
			if (customMsg) {
				heroSub.textContent = customMsg;
				heroSub.className = 'ota-sub' + (customMsgErr ? ' is-err' : '');
				return;
			}
			if (st.enabled === false) {
				heroSub.textContent = '可通过 UCI enabled 开关重新启用；命令行 ap3000m-ota 仍可手动操作。';
				heroSub.className = 'ota-sub';
				return;
			}
			if (latest && latest.checked_at) {
				heroSub.textContent = '上次检查：' + fmtTime(latest.checked_at) +
					(latest.update ? ' · 检测到新版本，建议先点击「下载并校验」' : ' · 当前已与最新正式版一致');
				heroSub.className = 'ota-sub';
				return;
			}
			heroSub.textContent = '版本信息与 SHA-256 来自 api.github.com，升级前强制执行刷前检查。';
			heroSub.className = 'ota-sub';
		}

		function localImages() {
			var cur = st.current || '';
			return (st.images || []).filter(function(t) { return t && t !== cur; });
		}

		function renderLatestMeta(info) {
			newMeta.innerHTML = '';
			if (!info || !info.latest)
				return;
			if (info.size)
				newMeta.appendChild(E('span', { 'class': 'ota-chip' }, mb(info.size)));
			if (info.sha256) {
				var fullSha = String(info.sha256);
				var shaBtn = E('button', {
					'type': 'button',
					'class': 'ota-chip ota-chip-copy',
					'title': '点击复制完整 SHA-256：' + fullSha
				}, 'sha256: ' + fullSha.substring(0, 12) + '…');
				shaBtn.addEventListener('click', function() {
					copyText(fullSha, shaBtn, '已复制 SHA-256');
				});
				newMeta.appendChild(shaBtn);
			}
		}

		function rebuildRollback(busy, disabled) {
			var imgs = localImages();
			imgCountPill.textContent = imgs.length + ' 个本地镜像';
			imgListWrap.innerHTML = '';
			if (imgs.length === 0) {
				imgListWrap.appendChild(E('div', { 'class': 'ota-img-empty' },
					'暂无可回滚的本地镜像（下载过的其它版本会自动保留在 /root/ota）'));
				return;
			}
			imgs.forEach(function(tag) {
				var btn = E('button', {
					'type': 'button',
					'class': 'ota-btn ota-btn-sm',
					'disabled': (disabled || busy) ? 'disabled' : null
				}, '回滚此版本');
				btn.addEventListener('click', function() {
					var rbMode = chkKeep.checked ? (currentKeepMode === 'wipe' ? 'custom' : currentKeepMode) : 'wipe';
					openPreflightUpgradeModal(
						'刷前检查与确认回滚',
						'即将回滚到 ' + shortTag(tag, prefix) + '（保留策略：' + modeLabel(rbMode) + '）。',
						tag,
						rbMode,
						rbMode === 'wipe'
					).then(function(ok) {
						if (ok)
							callUpgradeTag(tag, rbMode !== 'wipe', rbMode).then(function(r) { taskAccepted(r, 'upgrade'); }).catch(taskFailed);
					});
				});
				imgListWrap.appendChild(E('div', { 'class': 'ota-img-row' }, [
					E('div', { 'style': 'min-width:0' }, [
						E('div', { 'class': 'ota-img-name', 'title': tag }, shortTag(tag, prefix)),
						E('div', { 'class': 'ota-ver-full' }, tag)
					]),
					btn
				]));
			});
		}

		function applyStatus(s) {
			st = s || {};
			prefix = st.tag_prefix || prefix;
			if (st.keep_mode)
				currentKeepMode = st.keep_mode;

			curShort.textContent = shortTag(st.current, prefix);
			curFull.textContent = st.current || '未知版本';
			lastBadge.innerHTML = '';
			var lr = fmtLastResult(st.last_result, prefix);
			if (lr)
				lastBadge.appendChild(E('span', { 'class': 'ota-pill ' + (lr.ok ? 'is-ok' : 'is-err') }, lr.text));

			if (st.enabled !== false && st.cached && st.cached.latest) {
				latest = st.cached;
			}

			var op = st.operation || null;
			var opState = op ? op.state : '';
			var flashing = opState === 'flashing';
			var running = !!st.downloading || opState === 'running' || flashing;
			var disabled = st.enabled === false;
			var target = (latest && latest.latest) || st.downloading || '';
			var ready = !running && !!target && (st.images || []).indexOf(target) >= 0;

			if (st.download_result) {
				var r = String(st.download_result);
				customMsg = r;
				customMsgErr = r.indexOf('failed') === 0;
			}
			if (opState === 'failed') {
				customMsg = (op && op.detail) || '后台任务失败';
				customMsgErr = true;
			}

			if (disabled) {
				latest = null;
				newBadge.className = 'ota-pill is-warn';
				newBadge.textContent = '已停用';
				newShort.textContent = 'OTA 页面已关闭';
				newFull.textContent = '—';
				newMeta.innerHTML = '';
			}
			else if (latest && latest.latest) {
				newShort.textContent = shortTag(latest.latest, prefix);
				newFull.textContent = latest.latest;
				renderLatestMeta(latest);
				if (ready) {
					newBadge.className = 'ota-pill is-ok';
					newBadge.textContent = '已校验就绪';
				}
				else if (latest.update) {
					newBadge.className = 'ota-pill is-update';
					newBadge.textContent = '可更新';
				}
				else {
					newBadge.className = 'ota-pill is-ok';
					newBadge.textContent = '已是最新';
				}
			}

			var pct = 0;
			if (st.downloading) {
				pct = st.download_size > 0 ? Math.floor(st.download_bytes * 100 / st.download_size) : 0;
				pct = Math.max(0, Math.min(100, pct));
				barFill.style.width = pct + '%';
				progPct.textContent = pct + '%';
				progLabel.textContent = '下载镜像中（' + mb(st.download_bytes) + ' / ' + mb(st.download_size) + '）';
				setStepState(0, 'done');
				setStepState(1, 'active');
				setStepState(2, '');
				setStepState(3, '');
			}
			else if (flashing) {
				barFill.style.width = '100%';
				progPct.textContent = '100%';
				progLabel.textContent = '镜像校验通过，正在提交刷写并准备重启…';
				setStepState(0, 'done');
				setStepState(1, 'done');
				setStepState(2, 'done');
				setStepState(3, 'active');
			}
			else if (opState === 'running') {
				barFill.style.width = '65%';
				progPct.textContent = '校验中';
				progLabel.textContent = '后台任务运行中（下载 / SHA-256 校验）…';
				setStepState(0, 'done');
				setStepState(1, 'done');
				setStepState(2, 'active');
				setStepState(3, '');
			}
			else if (ready) {
				barFill.style.width = '100%';
				progPct.textContent = '就绪';
				progLabel.textContent = '本地镜像已通过 SHA-256 校验，点击「立即升级」将自动运行刷前检查';
				setStepState(0, 'done');
				setStepState(1, 'done');
				setStepState(2, 'done');
				setStepState(3, '');
			}
			else if (latest && latest.latest) {
				barFill.style.width = latest.update ? '25%' : '100%';
				progPct.textContent = latest.update ? '待下载' : '最新';
				progLabel.textContent = latest.update ? '发现新版本，等待下载' : '当前已是最新正式版';
				setStepState(0, 'done');
				setStepState(1, '');
				setStepState(2, '');
				setStepState(3, '');
			}
			else {
				barFill.style.width = '0%';
				progPct.textContent = '空闲';
				progLabel.textContent = '当前空闲';
				setStepState(0, '');
				setStepState(1, '');
				setStepState(2, '');
				setStepState(3, '');
			}

			if (customMsgErr) {
				setStepState(st.downloading ? 1 : (ready ? 3 : 2), 'err');
			}

			if (disabled) {
				heroOrb.className = 'ota-orb is-err';
				heroOrb.textContent = '!';
				heroTitle.textContent = 'OTA 页面操作已关闭';
				heroPill.className = 'ota-pill is-warn';
				heroPill.textContent = '已禁用';
			}
			else if (running) {
				heroOrb.className = 'ota-orb is-busy';
				heroOrb.textContent = '↓';
				heroTitle.textContent = flashing ? '正在提交固件刷写' : (st.downloading ? '正在下载固件 ' + pct + '%' : '后台任务执行中');
				heroPill.className = 'ota-pill is-update';
				heroPill.textContent = flashing ? '请勿断电' : '处理中';
			}
			else if (ready) {
				heroOrb.className = 'ota-orb is-ok';
				heroOrb.textContent = '✓';
				heroTitle.textContent = '新固件已就绪，可立即升级';
				heroPill.className = 'ota-pill is-ok';
				heroPill.textContent = shortTag(target, prefix);
			}
			else if (latest && latest.update) {
				heroOrb.className = 'ota-orb is-update';
				heroOrb.textContent = '↑';
				heroTitle.textContent = '发现新的 AP3000M 固件';
				heroPill.className = 'ota-pill is-update';
				heroPill.textContent = shortTag(latest.latest, prefix);
			}
			else if (latest && latest.latest) {
				heroOrb.className = 'ota-orb is-ok';
				heroOrb.textContent = '✓';
				heroTitle.textContent = '你的固件已是最新版本';
				heroPill.className = 'ota-pill is-ok';
				heroPill.textContent = '最新';
			}
			else {
				heroOrb.className = 'ota-orb';
				heroOrb.textContent = '⟳';
				heroTitle.textContent = 'AP3000M 在线固件升级';
				heroPill.className = 'ota-pill';
				heroPill.textContent = '尚未检查';
			}

			btnCheck.disabled = disabled || running;
			btnCheck.textContent = (latest && latest.latest) ? '重新检查' : '检查更新';
			btnCheck.className = (latest && (latest.update || ready)) ? 'ota-btn' : 'ota-btn ota-btn-primary';

			btnDownload.style.display = (!disabled && latest && latest.latest && !ready) ? '' : 'none';
			btnDownload.disabled = disabled || running || !latest;

			btnKeep.style.display = (!disabled && ready) ? '' : 'none';
			btnKeep.disabled = disabled || running || !ready;

			btnWipe.style.display = (!disabled && ready) ? '' : 'none';
			btnWipe.disabled = disabled || running || !ready;

			btnRunPreflight.disabled = disabled || running;

			updateModeIndicators();
			renderHeroSub();
			rebuildRollback(running, disabled);
		}

		function taskFailed(e) {
			setMsg('任务失败：' + e, true);
			applyStatus(st);
		}

		function taskAccepted(r, action) {
			if (!r || r.error || !r.started) {
				taskFailed((r && r.error) || '无有效响应');
				return;
			}
			st.operation = { state: 'running', action: action || 'upgrade' };
			setMsg(action === 'download'
				? '后台下载任务已启动，完成后将自动校验 SHA-256。'
				: '刷前检查已通过，后台升级任务正在提交，校验完成后设备将自动重启。', false);
			applyStatus(st);
		}

		btnCheck.addEventListener('click', function() {
			btnCheck.disabled = true;
			setMsg('正在连接 api.github.com 检查最新版本…', false);
			callCheck().then(function(r) {
				btnCheck.disabled = false;
				if (!r || r.error || !r.latest) {
					setMsg((r && r.error) || '检查失败：未收到有效响应', true);
					applyStatus(st);
					return;
				}
				latest = r;
				st.cached = r;
				setMsg(r.update ? '发现新版本，可点击「下载并校验」' : '当前已是最新正式版', false);
				applyStatus(st);
			}).catch(function(e) {
				btnCheck.disabled = false;
				setMsg('检查失败：' + e, true);
				applyStatus(st);
			});
		});

		btnDownload.addEventListener('click', function() {
			if (!latest || !latest.latest)
				return;
			callDownload(latest.latest).then(function(r) { taskAccepted(r, 'download'); }).catch(taskFailed);
		});

		function upgradeLatest(forceWipe) {
			var tag = latest && latest.latest;
			if (!tag)
				return;
			var useMode = forceWipe ? 'wipe' : (currentKeepMode === 'wipe' ? 'custom' : currentKeepMode);
			openPreflightUpgradeModal(
				forceWipe ? '刷前检查与清空配置升级' : '刷前检查与确认升级',
				'即将升级到 ' + shortTag(tag, prefix) + '（策略：' + modeLabel(useMode) +
				(chkPostEnable.checked ? ' + 更新后自动执行脚本' : '') + '）。',
				tag,
				useMode,
				useMode === 'wipe'
			).then(function(ok) {
				if (ok)
					callUpgrade(useMode !== 'wipe', tag, useMode).then(function(r) { taskAccepted(r, 'upgrade'); }).catch(taskFailed);
			});
		}

		btnKeep.addEventListener('click', function() { upgradeLatest(false); });
		btnWipe.addEventListener('click', function() { upgradeLatest(true); });

		chkKeep.addEventListener('change', function() {
			currentKeepMode = chkKeep.checked ? (currentKeepMode === 'full' ? 'full' : 'custom') : 'wipe';
			updateModeIndicators();
			callSettings(chkKeep.checked, chkMirror.checked);
		});
		chkMirror.addEventListener('change', function() { callSettings(chkKeep.checked, chkMirror.checked); });

		poll.add(function() {
			return callStatus().then(applyStatus);
		}, 3);

		renderPluginGrid();
		applyStatus(st);

		return E('div', { 'class': 'ota-page' }, [
			/* 1. Hero status banner */
			E('div', { 'class': 'ota-card ota-hero' }, [
				E('div', { 'class': 'ota-hero-left' }, [
					heroOrb,
					E('div', { 'class': 'ota-hero-text' }, [
						E('div', { 'class': 'ota-title-row' }, [ heroTitle, heroPill ]),
						heroSub
					])
				]),
				E('div', { 'class': 'ota-actions' }, [
					btnDownload, btnKeep, btnWipe, btnRunPreflight, btnCheck
				])
			]),

			/* 2. Version comparison cards */
			E('div', { 'class': 'ota-card' }, [
				E('div', { 'class': 'ota-compare' }, [
					E('div', { 'class': 'ota-ver-card' }, [
						E('div', { 'class': 'ota-ver-head' }, [
							E('span', {}, '当前运行版本'),
							E('span', { 'class': 'ota-pill' }, '本机')
						]),
						curShort,
						curFull,
						lastBadge
					]),
					E('div', { 'class': 'ota-arrow' }, '→'),
					E('div', { 'class': 'ota-ver-card' }, [
						E('div', { 'class': 'ota-ver-head' }, [
							E('span', {}, '最新正式版'),
							newBadge
						]),
						newShort,
						newFull,
						newMeta
					])
				])
			]),

			/* 3. 4-step pipeline + progress + inline preflight report */
			E('div', { 'class': 'ota-card' }, [
				E('div', { 'class': 'ota-steps' }, steps.map(function(s) { return s.el; })),
				E('div', { 'class': 'ota-prog-head' }, [ progLabel, progPct ]),
				E('div', { 'class': 'ota-prog-track' }, [ barFill ]),
				inlinePfWrap
			]),

			/* 4. Custom backup configuration (Manual selection + Advanced processing) */
			E('div', { 'class': 'ota-card' }, [
				E('div', { 'class': 'ota-sec-head' }, [
					E('div', { 'style': 'display:flex;flex-wrap:wrap;align-items:center;gap:8px' }, [
						E('h3', { 'class': 'ota-sec-title' }, '自定义保存配置'),
						keepModePill
					]),
					E('div', { 'class': 'ota-seg' }, [ tabBtnManual, tabBtnAdvanced ])
				]),
				manualPane,
				advancedPane
			]),

			/* 5. Bottom Bento grid: Rollback + General preferences */
			E('div', { 'class': 'ota-bottom' }, [
				E('div', { 'class': 'ota-card' }, [
					E('div', { 'class': 'ota-sec-head' }, [
						E('h3', { 'class': 'ota-sec-title' }, '本地镜像与回滚'),
						imgCountPill
					]),
					imgListWrap
				]),
				E('div', { 'class': 'ota-card' }, [
					E('div', { 'class': 'ota-sec-head' }, [
						E('h3', { 'class': 'ota-sec-title' }, '升级偏好'),
						E('span', { 'class': 'ota-pill' }, '自动保存')
					]),
					E('div', { 'class': 'ota-pref-row' }, [
						E('div', {}, [
							E('div', { 'class': 'ota-pref-title' }, '默认保留配置'),
							E('div', { 'class': 'ota-pref-desc' }, '开启后按上方「自定义保存配置」策略保留；关闭则默认清空配置')
						]),
						makeToggle(chkKeep)
					]),
					E('div', { 'class': 'ota-pref-row' }, [
						E('div', {}, [
							E('div', { 'class': 'ota-pref-title' }, '国内镜像加速下载'),
							E('div', { 'class': 'ota-pref-desc' }, '镜像仅加速大文件下载；版本号与 SHA-256 始终来自 api.github.com')
						]),
						makeToggle(chkMirror)
					]),
					E('div', { 'class': 'ota-cli-bar' }, [
						E('span', { 'class': 'ota-cli-code' }, 'CLI：ap3000m-ota check / preflight / upgrade'),
						cliCopyBtn
					])
				])
			])
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
