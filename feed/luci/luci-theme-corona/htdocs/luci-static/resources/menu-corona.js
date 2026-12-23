'use strict';
'require baseclass';
'require ui';

// luci-theme-corona's menu (web-redesign D2): the mode's first level as the
// sidebar's groups, which fold, the page's own open; a filter over their
// entries; the third level as tabs, the page's place as a breadcrumb in the
// header; at the sidebar's foot the modes, the light/dark switch and logout.
// Below 1200 pixels the sidebar is a drawer.

// The groups the reader opened or closed, by name, kept in this browser.
const FOLDS = 'luci-theme-corona-menu';

// The first level's node with a place of its own, at the sidebar's foot.
const LOGOUT = 'logout';

// stored(): the folds kept; none where the browser keeps nothing.
function stored() {
	try {
		return JSON.parse(window.localStorage.getItem(FOLDS)) ?? {};
	}
	catch {
		return {};
	}
}

// store(folds): keep the folds, where the browser keeps anything.
function store(folds) {
	try {
		window.localStorage.setItem(FOLDS, JSON.stringify(folds));
	}
	catch {
		// The groups then fold for this page alone.
	}
}

// icon(shape): a line icon of the shell's, its shape as a path.
function icon(shape) {
	const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
	const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');

	svg.setAttribute('class', 'icon');
	svg.setAttribute('viewBox', '0 0 24 24');
	svg.setAttribute('aria-hidden', 'true');
	path.setAttribute('d', shape);
	svg.appendChild(path);

	return svg;
}

// link(href, title, current): an entry of the menu.
function link(href, title, current) {
	return E('a', { 'href': href, 'aria-current': current ? 'page' : null }, [ _(title) ]);
}

