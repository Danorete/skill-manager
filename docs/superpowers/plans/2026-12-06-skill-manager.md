# Skill Manager Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Claude Code skill plus a stdlib-only Python CLI (`skillm`) that inventories, finds, installs (with origin recorded), removes, and flags stale Claude Code skills on a Mac.

**Architecture:** `skillm.py` is a thin entry point into a small package `skillmgr/`, one module per responsibility (paths, frontmatter, registry, discovery/scan, usage, hooks, github, confirm, install/remove, origin, cli). All filesystem roots come from `Paths`, which honors environment overrides so tests run against temp dirs. All external commands (`git`, `gh`) go through an injectable runner so tests never hit the network.

**Tech Stack:** Python 3.9+ standard library only (`argparse`, `csv`, `json`, `hashlib`, `subprocess`, `unittest`), `git`, `gh` CLI, bash for install scripts.

**Spec:** `docs/superpowers/specs/2026-12-06-skill-manager-design.md`

## Global Constraints

- Python 3.9+, standard library only. Every module starts with `from __future__ import annotations`; no `match`, no `X | Y` at runtime.
- Registry: `~/.claude/skill-manager/registry.csv`; atomic write (temp file + `os.replace`), previous copy kept as `registry.csv.bak`.
- Registry columns, in order: `name, scope, path, description, source_type, source_repo, source_path, source_commit, installed_at, last_used_at, notes, last_seen_at, status, removed_at, trash_path`. Key is `path`.
- `scope` ∈ `personal | project | plugin`; `source_type` ∈ `github | plugin:<name> | guessed | unknown`; `status` ∈ `active | removed`. Dates ISO 8601 UTC with seconds (`2026-12-06T14:03:00Z`).
- Usage log: `~/.claude/skill-manager/usage.log`, one JSON object per line `{"ts","skill","cwd","via"}`.
- Trash: `~/.claude/skill-manager/trash/<YYYY-MM-DD>/<name>/`.
- Default stale threshold: 90 days.
- Every command supports `--json` (machine output to stdout, one JSON document). Human output otherwise.
- Never modify or delete plugin skills. Never install or remove without a matching confirmation code (or an interactive "y" at a TTY).
- `log-usage` never writes to stdout and always exits 0.
- Exit codes: 0 ok, 1 user/environment error (message on stderr), 2 ambiguous input (lists choices), 3 confirmation missing/mismatched.
- Env overrides: `CLAUDE_HOME` (default `~/.claude`), `SKILLM_GIT_BASE` (default `https://github.com/`), `SKILLM_NOW` (ISO timestamp, tests only).
- Tests: `python3 -m unittest discover -s tests -v` from repo root.

## Review Focus

1. **Malformed `SKILL.md`** (missing frontmatter, folded `>`/`|` multi-line description, quoted values, CRLF) → skill still listed; name falls back to folder name, description to `(no description)`, multi-line descriptions joined into one line. Test in Task 1.
2. **`settings.json` absent, empty, holding other hooks, or invalid JSON** → absent/empty: created; existing hooks preserved; invalid JSON: abort with exit 1 and file untouched. Test in Task 5.
3. **`log-usage` with garbage stdin or an unwritable log dir** → exit 0, empty stdout. Test in Task 4.
4. **`gh` missing or unauthenticated** → `search`/`whence` print how to fix (`brew install gh`, `gh auth login`) and exit 1; `scan`, `list`, `preview`/`install` from a known public repo still work. Test in Task 8.
5. **Same skill name in two scopes** (personal and a project) → `info`/`remove` exit 2 listing matching paths; `--path` picks one. Test in Task 3 (`info`) and Task 7 (`remove`).

---

## File Structure

