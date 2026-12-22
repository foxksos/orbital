#!/bin/sh
# Write deploy/.env: the domain, the user, and the hash of a new random password.
# The password is printed once and not kept anywhere.
set -eu
cd "$(dirname "$0")"

if [ $# -ne 2 ]; then
	echo "usage: deploy/setup.sh DOMAIN USER   (for example: orbital.example.com ada)" >&2
	exit 2
fi
case "$1" in "" | *[!A-Za-z0-9.-]*) echo "not a domain name: $1" >&2; exit 2 ;; esac
case "$2" in "" | *[!A-Za-z0-9._-]*) echo "use letters, digits, dot, dash or underscore: $2" >&2; exit 2 ;; esac
if [ -e .env ]; then
	echo "deploy/.env exists already. To set a new password, move it away and run this again." >&2
	exit 1
fi

password=$(od -An -N 16 -tx1 /dev/urandom | tr -d ' \n')
hash=$(printf '%s\n' "$password" | docker run --rm --interactive caddy:2.11.9-alpine caddy hash-password)
case "$hash" in '$2'*) ;; *) echo "could not hash the password" >&2; exit 1 ;; esac

umask 077
# Single quotes: Compose would read the hash's $ signs as variables.
cat >.env <<END
ORBITAL_DOMAIN=$1
ORBITAL_USER=$2
ORBITAL_PASSWORD_HASH='$hash'
END
echo "Wrote deploy/.env."
echo
echo "  user      $2"
echo "  password  $password"
echo
echo "Save the password in your password manager now: it is not stored."
