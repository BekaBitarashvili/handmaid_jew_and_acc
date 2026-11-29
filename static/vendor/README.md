# Vendored JavaScript

Pinned copies, served from our own origin (no CDN; keeps the CSP simple).

- Alpine is the **CSP build** (no `new Function`): attribute expressions must be single
  expressions; anything more goes into a component in `static/js/site.js`.
- jQuery UI is used only by the admin (django-modeltranslation's language tabs, via
  `JQUERY_UI_URL` in settings), which would otherwise load it from Google's CDN.

Each file was extracted from the official npm tarball after verifying the
registry's `dist.integrity` (sha512) hash.

| File | Package | Version | Source file in tarball |
|---|---|---|---|
| `htmx-2.0.11.min.js` | `htmx.org` | 2.0.11 | `dist/htmx.min.js` |
| `alpine-csp-3.17.5.min.js` | `@alpinejs/csp` | 3.17.5 | `dist/cdn.min.js` |
| `jquery-ui-1.14.2.min.js` | `jquery-ui` | 1.14.2 | `dist/jquery-ui.min.js` |

To upgrade: download the new version the same way, keep the version in the
filename, update `templates/base.html` and this table.