```
skillm.py                    # entry: prepends realpath(dirname(__file__)) to sys.path, calls skillmgr.cli.main()
skillmgr/__init__.py
skillmgr/paths.py            # Paths: all roots/files; now()
skillmgr/frontmatter.py      # parse SKILL.md
skillmgr/registry.py         # Row, Registry load/save
skillmgr/discover.py         # find skills on disk (personal, plugin, project)
skillmgr/scan.py             # reconcile discovery + usage into registry
skillmgr/usage.py            # log-usage, read usage log, transcript backfill
skillmgr/hooks.py            # merge/unmerge settings.json hooks
skillmgr/runner.py           # run(cmd) wrapper; GhMissing error
skillmgr/github.py           # clone/fetch skills, gh search, repo metadata
skillmgr/confirm.py          # confirmation codes
skillmgr/ops.py              # preview, install, remove
skillmgr/origin.py           # whence, confirm-origin
skillmgr/cli.py              # argparse, formatting, --json
skill/skill-manager/SKILL.md
install.sh, uninstall.sh, README.md
tests/helpers.py             # TempClaudeHome fixture, make_skill(), make_git_repo(), FakeRunner
tests/test_*.py              # one per module
```

---

### Task 1: Scaffold, paths, frontmatter

**Files:**
- Create: `skillm.py`, `skillmgr/__init__.py`, `skillmgr/paths.py`, `skillmgr/frontmatter.py`, `tests/__init__.py`, `tests/helpers.py`, `tests/test_frontmatter.py`, `tests/test_paths.py`, `.gitignore` (`__pycache__/`, `*.pyc`)

**Interfaces:**
- Produces:
  - `Paths` dataclass, `Paths.from_env() -> Paths` with attributes `claude_home, skills_dir (claude_home/skills), plugins_dir, projects_dir, settings_file (claude_home/settings.json), home (claude_home/skill-manager), registry_file, usage_log, trash_dir, state_file (home/state.json)`; `Paths.ensure_home() -> None`.
  - `now() -> datetime` (UTC; honors `SKILLM_NOW`), `iso(dt) -> str`.
  - `SkillMeta(name: str, description: str)`; `parse_skill_md(path: Path, fallback_name: str) -> SkillMeta`.
  - `tests/helpers.py`: `TempClaudeHome` (context manager / `setUp` helper setting `CLAUDE_HOME` to a temp dir, yields `Paths`), `make_skill(root: Path, name: str, description: str = "does X", extra_files: dict[str,str] = {}) -> Path`.

- [ ] **Step 1: Write failing tests** in `tests/test_frontmatter.py`:
  - `test_basic`: `---\nname: sql-coach\ndescription: Helps with SQL\n---\nbody` → `SkillMeta("sql-coach","Helps with SQL")`.
  - `test_quoted`: `description: "Has: colon"` → `"Has: colon"`.
  - `test_folded_multiline`: `description: >\n  line one\n  line two\n` → `"line one line two"`; same for `|`.
  - `test_no_frontmatter`: file `# Title\ntext` → `SkillMeta("<fallback>", "(no description)")`.
  - `test_crlf`: CRLF version of `test_basic` parses identically.
  - `test_missing_file`: nonexistent path → fallback name, `(no description)`.
  - `tests/test_paths.py::test_env_override`: with `CLAUDE_HOME=/tmp/x`, `Paths.from_env().registry_file == Path("/tmp/x/skill-manager/registry.csv")`; `SKILLM_NOW=2026-01-02T03:04:05Z` → `iso(now()) == "2026-01-02T03:04:05Z"`.
- [ ] **Step 2: Run** `python3 -m unittest discover -s tests -v` → FAIL (import errors).
- [ ] **Step 3: Implement.** Frontmatter is a minimal YAML subset parser (only top-level `key: value`, quoted values, `>`/`|` block scalars); no PyYAML. Read with `encoding="utf-8", errors="replace"`.
- [ ] **Step 4: Run tests** → PASS.
- [ ] **Step 5: Commit** `feat: scaffold package, paths, SKILL.md frontmatter parser`.

---

### Task 2: Registry

**Files:** Create `skillmgr/registry.py`, `tests/test_registry.py`

