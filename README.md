# ⚡ Visualize

**Turn any idea into a beautiful HTML visualization — with one prompt.**

A [Claude Code](https://code.claude.com) plugin that creates stunning, self-contained HTML visualizations from natural language. Slide decks, dashboards, infographics, flowcharts, timelines, and more — all as single HTML files you can open anywhere.

> **This fork** ([cbj1931/visualize](https://github.com/cbj1931/visualize)) of
> [careerhackeralex/visualize](https://github.com/careerhackeralex/visualize) delivers every file
> **offline and network-free**: fonts and libraries are embedded and verified against the npm registry,
> and a Content-Security-Policy blocks all requests. It also fixes counter, slide and chart bugs in the
> skeleton and examples. See [Offline & integrity](#offline--integrity).

> HTML is not a "website." It's a visualization tool. Code is cheap. Everyone should feel empowered to visualize anything.

## What It Does

Describe what you want to visualize → get a production-quality HTML file.

```
You: "Create a pitch deck for my AI startup"
→ pitch-deck.html (interactive slides, dark/light themes, keyboard nav, export to PNG/PDF)

You: "Visualize this CSV data as a dashboard"
→ sales-dashboard.html (KPI cards, Chart.js graphs, responsive grid)

You: "Make an infographic about remote work trends"
→ remote-work-infographic.html (big stats, scroll animations, print-ready)
```

### Supported Visualization Types

| Type | Description |
|------|-------------|
| 🎯 **Slide Deck** | Presentations with keyboard nav, transitions, speaker notes |
| 📊 **Dashboard** | KPI cards, charts, metrics — Chart.js powered |
| 📈 **Infographic** | Scrollable visual storytelling with animations |
| 🔀 **Flowchart** | Process diagrams, decision trees, architecture diagrams |
| 📅 **Timeline** | Chronological events, roadmaps, milestones |
| ⚖️ **Comparison** | Side-by-side features, pros/cons matrices |
| 📉 **Data Viz** | Bar, line, pie, radar charts from raw data |
| 📄 **One-Pager** | Landing pages, summaries, briefs |
| 🧠 **Mind Map** | Concept relationships, brainstorming visuals |
| 📋 **Kanban** | Status boards, categorized item tracking |

## Why This Over Gamma / Canva / PowerPoint?

| | Gamma/Canva | PowerPoint | **Visualize** |
|---|---|---|---|
| **Cost** | $10-40/mo | $100+ license | **Free** |
| **Output** | Proprietary | .pptx | **Standard HTML** |
| **Customization** | Template-limited | Manual | **Infinite** |
| **Interactivity** | Limited | None | **Full HTML/CSS/JS** |
| **AI-native** | Bolted-on | Copilot add-on | **Core workflow** |
| **Offline** | No | Yes | **Yes — no network requests at all** |
| **Version control** | No | Barely | **Yes (it's text)** |
| **File size** | N/A | 10MB+ | **~0.1–4 MB (libraries embedded)** |

## Features

Every visualization includes:

- 🌙 **Dark / Light / Auto themes** — toggle via hamburger menu, persisted to localStorage
- 📥 **Download as PNG** — 2x retina quality via html-to-image
- 🖨️ **Print / Save PDF** — optimized `@media print` styles
- 📱 **Responsive** — works on desktop, tablet, and mobile
- ⌨️ **Keyboard navigation** — arrow keys for slide decks
- 🎨 **Beautiful defaults** — professional typography, HSL color system, 8px spacing grid
- 📦 **Single file** — everything inline, fonts and libraries included; nothing is fetched when it opens
- ♿ **Accessible** — semantic HTML, WCAG AA contrast

### Libraries (used when beneficial, embedded in the file)

- [Chart.js](https://www.chartjs.org/) — beautiful charts with zero config
- [D3.js](https://d3js.org/) — complex custom data visualizations
- [Mermaid](https://mermaid.js.org/) — diagrams from text definitions
- [Three.js](https://threejs.org/) — 3D visualizations
- [Leaflet](https://leafletjs.com/) — interactive maps
- [Reveal.js](https://revealjs.com/) — full-featured slide engine

## Offline & integrity

After writing a draft, the skill runs `skills/visualize/scripts/embed.py <file> --verify`:

- npm code is taken from the registry tarball and checked against its sha512 integrity — never from a CDN
- version ranges resolve to `scripts/lock.json` or to a release at least 7 days old
- `lock.json` pins sha256 for every tested file; cached files are re-hashed on each use
- unverifiable sources (Tailwind Play CDN, tile servers, image hosts) are refused
- Google Fonts are embedded per unicode-range
- a CSP meta tag blocks all network access; the page is rendered offline to check for errors or a blank screen

Requires Python 3 (standard library only) and Edge or Chrome for `--verify`.
Details: [skills/visualize/references/offline.md](skills/visualize/references/offline.md).

## Installation

### Claude Code Plugin (recommended)

```bash
# Step 1: Add the marketplace (one-time)
claude plugin marketplace add cbj1931/visualize

# Step 2: Install the plugin
claude plugin install visualize@cbj1931
```

To update later:
```bash
claude plugin marketplace update cbj1931
claude plugin update visualize@cbj1931
```

If the upstream plugin (`visualize@careerhackeralex`) is installed, uninstall it first so only one
`visualize` skill is active.

### Manual Installation

```bash
# Clone the repo
git clone https://github.com/cbj1931/visualize.git

# Claude Code auto-discovers plugins with .claude-plugin/plugin.json
# Just open Claude Code in the cloned directory, or add it as a plugin dir:
claude plugin install --plugin-dir /path/to/visualize
```

## Usage

Once installed, just ask Claude Code to visualize anything:

```
"Create a presentation about our Q4 results"
"Visualize this data as a dashboard: [paste CSV/JSON]"
"Make an infographic summarizing this article: [paste URL]"
"Show me a flowchart of our deployment process"
"Create a timeline of AI milestones"
```

The skill triggers automatically on visualization-related requests.

## Examples

See the [`examples/`](examples/) directory for sample outputs.

## Project Structure

```
visualize/
├── .claude-plugin/
│   └── plugin.json             # Plugin manifest
├── skills/
│   └── visualize/
│       ├── SKILL.md            # Core skill instructions
│       ├── scripts/            # embed.py (offline embedding + verify), lock.json
│       └── references/         # Design system, skeleton, patterns, offline.md
├── examples/                   # 15 sample HTML outputs
├── eval/                       # Quality assurance & eval loop
├── research/                   # Design research notes
├── CLAUDE.md                   # Claude Code context file
├── README.md                   # This file
└── LICENSE                     # MIT
```

## How It Works

1. You describe what you want to visualize
2. Claude Code reads the skill instructions (design system, patterns, best practices)
3. It generates a single `.html` file with inline CSS/JS
4. `embed.py` embeds fonts and libraries, locks down the network and checks the page renders offline
5. Open in any browser — done

The skill encodes professional design knowledge (typography scales, color theory, spacing rhythm, animation best practices) so every output looks polished without manual design work.

## Contributing

We use a systematic evaluation loop to improve quality:

1. **Generate** — run test cases from `eval/stress-tests.md`
2. **Evaluate** — score outputs using the 8-dimension rubric
3. **Fix the skill** — update `SKILL.md` or references (not individual outputs)
4. **Re-evaluate** — verify the fix works across test cases
5. **Ship** when overall score ≥ 9.0 with no dimension below 8

See [`eval/LOOP.md`](eval/LOOP.md) for the full methodology.

### Quality Bar

We aim to produce visualizations that people would:
- Screenshot and share on social media
- Use in a real meeting without embarrassment
- Prefer over Gamma/Canva output
- Ask "how did you make this?"

The bar is not "good for AI-generated." The bar is **"good, period."**

## License

MIT — use it however you want.

## Credits

Built by [Career Hacker Alex](https://youtube.com/@CareerHackerAlex) (커리어해커 알렉스).
Offline delivery and bug fixes in this fork by [cbj1931](https://github.com/cbj1931).

기술로 선한영향력을 만들고 싶습니다 — Create positive impact through technology.
