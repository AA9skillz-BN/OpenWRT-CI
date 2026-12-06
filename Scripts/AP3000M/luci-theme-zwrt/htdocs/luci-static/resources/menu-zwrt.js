/* SPDX-License-Identifier: MIT */
/* ZWRT Theme Navigation, ⌘K Command Palette & Appearance Controller */

'use strict';
'require baseclass';
'require ui';

const STORAGE_OPEN = 'zw-menu-open';

const ICONS = {
	status: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l3-7 4 14 3-7h4"/></svg>',
	system: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h0a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h0a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v0a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
	network: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M3.6 9h16.8M3.6 15h16.8M12 3a14.5 14.5 0 0 0 0 18M12 3a14.5 14.5 0 0 1 0 18"/></svg>',
	services: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/></svg>',
	vpn: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
	nas: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="6" rx="1.5"/><rect x="3" y="14" width="18" height="6" rx="1.5"/><circle cx="7" cy="7" r="1"/><circle cx="7" cy="17" r="1"/></svg>',
	modem: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4.9 19.1C1 15.2 1 8.8 4.9 4.9"/><path d="M7.8 16.2c-2.3-2.3-2.3-6.1 0-8.5"/><circle cx="12" cy="12" r="2"/><path d="M16.2 7.8c2.3 2.3 2.3 6.1 0 8.5"/><path d="M19.1 4.9C23 8.8 23 15.1 19.1 19"/></svg>',
	control: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="2" y1="14" x2="6" y2="14"/><line x1="10" y1="8" x2="14" y2="8"/><line x1="18" y1="16" x2="22" y2="16"/></svg>',
	statistics: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3v18h18"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/></svg>',
	docker: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/></svg>',
	logout: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>',
	fallback: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>'
};

const CARET_SVG = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 18 6-6-6-6"/></svg>';

const THEME_ICONS = {
	system: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/></svg>',
	light: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="12" cy="12" r="4.5"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/></svg>',
	dark: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>'
};

const THEME_LABELS = {
	system: '外观：跟随系统（点击切换为浅色）',
	light: '外观：浅色瓷光（点击切换为深色）',
	dark: '外观：深色钛夜（点击切换为跟随系统）'
};

function iconFor(name) {
	return ICONS[name] || ICONS.fallback;
}

function loadOpenSet() {
	try {
		const raw = sessionStorage.getItem(STORAGE_OPEN);
		if (raw) return JSON.parse(raw);
	} catch (e) {}
	return {};
}

function saveOpenSet(map) {
	try {
		sessionStorage.setItem(STORAGE_OPEN, JSON.stringify(map));
	} catch (e) {}
}

function getCurrentPref() {
	let saved = null;
	try { saved = localStorage.getItem('zw-theme'); } catch (e) {}
	if (saved === 'light' || saved === 'dark' || saved === 'system')
		return saved;
	const server = (window.zwrtConfig && window.zwrtConfig.mode) || 'system';
	return (server === 'light' || server === 'dark' || server === 'system') ? server : 'system';
}

function applyThemePref(pref) {
	const root = document.documentElement;
	const mq = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)');
	let resolved = pref;
	if (resolved !== 'light' && resolved !== 'dark')
		resolved = (mq && mq.matches) ? 'dark' : 'light';

	const isDark = (resolved === 'dark');
	root.setAttribute('data-theme', resolved);
	root.setAttribute('data-darkmode', isDark ? 'true' : 'false');
	root.classList.toggle('dark', isDark);

	const meta = document.getElementById('zw-meta-theme-color');
	if (meta)
		meta.setAttribute('content', isDark ? '#090e1a' : '#eef2f8');

	const html = THEME_ICONS[pref] || THEME_ICONS.system;
	const label = THEME_LABELS[pref] || THEME_LABELS.system;
	['zw-theme-toggle', 'zw-mobile-theme'].forEach(function (id) {
		const btn = document.getElementById(id);
		if (btn) {
			btn.innerHTML = html;
			btn.title = label;
			btn.setAttribute('aria-label', label);
		}
	});
}