**Interfaces:**
- Consumes: `Paths`, `iso`, `now`.
- Produces: `COLUMNS: list[str]` (Global Constraints order); `Row` dataclass with one `str` field per column (default `""`, `status="active"`); `Registry.load(paths) -> Registry`; `Registry.rows: dict[str, Row]` keyed by path; `Registry.get_by_name(name) -> list[Row]` (active only); `Registry.upsert(row) -> None`; `Registry.save() -> None`.

- [ ] **Step 1: Failing tests:**
  - `test_load_missing_returns_empty`.
  - `test_roundtrip`: upsert two rows, save, load → equal rows; header line equals `",".join(COLUMNS)`.
  - `test_backup_created`: save twice → `registry.csv.bak` contains first save's content.
  - `test_atomic_no_partial`: patch `csv.writer.writerow` to raise on 2nd row during save → original file content unchanged and no stray temp file in dir.
  - `test_excel_resave`: file written with UTF-8 BOM and CRLF loads correctly; unknown extra columns are ignored, missing columns default to `""`.
  - `test_get_by_name_skips_removed`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** Read with `encoding="utf-8-sig", newline=""`. Save: `ensure_home()`, copy existing to `.bak`, write `tempfile.NamedTemporaryFile(dir=home, delete=False)`, `os.replace`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: CSV registry with atomic save and backup`.

---

### Task 3: Discovery, scan, and the CLI core (`scan`, `list`, `info`, `report`)

**Files:** Create `skillmgr/discover.py`, `skillmgr/scan.py`, `skillmgr/cli.py`; Test `tests/test_discover.py`, `tests/test_scan.py`, `tests/test_cli_core.py`

**Interfaces:**
- Consumes: `Paths`, `parse_skill_md`, `Registry`, `Row`.
- Produces:
  - `Found(name, scope, path: Path, description, plugin: str|None)`; `discover(paths, extra_projects: list[Path]) -> tuple[list[Found], set[Path]]` — second value is the set of skills-parent directories actually scanned.
  - `project_dirs(paths) -> list[Path]`: for each subdir of `projects_dir`, read the first line containing `"cwd"` from any `*.jsonl` within it; keep existing dirs; dedupe.
  - `scan(paths, extra_projects=[], usage: dict[str,str] | None = None) -> ScanResult(added: list[Row], removed: list[Row], total: int)`. `usage` maps skill name → latest ISO use; Task 4 supplies it.
  - `cli.main(argv: list[str] | None = None) -> int`; subcommand registry pattern `def cmd_<name>(args, paths) -> int`; helper `emit(args, data, human: Callable[[], str])` prints JSON if `args.json` else the human string.
  - `resolve_one(registry, name, path_opt) -> Row` raising `Ambiguous(matches)` / `NotFound`.

- [ ] **Step 1: Failing tests.**
  - `test_discover_personal`: `make_skill(skills_dir, "a")` → one `Found(scope="personal")`.
  - `test_discover_plugin`: skill at `plugins_dir/cache/mkt/myplug/1.0.0/skills/b/SKILL.md` with `.../1.0.0/.claude-plugin/plugin.json` `{"name":"myplug"}` → `scope="plugin", plugin="myplug"`. Two versions `1.0.0` and `1.1.0` of the same plugin skill → only the newer-mtime one returned. No `plugin.json` → plugin name = dir above `skills`.
  - `test_discover_project`: `projects_dir/-tmp-proj/s.jsonl` line `{"cwd": "<tmp>/proj"}` and `make_skill(<tmp>/proj/.claude/skills, "c")` → `scope="project"`. Missing cwd dir → silently skipped.
  - `test_scan_first_run`: personal skill → row with `source_type="unknown"`, `installed_at` = folder mtime ISO, `last_seen_at` = now; plugin skill → `source_type="plugin:myplug"`. Folder that is a git checkout is left `unknown` here (origin recovery is Task 8).
  - `test_scan_marks_removed_only_in_scanned_roots`: row for a vanished personal skill → `status="removed"`, `removed_at` set; row for a skill in a project dir that no longer exists → untouched.
  - `test_scan_preserves_origin`: existing row with `source_type="github"` keeps its source fields after rescan; description refreshed from disk.
  - `test_cli_list_json`: after scan, `main(["list","--json"])` stdout parses to a list of dicts with keys `name, scope, source_type, installed_at, last_used_at, description`; `--scope plugin` filters; `--unknown` keeps only `unknown`/`guessed`.
  - `test_cli_info_ambiguous`: skill `dup` in personal and a project → `main(["info","dup"])` returns 2 and stderr lists both paths; with `--path <personal path>` returns 0 and output includes file list, with files under `scripts/` or ending `.sh/.py/.js` marked `[script]`.
  - `test_cli_report`: `main(["report","--out",tmp])` writes `skills-report.md` (table) and `skills-report.csv` (active rows, COLUMNS).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** `list` human output: aligned table, description truncated to 60 chars. `list` reads the registry only (no implicit scan); if the registry is empty it prints the hint "run `skillm scan`". The `--stale N` flag is added in Task 4.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: discover skills, reconcile registry, scan/list/info/report commands`.

