# ops-github-link

Intercepts Ctrl/Cmd-clicked GitHub issue and PR URLs matching `ops-config.json` and routes them through `plugins/herdr-ops/action-preview-link.sh` (`ghzinga` split with `gh` fallback, per ADR 0003).

## What you see
- Headless link handler mod (`link.js`); minimal status panel only if placed manually.

## How it behaves
- Ignores non-GitHub URLs and repos not allowed by `ops_config.py match-url`.
- Returns `false` for unmatched URLs so normal browser opening still runs.

## Built from
- `herdr` APIs: `exec`, `home`, `theme`.
- Programs run: `python3 -B <home>/.config/herdr/scripts/ops_config.py match-url <url>` and `bash <home>/.config/herdr/plugins/herdr-ops/action-preview-link.sh <url>`.

## Watch out
- Add `"ops-github-link"` to `"link_handlers"` in your `Herdr.app` layout JSON to activate.

## Done when
- `herdr-app check ~/.config/herdr-app/mods/ops-github-link` exits cleanly.
