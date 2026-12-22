# ORBITAL on your own server

One person's ORBITAL, open from any browser: HTTPS and a login in front, nothing
else reachable. Decided in [ADR 0014](adr/0014-private-server-deployment.md).

## What you need

- A Linux server with Docker Engine and Compose 2.24 or newer. 4 GB of memory
  and 20 GB of disk are comfortable: the containers use about 200 MB at rest,
  reports and big PDFs need more for a while, and papers add up.
- A domain name whose A (and AAAA, if the server has IPv6) record points at the
  server.
- Ports 80 and 443 reachable from the internet, for the site and its
  certificate. Keep everything else closed but SSH.

## Set it up

On the server:

```bash
git clone https://github.com/foxksos/orbital.git
```

```bash
cd orbital
```

With your own domain and a user name of your choice:

```bash
./deploy/setup.sh orbital.example.com ada
```

This prints a new random password once: save it in your password manager. Only
its hash is kept, in `deploy/.env`.

```bash
docker compose -f deploy/compose.yml up --detach --build --wait
```

Open `https://` and your domain. The first visit can take a minute, while the
server gets its certificate; if it fails, look at
`docker compose -f deploy/compose.yml logs caddy`.

Check it from the server itself, with your user name and password:

```bash
./deploy/test.sh ada PASSWORD
```

## Bring your data

A new server starts empty. To move the library, catalog and downloads from your
computer, make a backup there (in `services/api`):

```bash
uv run orbital db backup orbital.tar.gz
```

Copy it to the server, and restore it **before the first start**, or after
`docker compose -f deploy/compose.yml down` and removing the empty
`orbital-server_orbital-data` volume. A restore never overwrites a database.

```bash
docker compose -f deploy/compose.yml run --rm -T --no-deps api orbital db restore - < orbital.tar.gz
```

## Back it up

This works while ORBITAL runs, and keeps the newest 14 in `deploy/backups`:

```bash
./deploy/backup.sh
```

Every night at 03:17, with `crontab -e` (your path instead of `/home/ada`):

```
17 3 * * * /home/ada/orbital/deploy/backup.sh
```

**Copy backups off the server** as well: one on the same disk is lost with it.
They hold your papers and notes, unencrypted.

## Update it

Back up first, then:

```bash
git pull
```

```bash
docker compose -f deploy/compose.yml up --detach --build --wait
```

The database moves to a new version by itself, but not back. Going back to an
older ORBITAL means restoring a backup made with it. Once a
month, even when nothing changed, fetch the base images' security fixes and run
the `up` command again:

```bash
docker compose -f deploy/compose.yml build --pull
```

## Change the password

Move `deploy/.env` away, run `deploy/setup.sh` again, then the `up` command.

## What protects it

| | |
| --- | --- |
| Login | Every address, static files and API included. A random 128-bit password; only its bcrypt hash is stored. The stack refuses to start without one. |
| Transport | HTTPS only; Caddy gets and renews the certificate. HSTS for a year. |
| Reach | Only Caddy has ports. It cannot reach the API: only the web app can, and it forwards `/health` and `/v1` alone. |
| Other sites | A page elsewhere cannot use your login: the API refuses requests a browser marks as cross-site. A content policy keeps pages to this site's own scripts. |
| Containers | No root rights to gain, no capabilities, read-only file systems, memory and process limits. |

What it does not do: there is one user, no sign-out button (close the browser)
and no lockout after wrong passwords, which a password this long does not need.
Do not replace it with a short one. Sharing the login shares your papers, and
arXiv's license lets you keep its PDFs for yourself, not pass them on.
