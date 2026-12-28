# AGENTS.md

Read `CLAUDE.md` before changing code: it holds the project rules, for every agent. This file holds only what is not there.
"Me" is Miguel. "(check)" marks a guess.

## Commands
- Install: `uv sync`, `uv run playwright install chromium`, then `npm ci` in `web/`.
- One Python file: `uv run pytest tests/test_detector.py -q` (one test: add `-k <name>`).
- All Python tests: `uv run pytest`, ~20 s on up to 8 processes. Without `web/node_modules`, the Astro crawl tests skip silently.
- Web tests, in `web/`: `npm test`, ~10 s, or ~20 s after a source change (it then builds three sites). One file: `npx vitest run test/format.test.ts`, ~2 s when it needs no built site.
- Typecheck, in `web/`: `npm run typecheck`. It does not cover `.astro` files. Python has no type checker.
- Lint: none is configured. Leave `ruff --fix` and formatters alone: ruff's defaults report ~690 findings.
- Lighthouse, in `web/`: `npm run build:fixtures`, then `npm run lhci` (it reads `web/dist`). `LHCI_SHARD=1/4` visits a quarter of the pages. A page under 0.94 gets three more visits, and their median decides.
- CI uses Node 22; this PC has Node 24.

## Production is one command away
- The `.env` on this PC holds the live R2 and Cloudflare keys. With them, `ctx.object_store` is the production bucket.
- `data/escapadinha.db` here is an old copy. `collect`, `airlines`, `enrich` and `special-offers` number their runs from it and write `archive/runs/<id>.json.gz` with no existence check, so they can replace production's archives.
- `escapadinha run` pulls the live database, migrates it to this checkout's `SCHEMA_VERSION` and pushes it back. From a branch with a newer schema, `master` then refuses to open it and the pipeline stops.
- `site deploy` publishes the working tree, uncommitted changes included, to the live site.
- Most CLI commands, read-only ones like `stats` too, migrate the local database and sync its routes from config when they open it.
- To try the CLI safely, use a checkout with no `.env` and no `R2_*` variables: the store is then `data/objects/`. Some worktrees have a `.env`, so look first.
- To analyse real data, download a daily backup (`backups/<date>/escapadinha.db`) outside the repo and open it with `backtest.open_copy`.

## Gotchas
- The GitHub repository is public (`docs/agents/issue-tracker.md` still says private). Keep personal and account details out of commits, issues and PRs.
- Before you take the next `D<n>` or `SCHEMA_VERSION`, look at the open PRs too. D82 and D83 are missing here because PR #126 has them.
- `npm run build:fixtures` overwrites `web/dist`. `scripts/export_reading.py` needs a real build there, so rebuild before you use it.
- Git converts line endings on this PC and there is no `.gitattributes`. Code that writes a committed file passes `newline="\n"`.
- Never `python -`, with a heredoc or anything else: it opens the REPL and hangs. Write a file, run it with `</dev/null`.
- A test can pass here and fail on the Linux runner. There, pytest's workers inherit `COLUMNS=80` from the main process, and `COLUMNS=80 LINES=24 uv run pytest` shows the same failure here. The runner also has no Chromium until the `Chromium` step of `tests.yml` installs it, before the parallel tests.
- Two Astro builds at once need a different `ASTRO_CACHE_DIR` each, or one reads the other's half-written cache. The second must also start after the first logs "Synced content" (`web/test/build-site.ts` does both).
- Web tests share one parsed document per page (`page()` in `web/test/html.ts`): read it, or copy the node before you change it. The `site` project runs without isolation, so a test must undo its global changes.
- "a source changed while the test sites were built" means that: run `npm test` again. Restore a line you broke on purpose only after the tests end.
- In a `browser` (jsdom) test, `new URL("..", import.meta.url)` is not a file URL. Use `fileURLToPath(import.meta.url)`.
- `boto3.client()` is not thread-safe, the client is. Read `ctx.object_store` once before `in_threads`, and never the database inside it.
- This PC is often busy with other programs. Compare CPU time, or repeat, before you call a change faster or slower.
- Other agent sessions share the main checkout, often with uncommitted work. Use a worktree for a new branch; do not switch, stash or reset here.

## Do not copy
- `from test_pipeline import ctx  # noqa: F401`, in many test files. Put new shared fixtures in `tests/conftest.py` (check).
- New logic in `pipeline.py` (2,900 lines). Put rules in a pure module and only the wiring there.
- `_dedupe_observations` in `db.py`, which commits its own work. A new migration step must not commit or roll back.
- Importing shared probe types through `google_flights.py` or `kayak.py`. Import them from `probe/engine.py`.
- A state file under `data/`. New state goes in the `meta` table.
- A test that waits for real time, or copies the code that edits `config.yaml`. Pass `sleep=` in, and use `tests/project.py`.

## Merging
- Merge a PR to `master` without asking me once other agents have reviewed it properly, their findings are fixed and every check is green.
- The next run, within 30 min, uses the merged code in production.

## Ask me first
- Any CLI command that writes to production while the live keys are set: `run`, the four above, `site deploy|setup`, `deal approve|reject|published`, `auto-approve`, `review` decisions, `queue retry`, `routes discover`, `photos fetch`, `render deals|guide`, `probe run`, `store push|upload-archives|check`.
- `store pull --force` and `store restore`: they replace the local database.
- `gh workflow run pipeline.yml`, and deploying the scheduler Worker.
- Turning on Instagram or Telegram in `posting.publishers`.
- Setting `reviewed: true` on an article or on the school holidays.
- Creating accounts, tokens or secrets, anything about payment, and changing the Windows scheduled tasks.
- Deleting or overwriting `data/`, `output/`, `assets/photos/` or another session's worktree.
