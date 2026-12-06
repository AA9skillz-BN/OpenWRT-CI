'use strict';
'require baseclass';
'require ui';

var NAV_ICONS = {
	status: '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="2.7" y="2.7" width="5.8" height="5.8" rx="1.5"/><rect x="11.5" y="2.7" width="5.8" height="5.8" rx="1.5"/><rect x="2.7" y="11.5" width="5.8" height="5.8" rx="1.5"/><rect x="11.5" y="11.5" width="5.8" height="5.8" rx="1.5"/></svg>',
	system: '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="10" r="2.8"/><path d="M10 2.6v2M10 15.4v2M2.6 10h2M15.4 10h2M4.8 4.8l1.4 1.4M13.8 13.8l1.4 1.4M15.2 4.8l-1.4 1.4M6.2 13.8l-1.4 1.4"/></svg>',
	services: '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2.6 17 6.4v7.2L10 17.4 3 13.6V6.4L10 2.6Z"/><path d="M10 10 17 6.4M10 10v7.4M10 10 3 6.4"/></svg>',
	network: '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="10" r="7.2"/><path d="M3 10h14M10 2.8c2.1 2.1 3.1 4.6 3.1 7.2s-1 5.1-3.1 7.2M10 2.8C7.9 4.9 6.9 7.4 6.9 10s1 5.1 3.1 7.2"/></svg>',
	vpn: '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2.6 16.4 5v4.8c0 3.6-2.5 6.4-6.4 7.6-3.9-1.2-6.4-4-6.4-7.6V5L10 2.6Z"/></svg>',
	modem: '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round"><path d="M4.6 15.5c0-4 2.4-7 5.4-9 3 2 5.4 5 5.4 9"/><path d="M7.6 15.5c0-2.2 1.1-3.8 2.4-4.9 1.3 1.1 2.4 2.7 2.4 4.9"/><circle cx="10" cy="15.5" r="1.2" fill="currentColor"/></svg>',
	nas: '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3.5" width="14" height="5.5" rx="1.6"/><rect x="3" y="11" width="14" height="5.5" rx="1.6"/><circle cx="6.2" cy="6.25" r=".9" fill="currentColor"/><circle cx="6.2" cy="13.75" r=".9" fill="currentColor"/></svg>',
	control: '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round"><path d="M4 5.5h12M4 10h12M4 14.5h12"/><circle cx="7.5" cy="5.5" r="1.5" fill="currentColor"/><circle cx="13" cy="10" r="1.5" fill="currentColor"/><circle cx="9" cy="14.5" r="1.5" fill="currentColor"/></svg>',
	docker: '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linejoin="round"><rect x="3" y="8" width="4" height="3.5"/><rect x="7.5" y="8" width="4" height="3.5"/><rect x="12" y="8" width="4" height="3.5"/><rect x="7.5" y="4" width="4" height="3.5"/><path d="M2.5 12.5h15c-.6 2.8-3 4.5-7.5 4.5s-6.9-1.7-7.5-4.5Z"/></svg>',
	logout: '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3.5H4.8A1.8 1.8 0 0 0 3 5.3v9.4a1.8 1.8 0 0 0 1.8 1.8H8"/><path d="M13 13.5 16.8 10 13 6.5M16.5 10H7.5"/></svg>',
	fallback: '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round"><circle cx="10" cy="10" r="3"/></svg>'
};

function makeIcon(name) {
	var key = String(name || '').toLowerCase();
	var span = E('span', { 'class': 'ap-nav-icon', 'data-nav': key, 'aria-hidden': 'true' });
	span.innerHTML = NAV_ICONS[key] || NAV_ICONS.fallback;
	return span;
}

