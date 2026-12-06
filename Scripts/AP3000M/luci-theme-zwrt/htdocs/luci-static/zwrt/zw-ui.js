/* SPDX-License-Identifier: MIT */
/* ZWRT UI Enhancements — Toast Feedback & DynamicList Inline Edit/Delete */

(function () {
	'use strict';

	/* ==================== Toast Notifications ==================== */
	function ensureToastStack() {
		var stack = document.getElementById('zw-toast-stack');
		if (!stack && document.body) {
			stack = document.createElement('div');
			stack.id = 'zw-toast-stack';
			stack.className = 'zw-toast-stack';
			stack.setAttribute('aria-live', 'polite');
			document.body.appendChild(stack);
		}
		return stack;
	}

	window.zwToast = function (message, kind) {
		var stack = ensureToastStack();
		if (!stack || !message) return;
		var toast = document.createElement('div');
		toast.className = 'zw-toast' + (kind ? ' is-' + kind : '');

		var dot = document.createElement('span');
		dot.className = 'zw-toast-dot';
		var txt = document.createElement('span');
		txt.textContent = String(message);

		toast.appendChild(dot);
		toast.appendChild(txt);
		stack.appendChild(toast);

		window.setTimeout(function () {
			toast.style.transition = 'opacity 0.2s ease, transform 0.2s ease';
			toast.style.opacity = '0';
			toast.style.transform = 'translateY(6px)';
			window.setTimeout(function () {
				if (toast.parentNode) toast.parentNode.removeChild(toast);
			}, 220);
		}, 2800);
	};

	document.addEventListener('uci-applied', function () {
		window.zwToast('配置已成功保存并应用', 'ok');
	});

	document.addEventListener('uci-reverted', function () {
		window.zwToast('未保存的更改已撤销', 'warn');
	});

	/* ==================== DynamicList Inline Actions ==================== */
	function enhanceDynlistItem(item) {
		if (!item || item.classList.contains('zw-dyn-enhanced') || item.classList.contains('add-item'))
			return;
		item.classList.add('zw-dyn-enhanced');

		var actions = document.createElement('span');
		actions.className = 'zw-dyn-actions';

		var editBtn = document.createElement('button');
		editBtn.type = 'button';
		editBtn.className = 'zw-dyn-btn';
		editBtn.textContent = '编辑';
		editBtn.addEventListener('click', function (ev) {
			ev.stopPropagation();
			ev.preventDefault();
			var span = item.querySelector('span');
			var cur = span ? span.textContent : '';
			var list = item.closest('.cbi-dynlist');
			var addInput = list && list.querySelector('.add-item input');
			if (addInput) {
				addInput.value = cur;
				addInput.focus();
				item.click();
			}
		});

		var delBtn = document.createElement('button');
		delBtn.type = 'button';
		delBtn.className = 'zw-dyn-btn is-del';
		delBtn.textContent = '删除';
		delBtn.addEventListener('click', function (ev) {
			ev.stopPropagation();
			ev.preventDefault();
			item.click();
		});

		actions.appendChild(editBtn);
		actions.appendChild(delBtn);
		item.appendChild(actions);
	}

	function scanDynlists(root) {
		var scope = root || document;
		if (!scope.querySelectorAll) return;
		var items = scope.querySelectorAll('.cbi-dynlist > .item:not(.zw-dyn-enhanced)');
		for (var i = 0; i < items.length; i++)
			enhanceDynlistItem(items[i]);
	}

	function boot() {
		scanDynlists(document);
		if (window.MutationObserver && document.body) {
			var obs = new MutationObserver(function (mutations) {
				for (var i = 0; i < mutations.length; i++) {
					var added = mutations[i].addedNodes;
					for (var j = 0; j < added.length; j++) {
						var node = added[j];
						if (node.nodeType === 1) {
							if (node.classList && node.classList.contains('item') && node.parentNode && node.parentNode.classList && node.parentNode.classList.contains('cbi-dynlist'))
								enhanceDynlistItem(node);
							else
								scanDynlists(node);
						}
					}
				}
			});
			obs.observe(document.body, { childList: true, subtree: true });
		}
	}

	if (document.readyState === 'loading')
		document.addEventListener('DOMContentLoaded', boot);
	else
		boot();
})();
