#!/bin/sh
# Check a server stack from outside, on this machine (CI does, with DOMAIN localhost):
#   deploy/test.sh USER PASSWORD
# Reads only, but for one backup in a temporary folder.
set -eu
cd "$(dirname "$0")"
login="$1:$2"
domain=$(sed -n 's/^ORBITAL_DOMAIN=//p' .env)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
failed=0

get() { # expected status, what, curl arguments...
	want=$1 what=$2
	shift 2
	# --insecure: localhost's certificate is Caddy's own; connect here, whatever DNS says.
	got=$(curl --silent --insecure --noproxy "$domain" --resolve "$domain:443:127.0.0.1" \
		--resolve "$domain:80:127.0.0.1" --max-time 30 --dump-header "$tmp/headers" \
		--output "$tmp/body" --write-out '%{http_code}' "$@") || true
	if [ "$got" = "$want" ]; then echo "ok    $what: $got"; else echo "FAIL  $what: $got, not $want"; failed=1; fi
}
check() { # what, command...
	what=$1
	shift
	if "$@" >/dev/null 2>&1; then echo "ok    $what"; else echo "FAIL  $what"; failed=1; fi
}

site="https://$domain"
get 308 "plain HTTP moves to HTTPS" "http://$domain/"
for path in / /data /api/health /api/v1/library/papers /favicon.svg; do
	get 401 "$path without a login" "$site$path"
done
get 401 "a wrong password" --user "$1:wrong" "$site/"
get 401 "an upload without a login" --data-binary x "$site/api/v1/library/import/pdf"
get 200 "the app" --user "$login" "$site/"
check "a content policy" grep -qi "^content-security-policy: default-src 'self'" "$tmp/headers"
check "HSTS" grep -qi "^strict-transport-security:" "$tmp/headers"
get 200 "the API through the app" --user "$login" "$site/api/health"
check "storage works" grep -q '"storage":{"ok":true' "$tmp/body"
get 404 "the API's own docs stay inside" --user "$login" "$site/api/docs"
get 403 "another site's request" --user "$login" --header "Sec-Fetch-Site: cross-site" "$site/api/v1/library/papers"
for port in 3000 8000 2019; do
	if curl --silent --noproxy '*' --max-time 3 --output /dev/null "http://127.0.0.1:$port/"; then
		echo "FAIL  port $port answers"
		failed=1
	else echo "ok    port $port is closed"; fi
done
check "a backup" ./backup.sh "$tmp"
check "the backup holds the database" sh -c "tar -tzf '$tmp'/orbital-*.tar.gz | grep -qx orbital.db"
exit $failed
