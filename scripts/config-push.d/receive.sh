# receive.sh: the router's end of a push's upload: config-push.sh's first command
# there, with the push's name as its argument, the SHA-256 of the archive that
# comes on the standard input.
# One push runs on the router at a time: a lock holds from here until its program
# ends, and names whose push it is to one that comes meanwhile. An archive that was
# cut off is refused whole, as a file it lacks would count as one the repository
# dropped. The program then starts in a session of its own, with the lock's
# descriptor (push.uc, LOCK_DESCRIPTOR) and no other of the connection's.
# shellcheck shell=sh
set -eu
umask 077

# In /var/run, where root alone makes entries: in /tmp another user could make the
# directory, or a link by its name, between the removal of the last push's and the
# new one's.
directory=/var/run/orbyt-push
lock=/var/run/orbyt-push.lock

exec 9>>"${lock}"
# What follows or leaves a push looks at the lock for a moment.
if ! timeout 5 flock 9; then
	first=$(cat "${lock}")
	printf '%s\n' "config-push: the push ${first} still runs on the router" >&2
	exit 1
fi
now=$(date)
# shellcheck disable=SC2154 # dropbear's: the client's address, its port and the router's
printf '%s\n' "from ${SSH_CLIENT%% *} of ${now}" >"${lock}"

trap 'rm -rf "${directory}"' EXIT
rm -rf "${directory}"
mkdir "${directory}"
cd "${directory}"
cat >archive
sum=$(sha256sum <archive)
if [ "${sum%% *}" != "$1" ]; then
	echo "config-push: the upload was cut off" >&2
	exit 1
fi
# Root's, whoever has the files on the workstation.
tar -xof archive
rm archive
printf '%s\n' "$1" >name

# What the services it starts write is not the push's: it gets the usual modes.
umask 022
setsid ucode -L "${directory}/*.uc" push.uc push </dev/null >log 2>&1 &
printf '%s\n' "$!" >process
trap - EXIT
