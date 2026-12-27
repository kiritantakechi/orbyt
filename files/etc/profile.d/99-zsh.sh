# Hand interactive login shells over to zsh. /etc/passwd keeps /bin/ash so SSH
# and serial logins continue to work if zsh is absent or broken, and
# non-interactive commands (ssh host cmd) skip /etc/profile altogether. An
# explicit `bash -l` stays in bash.
# shellcheck shell=sh
case "$-" in
	*i*)
		if [ -t 0 ] && [ -z "${ZSH_VERSION:-}${BASH_VERSION:-}" ] && [ -x /usr/bin/zsh ] &&
			/usr/bin/zsh -fc true 2>/dev/null; then
			exec /usr/bin/zsh -l
		fi
		;;
	*) ;;
esac