return baseclass.extend({
	__init__: function () {
		this.cmdEntries = [];
		this.cmdIndex = 0;

		this.initThemeControls();
		this.initDrawer();
		this.initWallpaper();

		ui.menu.load().then(L.bind(this.render, this));
	},

	initThemeControls: function () {
		const current = getCurrentPref();
		applyThemePref(current);

		const cycle = function () {
			const cur = getCurrentPref();
			const next = (cur === 'system') ? 'light' : (cur === 'light' ? 'dark' : 'system');
			try { localStorage.setItem('zw-theme', next); } catch (e) {}
			applyThemePref(next);
		};

		['zw-theme-toggle', 'zw-mobile-theme'].forEach(function (id) {
			const btn = document.getElementById(id);
			if (btn)
				btn.addEventListener('click', cycle);
		});
	},

	initDrawer: function () {
		const toggle = document.getElementById('zw-sidebar-toggle');
		const overlay = document.getElementById('zw-overlay');

		const setOpen = function (open) {
			document.body.classList.toggle('zw-drawer-open', open);
			if (toggle) toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
			if (overlay) overlay.hidden = !open;
		};

		if (toggle) {
			toggle.addEventListener('click', function () {
				setOpen(!document.body.classList.contains('zw-drawer-open'));
			});
		}
		if (overlay) {
			overlay.addEventListener('click', function () { setOpen(false); });
		}
		document.addEventListener('keydown', function (ev) {
			if (ev.key === 'Escape' && document.body.classList.contains('zw-drawer-open'))
				setOpen(false);
		});
		this.closeDrawer = function () { setOpen(false); };
	},

	initWallpaper: function () {
		if (!window.zwWpUtil) return;
		window.zwWpUtil.applyFromConfig();

		let lastMobile = window.zwWpUtil.isMobileUA();
		let resizeTimer = null;
		window.addEventListener('resize', function () {
			window.clearTimeout(resizeTimer);
			resizeTimer = window.setTimeout(function () {
				const nowMobile = window.zwWpUtil.isMobileUA();
				if (nowMobile !== lastMobile) {
					lastMobile = nowMobile;
					window.zwWpUtil.applyFromConfig();
				}
			}, 180);
		});
	},

	render: function (tree) {
		const path = L.env.dispatchpath || [];
		const ul = document.getElementById('mainmenu');
		const openSet = loadOpenSet();

		// Unwrap the root dispatcher node (typically "admin") so top-level sidebar
		// groups are Status / System / Network / Services rather than a single "Admin" wrapper.
		const rootCandidates = ui.menu.getChildren(tree);
		let rootName = (path.length && tree.children && tree.children[path[0]])
			? path[0]
			: (rootCandidates.length ? rootCandidates[0].name : '');
		let rootNode = (rootName && tree.children && tree.children[rootName]) ? tree.children[rootName] : tree;
		const urlPrefix = rootName ? (rootName + '/') : '';
		const topLevel = ui.menu.getChildren(rootNode);

		this.cmdEntries = [];

		if (ul) {
			ul.innerHTML = '';
			for (let i = 0; i < topLevel.length; i++) {
				const child = topLevel[i];
				if (child.name === 'logout')
					continue;

				const subChildren = ui.menu.getChildren(child);
				const isActive = (path[1] === child.name);
				const hasSub = subChildren.length > 0;
				const isOpen = hasSub && (isActive || !!openSet[child.name]);

				const li = E('li', {
					'class': (isActive ? 'is-active' : '') + (isOpen ? ' is-open' : ''),
					'data-menu-group': child.name
				});

				const ico = E('span', { 'class': 'zw-nav-ico', 'aria-hidden': 'true' });
				ico.innerHTML = iconFor(child.name);

				const label = E('span', { 'class': 'zw-nav-label' }, [_(child.title)]);
				const linkHref = hasSub ? '#' : L.url(urlPrefix + child.name);
				const linkChildren = [ico, label];

				if (hasSub) {
					const caret = E('span', { 'class': 'zw-nav-caret', 'aria-hidden': 'true' });
					caret.innerHTML = CARET_SVG;
					linkChildren.push(caret);
				}

				const a = E('a', {
					'href': linkHref,
					'click': hasSub ? L.bind(this.handleGroupToggle, this, li, child.name) : L.bind(function () {
						if (this.closeDrawer) this.closeDrawer();
					}, this)
				}, linkChildren);

				li.appendChild(a);

				if (hasSub) {
					const subUl = E('ul', { 'class': 'zw-submenu' });
					for (let j = 0; j < subChildren.length; j++) {
						const sub = subChildren[j];
						const subUrl = L.url(urlPrefix + child.name, sub.name);
						const subActive = isActive && (path[2] === sub.name);

						this.cmdEntries.push({
							title: _(sub.title),
							group: _(child.title),
							path: child.name + '/' + sub.name,
							url: subUrl,
							haystack: (_(sub.title) + ' ' + _(child.title) + ' ' + child.name + ' ' + sub.name).toLowerCase()
						});

						subUl.appendChild(E('li', {
							'class': subActive ? 'is-active' : ''
						}, [
							E('a', {
								'href': subUrl,
								'click': L.bind(function () {
									if (this.closeDrawer) this.closeDrawer();
								}, this)
							}, [_(sub.title)])
						]));

						// Also index 3rd-level tab views for ⌘K quick jump
						const grandChildren = ui.menu.getChildren(sub);
						for (let k = 0; k < grandChildren.length; k++) {
							const gc = grandChildren[k];
							const gcUrl = L.url(urlPrefix + child.name, sub.name, gc.name);
							this.cmdEntries.push({
								title: _(sub.title) + ' › ' + _(gc.title),
								group: _(child.title),
								path: child.name + '/' + sub.name + '/' + gc.name,
								url: gcUrl,
								haystack: (_(sub.title) + ' ' + _(gc.title) + ' ' + _(child.title) + ' ' + gc.name).toLowerCase()
							});
						}
					}
					li.appendChild(subUl);
				} else {
					this.cmdEntries.push({
						title: _(child.title),
						group: 'ZWRT',
						path: child.name,
						url: linkHref,
						haystack: (_(child.title) + ' ' + child.name).toLowerCase()
					});
				}

				ul.appendChild(li);
			}
			ul.style.display = '';
		}

		// Walk the FULL dispatchpath starting from root; only attach #tabmenu for 3rd-level+ tabs (depth >= 2)
		let node = tree;
		let url = '';
		let tabNode = null;
		let tabUrl = '';
		let activeTitle = '';
		for (let i = 0; i < path.length; i++) {
			if (!node || !node.children || !node.children[path[i]])
				break;
			node = node.children[path[i]];
			url = url ? (url + '/' + path[i]) : path[i];
			if (node.title)
				activeTitle = _(node.title);
			if (i >= 2 && ui.menu.getChildren(node).length > 0) {
				tabNode = node;
				tabUrl = url;
			}
		}

		if (tabNode)
			this.renderTabMenu(tabNode, tabUrl);

		const titleEl = document.getElementById('zw-topbar-title');
		if (titleEl && activeTitle)
			titleEl.textContent = activeTitle;

		this.initCommandPalette();
	},

	handleGroupToggle: function (li, groupName, ev) {
		ev.preventDefault();
		const open = !li.classList.contains('is-open');
		li.classList.toggle('is-open', open);
		const map = loadOpenSet();
		map[groupName] = open;
		saveOpenSet(map);
	},

	renderTabMenu: function (tree, url) {
		const container = document.getElementById('tabmenu');
		if (!container) return;

		const children = ui.menu.getChildren(tree);
		if (!children.length) {
			container.style.display = 'none';
			return;
		}

		const path = L.env.dispatchpath || [];
		const baseDepth = url.split('/').length;
		const ul = E('ul', { 'class': 'tabs' });

		for (let i = 0; i < children.length; i++) {
			const child = children[i];
			const isActive = (path[baseDepth] === child.name);
			ul.appendChild(E('li', {
				'class': isActive ? 'active' : ''
			}, [
				E('a', { 'href': L.url(url, child.name) }, [_(child.title)])
			]));
		}

		container.innerHTML = '';
		container.appendChild(ul);
		container.style.display = '';
	},

	initCommandPalette: function () {
		const self = this;
		const backdrop = document.getElementById('zw-cmd-backdrop');
		const input = document.getElementById('zw-cmd-input');
		const list = document.getElementById('zw-cmd-list');
		if (!backdrop || !input || !list) return;

		let filtered = [];

		const renderList = function (query) {
			const q = (query || '').trim().toLowerCase();
			filtered = q
				? self.cmdEntries.filter(function (e) { return e.haystack.indexOf(q) >= 0; })
				: self.cmdEntries.slice(0, 14);
			self.cmdIndex = 0;
			list.innerHTML = '';

			if (!filtered.length) {
				list.appendChild(E('li', { 'class': 'zw-cmd-empty' }, ['未找到匹配的页面']));
				return;
			}

			for (let i = 0; i < Math.min(filtered.length, 24); i++) {
				const item = filtered[i];
				list.appendChild(E('li', {
					'class': 'zw-cmd-item' + (i === 0 ? ' is-selected' : ''),
					'role': 'option',
					'data-idx': String(i),
					'click': function () {
						window.location.href = item.url;
					}
				}, [
					E('span', { 'class': 'zw-cmd-item-title' }, [item.title]),
					E('span', { 'class': 'zw-cmd-item-path' }, [item.group])
				]));
			}
		};

		const highlight = function () {
			const rows = list.querySelectorAll('.zw-cmd-item');
			rows.forEach(function (row, idx) {
				row.classList.toggle('is-selected', idx === self.cmdIndex);
				if (idx === self.cmdIndex && row.scrollIntoView)
					row.scrollIntoView({ block: 'nearest' });
			});
		};

		const open = function () {
			if (self.closeDrawer) self.closeDrawer();
			backdrop.hidden = false;
			input.value = '';
			renderList('');
			window.setTimeout(function () { input.focus(); }, 10);
		};

		const close = function () {
			backdrop.hidden = true;
		};

		['zw-cmd-btn', 'zw-mobile-cmd'].forEach(function (id) {
			const btn = document.getElementById(id);
			if (btn) btn.addEventListener('click', open);
		});

		backdrop.addEventListener('click', function (ev) {
			if (ev.target === backdrop) close();
		});

		input.addEventListener('input', function () {
			renderList(input.value);
		});

		input.addEventListener('keydown', function (ev) {
			const max = Math.min(filtered.length, 24);
			if (ev.key === 'Escape') {
				ev.preventDefault();
				close();
			} else if (ev.key === 'ArrowDown' && max > 0) {
				ev.preventDefault();
				self.cmdIndex = (self.cmdIndex + 1) % max;
				highlight();
			} else if (ev.key === 'ArrowUp' && max > 0) {
				ev.preventDefault();
				self.cmdIndex = (self.cmdIndex - 1 + max) % max;
				highlight();
			} else if (ev.key === 'Enter' && max > 0) {
				ev.preventDefault();
				const target = filtered[self.cmdIndex];
				if (target) window.location.href = target.url;
			}
		});

		document.addEventListener('keydown', function (ev) {
			if ((ev.metaKey || ev.ctrlKey) && (ev.key === 'k' || ev.key === 'K')) {
				ev.preventDefault();
				if (backdrop.hidden) open();
				else close();
			} else if (ev.key === 'Escape' && !backdrop.hidden) {
				close();
			}
		});
	}
});