---

### Task 4: Usage tracking and `stale`

**Files:** Create `skillmgr/usage.py`; Modify `skillmgr/scan.py`, `skillmgr/cli.py`; Test `tests/test_usage.py`

**Interfaces:**
- Consumes: `Paths`, `Registry`, `scan`.
- Produces:
  - `log_usage(paths, stdin_text: str) -> None` (never raises). CLI `log-usage` reads stdin, calls it, returns 0.
  - `read_usage_log(paths) -> dict[str, str]` (skill → latest ts).
  - `backfill_transcripts(paths) -> dict[str, str]`; incremental via `state.json` `{"transcripts": {"<file>": <byte offset>}}`.
  - `latest_usage(paths) -> dict[str,str]` = merge of the two (max per skill). `cmd_scan` passes it to `scan(..., usage=...)`, which sets `last_used_at` when newer.
  - `stale_rows(registry, days: int, now) -> list[Row]`: active, non-plugin rows where `last_used_at` empty or older than `days`.

Hook input shapes to parse:
- PostToolUse: `{"hook_event_name":"PostToolUse","tool_name":"Skill","tool_input":{"skill":"<name>"},"cwd":"..."}` → `via="tool"`. Strip any `plugin:` prefix (`"superpowers:brainstorming"` → log as-is; also usable as name match on the part after `:`).
- UserPromptSubmit: `{"hook_event_name":"UserPromptSubmit","prompt":"/<name> args","cwd":"..."}` → log only if `<name>` matches a registry row name; `via="slash"`.
Transcript lines to parse: assistant entries whose `message.content[]` has `{"type":"tool_use","name":"Skill","input":{"skill":...}}`, and user entries whose content contains `<command-name>/<name></command-name>`; timestamp from the line's top-level `timestamp`.

