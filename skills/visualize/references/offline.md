# Offline Delivery

Every visualization is delivered as a file that makes **no network requests**. Drafts may reference
libraries and fonts by URL; `scripts/embed.py` turns those URLs into embedded, verified copies.

## Why

A page that loads scripts from a CDN runs that code next to the user's data. If the CDN, a package
account or a domain is compromised (polyfill.io in 2024, the npm `debug`/`chalk` hijack in 2025), the
script can read every number on the page and send it anywhere. CDN pages also tell Google and jsDelivr
when and from where each file is opened, map tiles reveal which area is being viewed, and the page goes
blank offline or behind a firewall. Embedded files have none of these problems and look identical.

## Command

```
python <skill base directory>/scripts/embed.py <file>.html --verify
```

| Output | Meaning | Action |
|---|---|---|
| `npm ... [locked]` | file matched `lock.json` | none |
| `npm ... [verified against registry]` | new file, checked against the npm registry's sha512 | none (maintainers may `--update-lock`) |
| `NOT OFFLINE: ...` (exit 2) | something could not be embedded | remove or replace it, rerun |
| `console errors: N` (exit 1) | the page throws or tried to reach the network | fix, rerun |
| `page looks blank` (exit 1) | nothing visible rendered | fix, rerun |

The screenshot of the offline render is `~/.claude/visualize-offline/last-verify.png`; look at it.

## What embed.py trusts

- **npm code** — only from the package tarball on registry.npmjs.org, checked against the registry's
  sha512 integrity. jsDelivr and unpkg URLs are parsed for package, version and path; nothing is
  downloaded from them.
- **Version ranges** (`d3@7`) — resolve to a version in `lock.json` when one fits, otherwise to the newest
  release that is at least 7 days old (`--min-age-days`). Malicious releases are usually caught within
  hours; the delay keeps them out.
- **lock.json** — exact sha256 for every file tested with this skill. A mismatch stops the run.
- **Cache** — `~/.claude/visualize-offline/` (or `$VISUALIZE_OFFLINE_HOME`); every cached file is re-hashed
  on use, so a modified cache stops the run.
- **Google Fonts** — CSS and woff2 files over HTTPS, cached with their hash. Only the unicode-range files
  covering characters on the page are embedded.
- **Anything else** (`cdn.tailwindcss.com`, image hosts, tile servers) — refused.

## Writing pages that embed cleanly

- Scripts: classic `<script src="https://cdn.jsdelivr.net/npm/<pkg>@<version>/<file>">`.
- ES modules (Three.js): an importmap; embed.py rewrites each used entry to a `data:` module.
- Styles: plain CSS. No Tailwind Play CDN.
- Maps: Leaflet or SVG with embedded GeoJSON, no tile layer.
- No `fetch()` of remote data, no external images, no analytics, no web-font services other than Google Fonts.
- Fonts: Google Fonts `<link>` tags as in the skeleton.

## Size

Embedding adds the libraries to the file: about 0.1-0.4 MB for most pages, 0.5 MB with Chart.js and
Korean fonts, 1.3 MB with Three.js, 3.5-4 MB with Mermaid or a Reveal.js theme.