return baseclass.extend({
	__init__() {
		this.bindDrawer();
		this.bindThemeSwitch();
		ui.menu.load().then((tree) => this.render(tree));
	},

	render(tree) {
		const modes = ui.menu.getChildren(tree);
		const path = L.env.dispatchpath;
		const mode = modes.find((node) => node.name === L.env.requestpath[0]) ?? modes[0];

		if (!mode)
			return;

		this.renderMenu(mode, path);
		this.renderFoot(modes, mode);
		this.bindFilter();

		let node = tree;
		let url = '';
		const trail = [];

		for (let i = 0; i < 3 && node; i++) {
			node = node.children?.[path[i]];
			url = url + (url ? '/' : '') + path[i];
			if (node && i > 0)
				trail.push({ node, url });
		}

		if (node)
			this.renderTabMenu(node, url, 0, trail);

		this.renderCrumbs(trail);
	},

	// The page's own group is open; another as the reader left it, closed at
	// first. A first level without pages of its own is an entry by itself.
	renderMenu(mode, path) {
		const folds = stored();

		document.querySelector('#mainmenu').append(...ui.menu.getChildren(mode).filter((node) => node.name !== LOGOUT).map((node) => {
			const pages = ui.menu.getChildren(node);
			const active = path[1] === node.name;

			if (!pages.length)
				return E('div', { 'class': 'menu-group', 'data-group': node.name }, [
					link(L.url(mode.name, node.name), node.title, active)
				]);

			const group = E('details', { 'class': 'menu-group', 'data-group': node.name }, [
				E('summary', {}, [ _(node.title) ]),
				E('div', { 'class': 'menu-list' }, pages.map((page) =>
					link(L.url(mode.name, node.name, page.name), page.title, active && path[2] === page.name)))
			]);

			group.open = active || folds[node.name] === true;

			// A click folds a group for good; the filter folds them too, for
			// as long as it holds.
			group.firstChild.addEventListener('click', () => store({ ...stored(), [node.name]: !group.open }));

			return group;
		}));
	},

	// The filter shows the entries whose title, or whose group's, holds what
	// is typed; Enter opens the first, Escape clears it, and "/" anywhere
	// outside a field starts it.
	bindFilter() {
		const filter = document.querySelector('#menu-filter');
		const groups = [ ...document.querySelectorAll('.menu-group') ];
		const holds = (node, typed) => node.textContent.toLowerCase().includes(typed);
		let folds = null;

		const apply = () => {
			const typed = filter.value.trim().toLowerCase();

			folds ??= groups.map((group) => group.open);
			groups.forEach((group, i) => {
				const title = group.querySelector('summary');
				const whole = !typed || (title && holds(title, typed));
				const entries = [ ...group.querySelectorAll('a') ];

				entries.forEach((entry) => { entry.hidden = !whole && !holds(entry, typed); });
				group.hidden = entries.every((entry) => entry.hidden);
				group.open = typed ? true : folds[i];
			});

			if (!typed)
				folds = null;
		};

		filter.addEventListener('input', apply);
		filter.addEventListener('keydown', (ev) => {
			if (ev.key === 'Enter') {
				document.querySelector('.menu-group:not([hidden]) a:not([hidden])')?.click();
			}
			else if (ev.key === 'Escape' && filter.value) {
				ev.stopPropagation();
				filter.value = '';
				apply();
			}
		});
		document.addEventListener('keydown', (ev) => {
			if (ev.key !== '/' || ev.ctrlKey || ev.metaKey || ev.altKey || ev.target.closest('input, textarea, select, [contenteditable]'))
				return;

			ev.preventDefault();
			this.openDrawer(true);
			filter.focus();
		});
	},

	// The modes, where there is more than one, over the light/dark switch, and
	// logout beside it: a first-level node of LuCI's menu, so where there is
	// none there is no button.
	renderFoot(modes, current) {
		const foot = document.querySelector('#sidebar-foot');
		const logout = ui.menu.getChildren(current).find((node) => node.name === LOGOUT);

		if (modes.length > 1)
			foot.prepend(E('div', { 'class': 'modes' }, modes.map((node) => link(L.url(node.name), node.title, node === current))));

		if (logout)
			foot.append(E('a', {
				'class': 'icon-btn logout',
				'href': L.url(current.name, logout.name),
				'title': _(logout.title),
				'aria-label': _(logout.title)
			}, [ icon('M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4M10 16l-4-4 4-4M6 12h9') ]));
	},

	renderTabMenu(tree, url, level, trail) {
		const container = document.querySelector('#tabmenu');
		const children = ui.menu.getChildren(tree);
		let activeNode = null;

		if (children.length === 0)
			return;

		const ul = E('ul', { 'class': 'tabs' }, children.map((child) => {
			const active = L.env.dispatchpath[3 + level] === child.name;

			if (active)
				activeNode = child;

			return E('li', { 'class': `tabmenu-item-${child.name}${active ? ' active' : ''}` }, [
				E('a', { 'href': L.url(url, child.name) }, [ _(child.title) ])
			]);
		}));

		container.appendChild(ul);
		container.style.display = '';

		if (activeNode) {
			trail.push({ node: activeNode, url: `${url}/${activeNode.name}` });
			this.renderTabMenu(activeNode, `${url}/${activeNode.name}`, level + 1, trail);
		}
	},

	// The levels above the page link to it, as LuCI's own first pages of a level do.
	renderCrumbs(trail) {
		document.querySelector('#crumbs').append(...trail.map(({ node, url }, index) => index === trail.length - 1
			? E('span', { 'aria-current': 'page' }, [ _(node.title) ])
			: E('a', { 'href': L.url(url) }, [ _(node.title) ])));
	},

	openDrawer(open) {
		document.body.classList.toggle('drawer-open', open);
		document.querySelector('#menu-toggle').setAttribute('aria-expanded', String(open));
	},

	bindDrawer() {
		document.querySelector('#menu-toggle').addEventListener('click', () =>
			this.openDrawer(!document.body.classList.contains('drawer-open')));
		document.querySelector('#scrim').addEventListener('click', () => this.openDrawer(false));
		document.addEventListener('keydown', (ev) => {
			if (ev.key === 'Escape')
				this.openDrawer(false);
		});
	},

	bindThemeSwitch() {
		const buttons = document.querySelectorAll('#theme-switch [data-choice]');
		const show = () => {
			const choice = document.documentElement.getAttribute('data-theme-choice');

			buttons.forEach((button) => button.setAttribute('aria-pressed', String(button.dataset.choice === choice)));
		};

		buttons.forEach((button) => button.addEventListener('click', () => {
			window.coronaTheme(button.dataset.choice);
			show();
		}));
		show();
	}
});
