'use strict';
'require view';

// Login card behavior: focus the first empty credential input and show a busy
// spinner while preventing duplicate submissions once the form is submitted.

return view.extend({
	render() {
		const form = document.querySelector('#login');

		if (!form)
			return '';

		const button = form.querySelector('button[type="submit"]');
		const username = form.querySelector('input[name="luci_username"]');
		const password = form.querySelector('input[type="password"]');

		form.addEventListener('submit', () => {
			if (button) {
				button.disabled = true;
				button.classList.add('spinning');
				button.textContent = _('Logging in…');
			}
		});

		(username && !username.value ? username : password)?.focus();

		return '';
	},

	addFooter() {}
});
