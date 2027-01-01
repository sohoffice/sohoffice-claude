---
name: slidev
description: Create and present web-based slidedecks for developers using Slidev with Markdown, Vue components, code highlighting, animations, and interactive features. Use when building technical presentations, conference talks, code walkthroughs, teaching materials, or developer decks.
---

# Slidev - Presentation Slides for Developers

Web-based slides maker built on Vite, Vue, and Markdown.

## When to Use

- Technical presentations or slidedecks with live code examples
- Syntax-highlighted code snippets with animations
- Interactive demos (Monaco editor, runnable code)
- Mathematical equations (LaTeX / Typst) or diagrams (Mermaid, PlantUML)
- Record presentations with presenter notes
- Export to PDF, PPTX, PNG, standalone HTML, or host as SPA
- Code walkthroughs for developer talks or workshops

## Prerequisites

Slidev is a Node.js project. Before creating or running a deck, check that the machine has:

- **Node.js >= 22.22.0**: `node -v`. If it is missing or older, install the LTS release from https://nodejs.org or use a version manager such as `nvm` or `fnm`.
- **pnpm** (recommended package manager): `pnpm -v`. If it is missing, run `npm i -g pnpm` or `corepack enable`. npm, yarn, and bun also work; replace `pnpm` in the commands below.

Do not assume a development setup exists. If either check fails, walk the user through the installation before running any Slidev command.

## Quick Start

```bash
pnpm create slidev                       # Create project (default: starter with anime + mermaid)
pnpm create slidev --template full-demo  # Create full showcase with all optional addons
pnpm run dev                             # Start dev server (opens http://localhost:3030)
pnpm run build                           # Build static SPA
pnpm run export                          # Export to PDF (requires @slidev/export + playwright-chromium)
pnpm slidev migrate                      # Detect & install optional v54 packages for existing decks
```

Use the existing project's scripts and package manager. Read the dev server's reported URL; port 3030 is the default, but another port may be selected.

## Authoring and Preview

Preserve an existing deck's theme and conventions when making focused edits. Choose the composition and tools that serve the material; built-in layouts are starting points, and custom Vue components, layouts, and CSS can extend them.

Load references for the features you need:

