# Examples

Four runs of fab from start to finish. Each folder has the exact command and
the output it gave on 2026-12-14. The parts are written by
[`lib/parts.mjs`](lib/parts.mjs) into `out/` when an example runs: the
repository tracks no CAD files.

| Example | What it shows | Needs |
|---|---|---|
| [1. A prompt, a part, and quotes for it](01-prompt-to-quote/README.md) | Claude Code models a plate with `cad`, then the `fab-quote` skill compares four vendors by running `fab` | `claude`, `cad`, Chrome |
| [2. A sheet-metal plate](02-sheet-plate/README.md) | A DXF checked by OSH Cut's API and priced on SendCutSend's website | Chrome |
| [3. A printed bracket](03-print-bracket/README.md) | One STL priced at JLCPCB, PCBWay, Craftcloud and Sculpteo | Chrome |
| [4. Bought parts](04-bom-search/README.md) | A short BOM searched at DigiKey, Mouser and Nexar | Your own API keys |

Build fab first, from the repository's root:

```sh
npm ci --workspace @cad/fab
npm run build --workspace @cad/fab
```

An example uploads a part only to the vendors whose switch is on its command
line. Without a switch that vendor answers `not-configured`. No example orders
anything: fab has no command for it and stops at the price.

## Videos

| Video | What it is |
|---|---|
| [From a part to the cheapest quote](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-visual-demo.mp4) | Example 1's plate in the text-to-cad viewer, the three vendor pages as Chrome showed them, and the four prices side by side |
| [An agent quotes a part it just made](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-agent-quote.mp4) | Example 1's session, replayed from its recorded tool calls with the waits shortened |
| [A live browser quote at SendCutSend](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-sendcutsend-live-quote.mp4) | Example 2's run, with SendCutSend's page as Chrome showed it |
| [The demo script](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-demo.mp4) | `npm run demo` with nothing configured: vendors, limits and links, no prices |

The terminal in each video is drawn from the real output, not filmed, so no
desktop is shown. The viewer and the vendor pages are recordings of the
browser (`FAB_BROWSER_RECORD_VIDEO` for the pages fab drove), with the vendor
pages sped up.
