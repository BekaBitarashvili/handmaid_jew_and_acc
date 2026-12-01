# handmaid_jew_and_acc

Online store for handmade jewelry and accessories — bilingual (Georgian / English),
guest checkout, built with Django, HTMX, Alpine.js and Tailwind CSS.

- Product & technical spec: [`docs/SPEC.md`](docs/SPEC.md)
- Conventions for contributors (and Claude): [`CLAUDE.md`](CLAUDE.md)

## Getting started (Windows PowerShell)

Requirements: [uv](https://docs.astral.sh/uv/) and Docker Desktop. No Node.js or GNU gettext needed.

```powershell
Copy-Item .env.example .env                      # then set DJANGO_SECRET_KEY, DEV_SUPERUSER_PASSWORD
uv sync                                          # Python 3.12 + dependencies
docker compose up -d db redis mailpit            # Postgres, Redis, mail catcher
uv run python scripts/tailwind.py build          # downloads the Tailwind CLI on first run
uv run python scripts/i18n.py compile            # Georgian translations (runs in Docker)
uv run python manage.py migrate
uv run python manage.py seed_demo
uv run python manage.py runserver
```

Open http://127.0.0.1:8000/ — it redirects to `/ka/`. While working on templates, run
`uv run python scripts/tailwind.py watch` in a second terminal.

| What | Where |
|---|---|
| Site | http://127.0.0.1:8000/ka/ · /en/ |
| Styleguide (DEBUG only) | http://127.0.0.1:8000/ka/_styleguide/ |
| Admin | http://127.0.0.1:8000/`ADMIN_URL` (from `.env`) |
| Emails (Mailpit) | http://127.0.0.1:8025/ |
| Health check | http://127.0.0.1:8000/healthz/ |

## Everyday commands

```powershell
uv run pytest                                    # tests (without the browser tests)
uv run pytest -m e2e --browser-channel msedge    # browser tests: keyboard purchase + axe (CSS built first)
uv run ruff check . ; uv run ruff format .       # lint + format (also run by pre-commit)
uv run python scripts/i18n.py make               # extract strings into locale/ka/…/django.po
uv run python scripts/i18n.py compile            # compile translations
docker compose --profile app up --build          # production-like run on :8000 (see below)
```

`docker compose --profile app up --build` runs the production settings with gunicorn, the
huey worker and a local S3 server (SeaweedFS on :8333, standing in for Cloudflare R2), over
plain HTTP, against the dev database. `s3-init` copies your dev `media/` folder into it so
the photos show. Admin sign-in needs HTTPS, so use it for the shop (and Lighthouse), not
the admin.

## Staff accounts and two-step sign-in

**Each person gets their own account** (Admin → Users → Add). Never share one login: the
order history, the lockout and the security emails are per account, and removing someone
is then just switching their account off ("Active" unticked).

**Two-step sign-in is required for every staff account, superusers included — no
exceptions.** The login asks for the username, the password and the 6-digit code from an
authenticator app (Google Authenticator, Microsoft Authenticator, Aegis, 2FAS, …).

- **First sign-in:** leave the code empty. The admin opens on a setup page (in Georgian):
  install the app, scan the QR code (or type the key), enter the code it shows. Then **ten
  backup codes** appear once: print them or keep them in a password manager, not on the
  same phone. Each backup code works once, instead of the app's code.
- **Lost phone, no backup codes left:** someone with server access runs
  `uv run python manage.py reset_2fa <username>` (in Docker:
  `docker compose exec web python manage.py reset_2fa <username>`). The next sign-in
  leads to the setup page again. The owner is emailed about every reset and every new
  authenticator.
- **Lockout:** 5 wrong passwords or codes for the same username from the same connection
  lock that pair for 1 hour; the owner notification email gets a message each time
  (username tried, IP, time). Admin → Sign-in attempts shows current lockouts; deleting
  the row (or `manage.py axes_reset_username <username>`) lifts one early.
- **Session:** the admin signs you out after 60 minutes without activity, and 12 hours
  after signing in at the latest.

## Site icon (favicon)

`static/brand/favicon.svg` is the single source (currently a placeholder stone mark).
To use the real logo: replace that SVG (square, opaque background), run
`uv run python scripts/build_favicons.py` to regenerate `favicon.ico` and
`apple-touch-icon.png`, and commit the three files. The `<link>` tags live in
`templates/components/favicons.html`.
