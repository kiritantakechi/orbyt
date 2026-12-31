'use strict';
'require baseclass';
'require ui';

// luci-theme-corona navigation controller: renders first-level categories as
// collapsible sidebar groups (keeping the active page's group open and
// persisting user-toggled folds in localStorage), filters entries live, renders
// third-level tabs and header breadcrumbs, and wires the appearance switcher
// and narrow-viewport navigation drawer.

// localStorage key recording user-toggled sidebar group states.
const FOLDS = 'luci-theme-corona-menu';

// Reserved first-level menu entry rendered in the sidebar footer rather than mainmenu.
const LOGOUT = 'logout';

// The widths at which the sidebar is a drawer, as narrow.css has them.
const NARROW = window.matchMedia('(max-width: 1199px)');

// stored(): read persisted group fold map from localStorage.
function stored() {
	try {
		return JSON.parse(window.localStorage.getItem(FOLDS)) ?? {};
	}
	catch {
		return {};
	}
}

// store(folds): persist group fold map to localStorage when available.
function store(folds) {
	try {
		window.localStorage.setItem(FOLDS, JSON.stringify(folds));
	}
	catch {
		// Fall back to in-memory fold state for the current document.
	}
}

// icon(shape): build a 24x24 inline stroke SVG icon for shell chrome controls.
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

// link(href, title, current): render a localized navigation link.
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

	// Open the current page's group by default and restore persisted folds for
	// all other groups. Leaf first-level nodes render directly as links.
	renderMenu(mode, path) {
		const folds = stored();
		const menu = document.querySelector('#mainmenu');
		const filter = document.querySelector('#menu-filter');

		if (!menu)
			return;

		menu.append(...ui.menu.getChildren(mode).filter((node) => node.name !== LOGOUT).map((node) => {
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

			// Persist user clicks only when the search filter is empty so
			// temporary filter expansion does not overwrite saved fold preferences.
			group.firstChild.addEventListener('click', () => {
				if (!filter?.value.trim())
					store({ ...stored(), [node.name]: !group.open });
			});

			return group;
		}));
	},

	// Filter menu entries by page or group title; Enter navigates to the first
	// visible match, Escape clears the query, and "/" focuses the search input.
	bindFilter() {
		const filter = document.querySelector('#menu-filter');

		if (!filter)
			return;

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
			if (ev.isComposing)
				return;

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
			if (ev.isComposing || ev.key !== '/' || ev.ctrlKey || ev.metaKey || ev.altKey || ev.target.closest('input, textarea, select, [contenteditable]'))
				return;

			ev.preventDefault();
			this.openDrawer(true);
			filter.focus();
		});
	},

	// Render top-level modes (when multiple exist) and the logout button in the sidebar footer.
	renderFoot(modes, current) {
		const foot = document.querySelector('#sidebar-foot');
		const logout = ui.menu.getChildren(current).find((node) => node.name === LOGOUT);

		if (!foot)
			return;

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

		if (!container || children.length === 0)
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

	renderCrumbs(trail) {
		document.querySelector('#crumbs')?.append(...trail.map(({ node, url }, index) => index === trail.length - 1
			? E('span', { 'aria-current': 'page' }, [ _(node.title) ])
			: E('a', { 'href': L.url(url) }, [ _(node.title) ])));
	},

	openDrawer(open) {
		const toggle = document.querySelector('#menu-toggle');
		const sidebar = document.querySelector('#sidebar');
		const active = Boolean(open && NARROW.matches);
		const hadFocus = !active && sidebar?.contains(document.activeElement);

		document.body.classList.toggle('drawer-open', active);
		toggle?.setAttribute('aria-expanded', String(active));
		if (hadFocus)
			toggle?.focus();
	},

	bindDrawer() {
		document.querySelector('#menu-toggle')?.addEventListener('click', () =>
			this.openDrawer(!document.body.classList.contains('drawer-open')));
		document.querySelector('#scrim')?.addEventListener('click', () => this.openDrawer(false));
		document.addEventListener('keydown', (ev) => {
			if (!ev.isComposing && ev.key === 'Escape' && document.body.classList.contains('drawer-open'))
				this.openDrawer(false);
		});
		NARROW.addEventListener('change', (ev) => {
			if (!ev.matches)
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
		window.addEventListener('storage', show);
		show();
	}
});