- Visual composition: [image layouts](references/core-layouts.md#image-layouts), [custom layouts](references/core-layouts.md#custom-layouts), [fonts](references/core-headmatter.md#fonts), [theme configuration](references/core-headmatter.md#theme--appearance), [scoped CSS](references/style-scoped.md), and [custom Vue components](references/core-components.md#custom-components). Put custom Vue components in `components/` and local images in `public/`, referenced as `/image.png`.
- Explanations and interaction: [click reveals](references/core-animations.md), [Magic Move](references/code-magic-move.md), [Mermaid](references/diagram-mermaid.md), or [runnable code](references/editor-monaco-run.md), as appropriate.
- Delivery: [exporting](references/core-exporting.md) for PDF/PPTX/images; [hosting](references/core-hosting.md) when publishing a web presentation is requested.

Use available browser tools, including an agent's built-in browser when available, to review the rendered slides and relevant click states. After editing, inspect the hot-reloaded result and refine the affected slides. [MCP navigation](references/tool-mcp.md) can select a slide and click state, but does not capture its appearance. Without browser tools, inspect exported slide images with available image tools and state any checks that remain unavailable.

When export is requested, inspect the exported artifact too; see [exporting](references/core-exporting.md) for format-specific checks and limitations.

## Reference Loading Guidance

This file is an index. For non-trivial decks, load the relevant files from `references/` before writing or editing slides. In particular:

- Dense generated slides, large diagrams, wide tables, or long code: [layout-content-fit](references/layout-content-fit.md), [layout-transform](references/layout-transform.md), [layout-zoom](references/layout-zoom.md), and [code-max-height](references/code-max-height.md)
- Mermaid diagrams: [diagram-mermaid](references/diagram-mermaid.md) plus [layout-content-fit](references/layout-content-fit.md)
- Export behavior: [core-exporting](references/core-exporting.md), [build-pdf](references/build-pdf.md), and [core-hosting](references/core-hosting.md)
- Advanced Markdown syntax: [core-syntax](references/core-syntax.md), [syntax-comark](references/syntax-comark.md), and [syntax-block-frontmatter](references/syntax-block-frontmatter.md)

When creating slides for export, treat a successful build as necessary but not sufficient. Check that visible content fits the slide canvas and remains readable in the browser or exported artifact.

## Basic Syntax

```md
---
theme: default
title: My Presentation
---

# First Slide

Content here

---

# Second Slide

More content

<!--
Presenter notes go here
-->
```

- `---` separates slides
- First frontmatter = headmatter (deck config)
- HTML comments = presenter notes

## Core References

| Topic | Description | Reference |
|-------|-------------|-----------|
| Markdown Syntax | Slide separators, frontmatter, notes, code blocks | [core-syntax](references/core-syntax.md) |
| Animations | v-click, v-clicks, motion, transitions | [core-animations](references/core-animations.md) |
| Headmatter | Deck-wide configuration options | [core-headmatter](references/core-headmatter.md) |
| Frontmatter | Per-slide configuration options | [core-frontmatter](references/core-frontmatter.md) |
| CLI Commands | Dev, build, export, theme commands | [core-cli](references/core-cli.md) |
| Components | Built-in Vue components | [core-components](references/core-components.md) |
| Layouts | Built-in slide layouts | [core-layouts](references/core-layouts.md) |
| Exporting | PDF, PPTX, PNG export options | [core-exporting](references/core-exporting.md) |
| Hosting | Build and deploy to various platforms | [core-hosting](references/core-hosting.md) |
| Global Context | $nav, $slidev, composables API | [core-global-context](references/core-global-context.md) |

## Feature Reference

### Code & Editor

| Feature | Usage | Reference |
|---------|-------|-----------|
| Line highlighting | `` ```ts {2,3} `` | [code-line-highlighting](references/code-line-highlighting.md) |
| Click-based highlighting | `` ```ts {1\|2-3\|all} `` | [code-line-highlighting](references/code-line-highlighting.md) |
| Line numbers | `lineNumbers: true` or `{lines:true}` | [code-line-numbers](references/code-line-numbers.md) |
| Scrollable code | `{maxHeight:'100px'}` | [code-max-height](references/code-max-height.md) |
| Code tabs | `::code-group` (requires `comark: true`) | [code-groups](references/code-groups.md) |
| Monaco editor | `` ```ts {monaco} `` | [editor-monaco](references/editor-monaco.md) |
| Run code | `` ```ts {monaco-run} `` | [editor-monaco-run](references/editor-monaco-run.md) |
| Edit files | `<<< ./file.ts {monaco-write}` | [editor-monaco-write](references/editor-monaco-write.md) |
| Code animations | `` ````md magic-move `` | [code-magic-move](references/code-magic-move.md) |
| TypeScript types | `` ```ts twoslash `` | [code-twoslash](references/code-twoslash.md) |
| Import code | `<<< @/snippets/file.js` | [code-import-snippet](references/code-import-snippet.md) |

### Diagrams & Math

| Feature | Usage | Reference |
|---------|-------|-----------|
| Mermaid diagrams | `` ```mermaid `` _(optional `@slidev/addon-mermaid`)_ | [diagram-mermaid](references/diagram-mermaid.md) |
| PlantUML diagrams | `` ```plantuml `` | [diagram-plantuml](references/diagram-plantuml.md) |
| LaTeX math (KaTeX) | `$inline$`, `$$block$$`, `` ```katex `` _(optional `@slidev/addon-katex`)_ | [diagram-latex](references/diagram-latex.md) |
| Typst math & diagrams | `math: typst` or `` ```typst `` _(optional `@slidev/addon-typst`)_ | [diagram-typst](references/diagram-typst.md) |

### Layout & Styling

| Feature | Usage | Reference |
|---------|-------|-----------|
| Canvas size | `canvasWidth`, `aspectRatio` | [layout-canvas-size](references/layout-canvas-size.md) |
| Content fit | Split dense slides, constrain overflow, verify exports | [layout-content-fit](references/layout-content-fit.md) |
| Zoom slide | `zoom: 0.8` | [layout-zoom](references/layout-zoom.md) |
| Scale elements | `<Transform :scale="0.5">` | [layout-transform](references/layout-transform.md) |
| Layout slots | `::right::`, `::default::` | [layout-slots](references/layout-slots.md) |
| Scoped CSS | `<style>` in slide | [style-scoped](references/style-scoped.md) |
| Global layers | `global-top.vue`, `global-bottom.vue` | [layout-global-layers](references/layout-global-layers.md) |
| Draggable elements | `v-drag`, `<v-drag>` | [layout-draggable](references/layout-draggable.md) |
| Icons | `<mdi-icon-name />` | [style-icons](references/style-icons.md) |

### Animation & Interaction

| Feature | Usage | Reference |
|---------|-------|-----------|
| Click animations | `v-click`, `<v-clicks>` | [core-animations](references/core-animations.md) |
| Anime.js animations | `v-anime`, `useAnime()` _(recommended; optional `@slidev/addon-anime`)_ | [animation-anime](references/animation-anime.md) |
| Rough markers | `v-mark.underline`, `v-mark.circle` | [animation-rough-marker](references/animation-rough-marker.md) |
| Drawing mode | Press `C` or config `drawings:` | [animation-drawing](references/animation-drawing.md) |
| Direction styles | `forward:delay-300` | [style-direction](references/style-direction.md) |
| Note highlighting | `[click]` in notes | [animation-click-marker](references/animation-click-marker.md) |

### Syntax Extensions

| Feature | Usage | Reference |
|---------|-------|-----------|
| Comark syntax | `comark: true` + `{style="color:red"}` | [syntax-comark](references/syntax-comark.md) |
| Block frontmatter | `` ```yaml `` instead of `---` | [syntax-block-frontmatter](references/syntax-block-frontmatter.md) |
| Import slides | `src: ./other.md` | [syntax-importing-slides](references/syntax-importing-slides.md) |
| Merge frontmatter | Main entry wins | [syntax-frontmatter-merging](references/syntax-frontmatter-merging.md) |

### Presenter & Recording

| Feature | Usage | Reference |
|---------|-------|-----------|
| Recording | Press `G` for camera | [presenter-recording](references/presenter-recording.md) |
| Timer | `duration: 30min`, `timer: countdown`, per-slide `timesplit: +3m` | [presenter-timer](references/presenter-timer.md) |
| Remote control | `slidev --remote` | [presenter-remote](references/presenter-remote.md) |
| Ruby text | `notesAutoRuby:` | [presenter-notes-ruby](references/presenter-notes-ruby.md) |

### Export & Build

| Feature | Usage | Reference |
|---------|-------|-----------|
| Export options | `slidev export` | [core-exporting](references/core-exporting.md) |
| Build & deploy | `slidev build` | [core-hosting](references/core-hosting.md) |
| Build with PDF | `download: true` | [build-pdf](references/build-pdf.md) |
| Cache images | Automatic for remote URLs | [build-remote-assets](references/build-remote-assets.md) |
| OG image | `seoMeta.ogImage` or `og-image.png` | [build-og-image](references/build-og-image.md) |
| SEO tags | `seoMeta:` | [build-seo-meta](references/build-seo-meta.md) |

**Export prerequisite**: CLI static export (`pdf`/`pptx`/`png`/`md`) uses optional `@slidev/export` and `playwright-chromium` (`slidev export --format html` needs neither). For browser launch, timeout, or rendering errors, diagnose the reported cause; see [export troubleshooting](references/core-exporting.md#troubleshooting).

### Editor & Tools

| Feature | Usage | Reference |
|---------|-------|-----------|
| Built-in & optional addons | Auto-detected addons & `slidev migrate` | [tool-builtin-addons](references/tool-builtin-addons.md) |
| Side editor | Click edit icon | [editor-side](references/editor-side.md) |
| VS Code extension | Install `antfu.slidev` | [editor-vscode](references/editor-vscode.md) |
| Prettier | `prettier-plugin-slidev` | [editor-prettier](references/editor-prettier.md) |
| Eject theme | `slidev theme eject` | [tool-eject-theme](references/tool-eject-theme.md) |
| MCP server (AI agents) | `http://localhost:<port>/__mcp` or `slidev mcp` _(optional deps)_ | [tool-mcp](references/tool-mcp.md) |

### Lifecycle & API

| Feature | Usage | Reference |
|---------|-------|-----------|
| Slide hooks | `onSlideEnter()`, `onSlideLeave()` | [api-slide-hooks](references/api-slide-hooks.md) |
| Navigation API | `$nav`, `useNav()` | [core-global-context](references/core-global-context.md) |

## Common Layouts

| Layout | Purpose |
|--------|---------|
| `cover` | Title/cover slide |
| `center` | Centered content |
| `default` | Standard slide |
| `two-cols` | Two columns (use `::right::`) |
| `two-cols-header` | Header + two columns |
| `image` / `image-left` / `image-right` | Image layouts |
| `iframe` / `iframe-left` / `iframe-right` | Embed URLs |
| `quote` | Quotation |
| `section` | Section divider |
| `fact` / `statement` | Data/statement display |
| `intro` / `end` | Intro/end slides |

## Resources

- Documentation: https://sli.dev
- Theme Gallery: https://sli.dev/resources/theme-gallery
- Showcases: https://sli.dev/resources/showcases

## sohoffice: local notes

This section is not upstream: sohoffice-claude adds it to the official skill, as [UPSTREAM.md](UPSTREAM.md) says. Where it differs from the sections above, it wins. A project's own instructions win over both: where they say how its decks are built, served or handed to the Owner, such as a presenting role that serves decks at a URL, follow them and not this section.

### Setup

- **One project per deck.** Each deck is a folder with its own `package.json`; create it where the work it belongs to says, never in this skill's folder.
- **Create it without prompts.** `pnpm create slidev` asks questions an agent's shell cannot answer, offers to start a dev server that never returns, and empties a folder that is not empty. Create the deck by hand instead, in a new folder, with npm, whether or not pnpm is there:

  ```bash
  mkdir <deck> && cd <deck>
  npm init -y
  npm install -D @slidev/cli @slidev/theme-default @slidev/addon-mermaid @slidev/export playwright-chromium
  npx playwright install chromium
  printf '%s\n' node_modules .DS_Store dist '*.local' .vite-inspect .remote-assets components.d.ts > .gitignore
  ```

  Then write `slides.md`. Install every theme or addon the headmatter names in the same way. `npx playwright install chromium` fetches the browser that PDF, PNG and PPTX export use, since newer package managers do not run the install script that would. The `.gitignore` is the one `create slidev` writes.
- **Optional packages.** Since Slidev 54 most features are packages of their own, and a deck that uses one without its package fails to build or export, since an agent's shell cannot answer the prompt to install it. The command above always installs the ones for Mermaid diagrams (`@slidev/addon-mermaid`) and for PDF, PNG and PPTX export (`@slidev/export`). For any other, such as math or Monaco, run `npx slidev migrate --yes` in the deck's folder once `slides.md` is written: it finds the packages the slides use and installs those that are missing. [tool-builtin-addons](references/tool-builtin-addons.md) lists them.
- **Moving an older deck to Slidev 54.** In the deck's folder, run `npm uninstall @slidev/cli`, then the `npm install` and `npx playwright install chromium` lines above, then `npx slidev migrate --yes`. Without the uninstall, npm stays on the old version or stops on a dependency conflict; without the `npm install` line, exports fail, since `migrate` does not see that a deck is exported by hand.
- **Run the project's CLI.** The `slidev` commands in this skill and its references run the deck's own CLI: `npx slidev …` in the deck's folder. Never install `@slidev/cli` globally.
- **System libraries.** If Chromium fails to start for missing system libraries, installing them needs `sudo`: hand that to the Owner with the `runme` skill.

### Preview and check

- **Local only.** Start the dev server without `--remote`, `--bind 0.0.0.0` or `--tunnel`, and in the background: `--tunnel` publishes the deck on the internet. Use them only when the Owner asks.
- **Check what renders.** A session with no browser checks a slide by exporting it as an image and reading the image, as [layout-content-fit](references/layout-content-fit.md) asks: `npx slidev export --format png --range <n> --output <folder>` writes `<folder>/<n>.png`, and `--range 2,5-7` several at once. It first deletes everything in `<folder>`, so give it a folder of its own, such as `/tmp/<deck>-check`, never one that holds other files, such as `public/` or the outbox. The MCP server below moves to a slide but returns no picture.
- **PlantUML.** It sends each diagram's source to `plantuml.com` unless `plantUmlServer` names another; for content that must not leave the machine, use Mermaid.

### MCP server

Slidev's built-in MCP server ([tool-mcp](references/tool-mcp.md)) gives tools to list, read, edit, insert, remove and move slides. It is optional: editing the Markdown directly works as well. It needs a package of its own: `npm install -D @slidev/mcp` in the deck's folder.

- **Who gets it.** `claude mcp add` keeps the server in the local scope of the repository the command runs in, and every worktree of that repository shares it: each session started in any of them gets the server, connects to it, and can edit the deck. Add it only where that is wanted, and remove it when the deck is done (`claude mcp remove slidev-<deck>`).
- **Name and paths.** Name it `slidev-<deck>`, and give absolute paths, since sessions start in other folders.
  - With a dev server, started on a fixed port (`npx slidev --port <port>`): `claude mcp add --transport http slidev-<deck> http://localhost:<port>/__mcp`. The endpoint exists only while that server runs.
  - Without one: `claude mcp add slidev-<deck> -- <deck folder>/node_modules/.bin/slidev mcp <deck folder>/slides.md`. It edits the files and has no live navigation.
- **When it connects.** An MCP server connects when a session starts, so the session that adds it uses it only after a restart. A role session asks the Owner before restarting.

### Hand the deck to the Owner

Give the Owner a file that opens without Node:

- **PDF** for reading and sharing: `npx slidev export --output <name>.pdf`.
- **Standalone HTML** for the interactive deck, with clicks and animations: `npx slidev export --format html --output <name>.html`, one file that opens in a browser without a server.

Where the session runs decides how the file reaches the Owner:

- **On the Owner's Mac:** give the file's absolute path, or its md-preview URL where md-preview can show it.
- **On another machine,** such as `modern-caffeine`: put the files in `~/outbox/<name>/`, replacing what an earlier hand-over left there, and tell the Owner the command that copies them to `~/Desktop/<name>-playtest` on the Mac (the `sohoffice-claude` README, 〈把檔案交給 Owner（outbox）〉). From the `agent` account it is `outbox-pull <name>`; from another account, such as `claude`, it is `OUTBOX_HOST=<account>@<machine> outbox-pull <name>`. `<name>` holds only letters, digits, `_`, `-` and a `.` not at its start.
