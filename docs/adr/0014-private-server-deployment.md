# 0014: One person's server, with the login in front of the app

- Status: accepted (2026-12-22)

## Context

ORBITAL ran on one machine, with no login: whoever reached it could edit the
library, start downloads and read PDFs that arXiv licenses for personal use.
Its user wants it in a browser from anywhere, for themselves alone, on their
own server.

## Decision

- **The login is Caddy's HTTP basic authentication, over HTTPS only,** in front
  of every address. ORBITAL has no users, sessions or permissions to get wrong,
  and an unauthenticated request never reaches its code. The password is
  generated (128 bits), so guessing is hopeless without a lockout.
- **A separate Compose file** (`deploy/compose.yml`). The one at the root stays
  for a laptop, bound to 127.0.0.1. The server's refuses to start without a
  domain and a password hash.
- **Two networks:** Caddy reaches the web app, the web app reaches the API.
- **Read-only containers without capabilities**; only `/data` and scratch
  space can be written.
- **Backups come from the app** (`orbital db backup`): SQLite's online backup,
  then the files it refers to. Copying a live database file can give a broken
  copy. A restore checks the archive and the database, and only fills an empty
  data directory.
- **A content policy with inline scripts allowed.** Next writes page data as
  inline scripts; a nonce would make every page dynamic. ORBITAL renders no
  HTML from papers or data, so the rest of the policy carries the weight.

## Consequences

- One user. More would need real accounts, and rules for whose papers are
  whose.
- A public, read-only ORBITAL would be a different build: without the library's
  files, edits and downloads. Not planned.
- CI starts this stack on every push and checks it from outside
  (`deploy/test.sh`): logins, headers, closed ports, a backup.
