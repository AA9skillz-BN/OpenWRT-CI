'use strict';
'require baseclass';
'require ui';

var NAV_ICONS = {
	status: '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="2.5" y="2.5" width="6" height="6" rx="1.6"/><rect x="11.5" y="2.5" width="6" height="6" rx="1.6"/><rect x="2.5" y="11.5" width="6" height="6" rx="1.6"/><rect x="11.5" y="11.5" width="6" height="6" rx="1.6"/></svg>',
	system: '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="10" r="2.8"/><path d="M10 2.5v2.1M10 15.4v2.1M2.5 10h2.1M15.4 10h2.1M4.7 4.7l1.5 1.5M13.8 13.8l1.5 1.5M15.3 4.7l-1.5 1.5M6.2 13.8l-1.5 1.5"/></svg>',
	services: '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2.5 17 6.3v7.4L10 17.5 3 13.7V6.3L10 2.5Z"/><path d="M10 10 17 6.3M10 10v7.5M10 10 3 6.3"/></svg>',
	network: '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="10" r="7.5"/><path d="M2.8 10h14.4M10 2.5c2.2 2.2 3.2 4.8 3.2 7.5s-1 5.3-3.2 7.5M10 2.5C7.8 4.7 6.8 7.3 6.8 10s1 5.3 3.2 7.5"/></svg>',
	vpn: '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2.5 16.5 5v4.8c0 3.7-2.6 6.5-6.5 7.7-3.9-1.2-6.5-4-6.5-7.7V5L10 2.5Z"/></svg>',
	modem: '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M4.5 15.5c0-4 2.4-7 5.5-9 3.1 2 5.5 5 5.5 9"/><path d="M7.5 15.5c0-2.2 1.1-3.8 2.5-4.9 1.4 1.1 2.5 2.7 2.5 4.9"/><circle cx="10" cy="15.5" r="1.2" fill="currentColor"/></svg>',
	nas: '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3.5" width="14" height="5.5" rx="1.6"/><rect x="3" y="11" width="14" height="5.5" rx="1.6"/><circle cx="6.2" cy="6.25" r=".8" fill="currentColor"/><circle cx="6.2" cy="13.75" r=".8" fill="currentColor"/></svg>',
	control: '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M4 5.5h12M4 10h12M4 14.5h12"/><circle cx="7.5" cy="5.5" r="1.6" fill="var(--surface-solid)"/><circle cx="13" cy="10" r="1.6" fill="var(--surface-solid)"/><circle cx="9" cy="14.5" r="1.6" fill="var(--surface-solid)"/></svg>',
	docker: '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><rect x="3" y="8" width="4" height="3.5"/><rect x="7.5" y="8" width="4" height="3.5"/><rect x="12" y="8" width="4" height="3.5"/><rect x="7.5" y="4" width="4" height="3.5"/><path d="M2.5 12.5h15c-.6 2.8-3 4.5-7.5 4.5s-6.9-1.7-7.5-4.5Z"/></svg>',
	logout: '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3.5H4.8A1.8 1.8 0 0 0 3 5.3v9.4a1.8 1.8 0 0 0 1.8 1.8H8"/><path d="M13 13.5 16.8 10 13 6.5M16.5 10H7.5"/></svg>',
	fallback: '<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="10" cy="10" r="3"/></svg>'
};

function makeIcon(name) {
	var span = E('span', { 'class': 'ap-nav-icon', 'aria-hidden': 'true' });
	span.innerHTML = NAV_ICONS[name] || NAV_ICONS.fallback;
	return span;
}

return baseclass.extend({
	__init__: function() {
		ui.menu.load().then(L.bind(this.render, this));
		this.bindDrawer();
	},

	bindDrawer: function() {
		var shell = document.getElementById('ap-shell');
		var openBtn = document.getElementById('ap-menu-toggle');
		var closeBtn = document.getElementById('ap-sidebar-close');
		var scrim = document.getElementById('ap-drawer-scrim');
		if (!shell)
			return;
		function setOpen(open) {
			shell.classList.toggle('is-drawer-open', !!open);
		}
		if (openBtn) openBtn.addEventListener('click', function() { setOpen(true); });
		if (closeBtn) closeBtn.addEventListener('click', function() { setOpen(false); });
		if (scrim) scrim.addEventListener('click', function() { setOpen(false); });
		document.addEventListener('keydown', function(ev) {
			if (ev.key === 'Escape') setOpen(false);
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
				}
				else {
					var directUrl = (item.action && item.action.type === 'logout')
						? L.url(url, item.name)
						: L.url(url, item.name);
					var link = E('a', {
						'class': 'ap-nav-head ap-nav-direct' + (isTopActive ? ' is-active' : ''),
						'href': directUrl
					}, [
						makeIcon(item.name),
						E('span', { 'class': 'ap-nav-label' }, _(item.title))
					]);
					ul.appendChild(link);
				}
			}
			else {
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
		if (active)
			this.renderMainMenu(active, active.name, 0);
	}
});