return baseclass.extend({
	__init__: function() {
		this.cmdItems = [];
		ui.menu.load().then(L.bind(this.render, this));
		this.bindDrawer();
		this.bindCommandPalette();
	},

	bindDrawer: function() {
		var shell = document.getElementById('ap-shell');
		var openBtn = document.getElementById('ap-menu-toggle');
		var closeBtn = document.getElementById('ap-sidebar-close');
		var scrim = document.getElementById('ap-drawer-scrim');
		if (!shell) return;
		function setOpen(open) { shell.classList.toggle('is-drawer-open', !!open); }
		if (openBtn) openBtn.addEventListener('click', function() { setOpen(true); });
		if (closeBtn) closeBtn.addEventListener('click', function() { setOpen(false); });
		if (scrim) scrim.addEventListener('click', function() { setOpen(false); });
		document.addEventListener('keydown', function(ev) {
			if (ev.key === 'Escape') setOpen(false);
		});
	},

	indexCommands: function(node, url, trail) {
		var children = ui.menu.getChildren(node);
		for (var i = 0; i < children.length; i++) {
			var ch = children[i];
			var nextUrl = url + '/' + ch.name;
			var title = _(ch.title);
			var nextTrail = trail ? (trail + ' › ' + title) : title;
			var grand = ui.menu.getChildren(ch);
			if (grand.length === 0 || (ch.action && ch.action.type && ch.action.type !== 'firstchild')) {
				this.cmdItems.push({
					title: title,
					trail: nextTrail,
					href: L.url(url, ch.name),
					search: (title + ' ' + nextTrail + ' ' + ch.name).toLowerCase()
				});
			}
			if (grand.length > 0)
				this.indexCommands(ch, nextUrl, nextTrail);
		}
	},

	bindCommandPalette: function() {
		var self = this;
		var overlay = document.getElementById('ap-cmd-overlay');
		var input = document.getElementById('ap-cmd-input');
		var list = document.getElementById('ap-cmd-list');
		var trigger = document.getElementById('ap-cmd-trigger');
		if (!overlay || !input || !list) return;

		var activeIdx = 0;
		var filtered = [];

		function renderList(query) {
			var q = String(query || '').trim().toLowerCase();
			filtered = self.cmdItems.filter(function(it) {
				return !q || it.search.indexOf(q) >= 0;
			}).slice(0, 14);
			activeIdx = 0;
			list.innerHTML = '';
			if (!filtered.length) {
				list.appendChild(E('div', { 'class': 'ap-cmd-empty' }, '未找到匹配的菜单项'));
				return;
			}
			filtered.forEach(function(it, idx) {
				var row = E('a', {
					'class': 'ap-cmd-item' + (idx === 0 ? ' is-selected' : ''),
					'href': it.href
				}, [
					E('span', { 'class': 'ap-cmd-item-title' }, it.title),
					E('span', { 'class': 'ap-cmd-item-trail' }, it.trail)
				]);
				row.addEventListener('mouseenter', function() { highlight(idx); });
				list.appendChild(row);
			});
		}

		function highlight(idx) {
			var rows = list.querySelectorAll('.ap-cmd-item');
			if (!rows.length) return;
			activeIdx = (idx + rows.length) % rows.length;
			for (var i = 0; i < rows.length; i++)
				rows[i].classList.toggle('is-selected', i === activeIdx);
			if (rows[activeIdx] && rows[activeIdx].scrollIntoView)
				rows[activeIdx].scrollIntoView({ block: 'nearest' });
		}

		function openPalette() {
			overlay.classList.add('is-open');
			overlay.setAttribute('aria-hidden', 'false');
			input.value = '';
			renderList('');
			setTimeout(function() { input.focus(); }, 10);
		}

		function closePalette() {
			overlay.classList.remove('is-open');
			overlay.setAttribute('aria-hidden', 'true');
		}

		if (trigger) trigger.addEventListener('click', openPalette);
		overlay.addEventListener('click', function(ev) {
			if (ev.target === overlay) closePalette();
		});
		input.addEventListener('input', function() { renderList(input.value); });
		input.addEventListener('keydown', function(ev) {
			if (ev.key === 'ArrowDown') { ev.preventDefault(); highlight(activeIdx + 1); }
			else if (ev.key === 'ArrowUp') { ev.preventDefault(); highlight(activeIdx - 1); }
			else if (ev.key === 'Enter' && filtered[activeIdx]) {
				ev.preventDefault();
				location.href = filtered[activeIdx].href;
			} else if (ev.key === 'Escape') {
				closePalette();
			}
		});
		document.addEventListener('keydown', function(ev) {
			if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'k') {
				ev.preventDefault();
				if (overlay.classList.contains('is-open')) closePalette();
				else openPalette();
			} else if (ev.key === 'Escape' && overlay.classList.contains('is-open')) {
				closePalette();
			}
		});
	},

	render: function(tree) {
		var node = tree;
		var url = '';
		this.renderModeMenu(tree);
		if (L.env.dispatchpath.length >= 3) {
			for (var i = 0; i < 3 && node; i++) {
				node = node.children ? node.children[L.env.dispatchpath[i]] : null;
				url = url + (url ? '/' : '') + L.env.dispatchpath[i];
			}
			if (node)
				this.renderTabMenu(node, url);
		}
	},

	renderTabMenu: function(tree, url, level) {
		var container = document.querySelector('#tabmenu');
		var ul = E('ul', { 'class': 'tabs' });
		var children = ui.menu.getChildren(tree);
		var activeNode = null;

		for (var i = 0; i < children.length; i++) {
			var isActive = (L.env.dispatchpath[3 + (level || 0)] == children[i].name);
			var activeClass = isActive ? ' active' : '';
			var className = 'tabmenu-item-%s %s'.format(children[i].name, activeClass);

			ul.appendChild(E('li', { 'class': className }, [
				E('a', { 'href': L.url(url, children[i].name) }, [ _(children[i].title) ])
			]));

			if (isActive)
				activeNode = children[i];
		}

		if (ul.children.length == 0)
			return E([]);

		container.appendChild(ul);
		container.style.display = '';

		if (activeNode)
			this.renderTabMenu(activeNode, url + '/' + activeNode.name, (level || 0) + 1);

		return ul;
	},

	renderMainMenu: function(tree, url, level) {
		var ul = level ? E('ul', { 'class': 'ap-subnav' }) : document.querySelector('#topmenu');
		var children = ui.menu.getChildren(tree);

		if (children.length == 0 || level > 1)
			return E([]);

		if (!level)
			ul.innerHTML = '';

		var curTop = L.env.dispatchpath[1] || '';
		var curSub = L.env.dispatchpath[2] || '';

		for (var i = 0; i < children.length; i++) {
			var item = children[i];
			var submenu = this.renderMainMenu(item, url + '/' + item.name, (level || 0) + 1);
			var hasSub = submenu.children && submenu.children.length > 0;
			var isTopActive = !level && (curTop === item.name);
			var isSubActive = level === 1 && (curTop === url.split('/')[1]) && (curSub === item.name);

			if (!level) {
				if (hasSub) {
					var group = E('div', { 'class': 'ap-nav-group' + (isTopActive ? ' is-open is-active' : '') });
					var trigger = E('button', {
						'type': 'button',
						'class': 'ap-nav-head',
						'aria-expanded': isTopActive ? 'true' : 'false'
					}, [
						makeIcon(item.name),
						E('span', { 'class': 'ap-nav-label' }, _(item.title)),
						E('span', { 'class': 'ap-nav-chev', 'aria-hidden': 'true' }, '›')
					]);
					(function(g, b) {
						b.addEventListener('click', function() {
							var open = g.classList.toggle('is-open');
							b.setAttribute('aria-expanded', open ? 'true' : 'false');
						});
					})(group, trigger);
					group.appendChild(trigger);
					group.appendChild(submenu);
					ul.appendChild(group);
				} else {
					var link = E('a', {
						'class': 'ap-nav-head ap-nav-direct' + (isTopActive ? ' is-active' : ''),
						'href': L.url(url, item.name)
					}, [
						makeIcon(item.name),
						E('span', { 'class': 'ap-nav-label' }, _(item.title))
					]);
					ul.appendChild(link);
				}
			} else {
				ul.appendChild(E('li', { 'class': isSubActive ? 'is-active' : '' }, [
					E('a', { 'href': L.url(url, item.name) }, [ _(item.title) ])
				]));
			}
		}

		return ul;
	},

	renderModeMenu: function(tree) {
		var children = ui.menu.getChildren(tree);
		var active = null;
		for (var i = 0; i < children.length; i++) {
			if (L.env.requestpath.length ? children[i].name == L.env.requestpath[0] : i == 0) {
				active = children[i];
				break;
			}
		}
		if (active) {
			this.cmdItems = [];
			this.indexCommands(active, active.name, '');
			this.renderMainMenu(active, active.name, 0);
		}
	}
});