- [ ] **Step 1: Failing tests:**
  - `test_log_tool_use`: PostToolUse JSON → one line in usage log with `skill`, `via="tool"`.
  - `test_log_slash_known_only`: `/sql-coach hi` logs when registry has `sql-coach`; `/compact` doesn't.
  - `test_log_garbage_is_silent`: `main(["log-usage"])` with stdin `"not json"` → returns 0, stdout `""`; with `paths.home` made read-only (chmod 0o500) → returns 0, stdout `""`.
  - `test_backfill_incremental`: transcript with one Skill tool_use → returned; append a second line, call again → only the new line is parsed (verify via state offsets) and merged result has the latest ts.
  - `test_scan_sets_last_used`.
  - `test_stale`: with `SKILLM_NOW` fixed, rows used 100 days ago and never-used → returned for `days=90`; used 10 days ago and plugin rows → not. CLI `stale --json` and `list --stale 90` return the same names; human output says "no recorded use" (never "never used") for empty `last_used_at`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** Wrap all of `log_usage` in `try/except Exception: pass`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: usage logging, transcript backfill, stale detection`.

---

### Task 5: Hooks in settings.json, install.sh, uninstall.sh

**Files:** Create `skillmgr/hooks.py`, `install.sh`, `uninstall.sh`; Modify `skillmgr/cli.py`; Test `tests/test_hooks.py`, `tests/test_install_sh.py`

**Interfaces:**
- Consumes: `Paths`, `now`.
- Produces: `install_hooks(paths, command: str) -> Path|None` (returns backup path, None if unchanged); `uninstall_hooks(paths) -> bool`; marker = command contains `"log-usage"` and `"skillm"`. CLI: `skillm hooks install` (command = `"<python3 abs> <realpath skillm.py> log-usage"`), `skillm hooks uninstall`.

Entries added:
```json
"PostToolUse":      [{"matcher": "Skill", "hooks": [{"type": "command", "command": "<cmd>"}]}],
"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "<cmd>"}]}]
```

- [ ] **Step 1: Failing tests:**
  - `test_creates_settings_when_absent` and `..._when_empty_file`.
  - `test_preserves_existing`: settings with other keys and an existing `PostToolUse` hook → both preserved, ours appended; backup `settings.json.skillm-bak-<YYYYMMDD-HHMMSS>` equals original.
  - `test_idempotent`: install twice → exactly one of our entries per event; second call returns None.
  - `test_invalid_json_aborts`: `{bad` → `main(["hooks","install"])` returns 1, file bytes unchanged, no backup.
  - `test_uninstall_removes_only_ours`: other hooks remain; empty event lists/`hooks` key removed if we emptied them.
  - `tests/test_install_sh.py`: run `bash install.sh` with `HOME` and `CLAUDE_HOME` pointing at temp dirs → `CLAUDE_HOME/skills/skill-manager` is a symlink to repo `skill/skill-manager`; `$HOME/.local/bin/skillm` symlink exists and `skillm --help` exits 0; settings has our hooks. Then `bash uninstall.sh` → both symlinks and hooks gone; registry/usage log kept.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** `install.sh`: `set -euo pipefail`; check `python3` ≥ 3.9; `chmod +x skillm.py`; create symlinks (refuse if `skills/skill-manager` exists and isn't our symlink); run `skillm.py hooks install`; run `skillm.py scan`; warn (don't edit shell rc) if `~/.local/bin` not on PATH, printing the `export PATH=...` line for `~/.zshrc`. `uninstall.sh` reverses, keeping `~/.claude/skill-manager/`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: usage hooks in Claude Code settings; install/uninstall scripts`.

---

### Task 6: Fetching from GitHub, confirmation codes, `preview` and `install`

**Files:** Create `skillmgr/runner.py`, `skillmgr/github.py`, `skillmgr/confirm.py`, `skillmgr/ops.py`; Modify `skillmgr/cli.py`; Test `tests/test_confirm.py`, `tests/test_install.py`; extend `tests/helpers.py` with `make_git_repo(root, files: dict[str,str]) -> Path` and `FakeRunner`.

**Interfaces:**
- Produces:
  - `runner.run(cmd: list[str], cwd=None) -> str` (raises `CommandError(cmd, stderr)`; raises `GhMissing` if `cmd[0]=="gh"` and not on PATH or `gh auth status` fails — message includes `brew install gh` and `gh auth login`).
  - `parse_spec(spec: str) -> tuple[str, str, str]` → `(owner, repo, subpath)`; accepts `owner/repo`, `owner/repo/path/to/skill`, and `https://github.com/owner/repo/tree/<branch>/path`.
  - `Fetched(repo: str, commit: str, root: Path, skills: list[Path])` (skills = dirs containing `SKILL.md`, relative to root); `fetch(spec, tmpdir: Path, run=runner.run) -> Fetched` using `git clone --depth 1 <SKILLM_GIT_BASE><owner>/<repo>` and `git rev-parse HEAD`.
  - `confirm.code(payload: dict) -> str`: first 8 hex chars of sha256 of `json.dumps(payload, sort_keys=True)`.
  - `install_payload(repo, commit, subpath, files: list[tuple[str, str]])` (relative path, file sha256).
  - `ops.preview(paths, spec) -> PreviewResult(repo, commit, subpath, name, description, files: list[str], scripts: list[tuple[str, list[str]]], code)` — scripts get their first 5 lines.
  - `ops.install(paths, spec, confirm: str|None, project: Path|None, replace: bool, interactive: bool) -> Row`.

- [ ] **Step 1: Failing tests** (local git repos via `SKILLM_GIT_BASE=file://<tmp>/`):
  - `test_parse_spec` for the three forms.
  - `test_code_stable_and_sensitive`: same payload → same code; any changed file hash → different code.
  - `test_preview_single_skill`: repo with `SKILL.md` at root and `scripts/run.sh` → name/description from frontmatter, `scripts` lists `scripts/run.sh` with its first lines, 8-char code.
  - `test_preview_multiple_requires_choice`: repo with `skills/a/SKILL.md`, `skills/b/SKILL.md` and no subpath → CLI exits 2 listing `owner/repo/skills/a` and `owner/repo/skills/b`.
  - `test_install_requires_code`: `install` without `--confirm`, non-TTY → exit 3, nothing copied.
  - `test_install_with_code`: code from preview → folder copied to `skills_dir/<name>` (without `.git`), registry row `source_type="github"`, `source_repo="owner/repo"`, `source_path`, `source_commit` = repo HEAD, `installed_at` = now.
  - `test_install_code_mismatch`: commit a change to the repo after preview → install with old code exits 3.
  - `test_install_refuses_overwrite`: existing `skills_dir/<name>` → exit 1 mentioning `--replace`; with `--replace` the old folder goes to trash first via `move_to_trash` (defined in this task in `ops.py`; signature in Task 7's Interfaces, which reuses it).
  - `test_install_project`: `--project <dir>` → copied to `<dir>/.claude/skills/<name>`, row `scope="project"`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** Skill folder name = frontmatter `name` sanitized to `[a-z0-9-]`, fallback last path component. Interactive path (`sys.stdin.isatty()` and no `--confirm`): print preview, prompt `Install? [y/N]`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: preview and install skills from GitHub with confirmation codes`.

---

### Task 7: `remove` with trash

**Files:** Modify `skillmgr/ops.py`, `skillmgr/cli.py`; Test `tests/test_remove.py`

**Interfaces:**
- Consumes: `Registry`, `resolve_one`, `confirm.code`.
- Produces: `move_to_trash(paths, folder: Path) -> Path` (already created in Task 6; suffix `-2`, `-3` on collision); `ops.remove_plan(paths, names: list[str], path_opt) -> RemovePlan(rows, code)`; `ops.remove(paths, names, path_opt, confirm, interactive) -> list[Row]`. Remove payload = sorted list of `(path, tree_hash)` where tree_hash is sha256 over sorted `(relpath, file sha256)`.

- [ ] **Step 1: Failing tests:**
  - `test_remove_plan_shows_code_only`: `remove a` without `--confirm` (non-TTY) → exit 3, prints folder path and file count and a code; folder still present.
  - `test_remove_with_code`: folder moved to `trash/<date>/a`, row `status="removed"`, `removed_at`, `trash_path` set.
  - `test_remove_stale_code`: file added to folder after plan → exit 3.
  - `test_remove_plugin_refused`: exit 1, message tells the user to disable the plugin (`/plugin` in Claude Code), folder untouched.
  - `test_remove_ambiguous`: same name in personal and project → exit 2 listing paths; `--path` resolves.
  - `test_remove_multiple`: `remove a b` → one code covers both.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: remove skills to recoverable trash with confirmation`.

---

### Task 8: `search`, `whence`, `confirm-origin`

**Files:** Modify `skillmgr/github.py`; Create `skillmgr/origin.py`; Modify `skillmgr/cli.py`; Test `tests/test_search.py`, `tests/test_origin.py`

**Interfaces:**
- Consumes: `runner.run`, `GhMissing`, `parse_skill_md`, `Registry`.
- Produces:
  - `github.search(topic: str, limit: int = 15, run=runner.run) -> list[Hit]`, `Hit(repo, path, name, description, stars: int, updated: str)`. Uses `gh search code "<topic>" --filename SKILL.md --json repository,path --limit <limit>`, then per unique repo `gh api repos/<repo>` (stars, `pushed_at`) and per hit `gh api repos/<repo>/contents/<path>` (base64 → frontmatter). Sort by stars desc. Output includes an install spec `owner/repo/<dir>` per hit.
  - `github.find_by_name(name, run) -> list[tuple[repo, path, sha256_of_SKILL_md]]` via `gh search code "name: <name>" --filename SKILL.md`.
  - `origin.whence(paths, row, run) -> Row`: steps 1–4 from the spec (git remote → `github`; plugin dir → `plugin:<name>`; content-hash match → `github`; name-only → `guessed` with up to 5 candidates in `notes` as `candidates: a/b; c/d`; else `unknown`).
  - `origin.confirm_origin(paths, name, spec, path_opt) -> Row`.

- [ ] **Step 1: Failing tests** (all `gh` via `FakeRunner` returning canned JSON keyed by command prefix):
  - `test_search_results`: two hits → sorted by stars, descriptions decoded from base64 frontmatter.
  - `test_search_gh_missing`: runner raises `GhMissing` → CLI exit 1, stderr contains `brew install gh` and `gh auth login`.
  - `test_whence_git_checkout`: skill dir that is a git repo with `origin` remote `https://github.com/x/y.git` → `github`, `x/y`, HEAD commit. No `gh` call made.
  - `test_whence_hash_match`: FakeRunner returns a candidate whose SKILL.md sha256 equals local → `github`.
  - `test_whence_name_only`: candidates with different hashes → `guessed`, notes lists them.
  - `test_whence_all`: `whence --all` processes only `unknown` rows; when gh missing, git-checkout rows are still resolved and the command reports that the rest need `gh`.
  - `test_confirm_origin`: guessed row → `github` with given repo/path; notes cleared.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: GitHub search and origin recovery`.

---

### Task 9: The skill, README, end-to-end check

**Files:** Create `skill/skill-manager/SKILL.md`, `README.md`; Test `tests/test_skill_md.py`, `tests/test_e2e.py`

- [ ] **Step 1: Failing tests:**
  - `test_skill_md_frontmatter`: parses with `parse_skill_md`; `name == "skill-manager"`; description mentions listing, finding, installing, removing and cleaning up skills, and "where a skill came from".
  - `test_skill_md_rules`: body contains each rule: always use `--json`; run `skillm scan` first when results may be outdated; always run `preview` and show the user name, description, files and scripts, and get a yes before `install --confirm <code>`; always show what `remove` will delete and get a yes before `--confirm`; never touch plugin skills; when a command exits 2, ask the user to pick; when it says `gh` is missing, tell the user the two setup commands.
  - `test_e2e`: in a temp `HOME`/`CLAUDE_HOME`, with a local git repo as source: `install.sh` → `scan` → `preview owner/repo` → `install --confirm` → pipe a PostToolUse JSON into `skillm log-usage` → `list --json` shows the skill with `source_repo` and `last_used_at` → `remove` plan + confirm → trash holds it → `uninstall.sh`. All via `subprocess` on the real `skillm` entry point.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Write `SKILL.md` and `README.md`.** README in plain language for a Mac user: what it does; setup (`brew install gh`, `gh auth login`, clone, `./install.sh`, PATH line if warned); "things you can ask Claude" examples (from the spec's Goals); where the registry lives and that it opens in Excel; how to restore from trash; uninstall.
- [ ] **Step 4: Run full suite** `python3 -m unittest discover -s tests -v` → all PASS.
- [ ] **Step 5: Commit** `feat: skill-manager skill, README, end-to-end test`.
