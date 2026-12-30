# Contributing

Thanks for considering a contribution to quota-router.

## Ways to help

- Report a bug or an unclear install step: open an issue with your Hermes version, OS and the exact command you ran.
- Propose a new provider/quota adapter or a capability board: start an issue first so we agree on the data shape.
- Improve docs: fixes to `README.md` or `docs/` are always welcome.
- Code: keep changes small and focused; one topic per pull request.

## Development setup

Requirements: Python 3.11+, Node 18+ (frontend build), Hermes Agent >= 1.1.2 (for integration testing).

```sh
# frontend: single source in plugin/frontend/src/ui.js → two dist outputs
node plugin/frontend/build.mjs
node --check plugin/dashboard/dist/index.js && node --check plugin/desktop/plugin.js

# offline tests (no Hermes host / no credentials needed)
python3 tests/test_oauth_login.py

# main router tests: run inside a Hermes host environment for the full suite;
# without the host, the SDK and live decision-model checks are skipped automatically
python3 tests/test_main_router.py
```

CI runs exactly the commands above on every push / pull request.

## Ground rules

- Never commit API keys, OAuth tokens, session files or `.env` (`.gitignore` already covers the usual names).
- Do not add self-updating code or code that rewrites installed plugin files at runtime.
- Keep network calls explicit: new data sources must be easy to disable and must degrade gracefully when offline.
- Frontend: edit `plugin/frontend/src/ui.js` only; regenerate `dashboard/dist/index.js` and `desktop/plugin.js` with the build script and commit both.

## Code style

- Python: standard library first, type hints where practical, no third-party runtime dependencies beyond what Hermes provides.
- Keep comments short and useful; prefer clear names over clever abstractions.

## Submitting

Open a pull request against `main`. Link the related issue, describe what you tested, and include the commands you ran.
By contributing you agree your contributions are licensed under the MIT License.
