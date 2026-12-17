# Plan: split archi-magic into core, revit and rhino plugins

Status: rev 2 reviewed. **PR 1 (prep) built 2026-10-24** (user go-ahead), see "PR 1 record" at the end. PR 2 needs a second go-ahead at the decision gate (section 3, step 3). **PR 2 prerequisite record added 2026-12-17** at the end: the 56-skill mapping, the count check and the archi-magic-core design. Its counts supersede section 1.
Owner repo: zsenarchitect/archi-magic. Base: main `398ce25`.

## Review record

| Lens | Verdict | Main findings now in this plan |
|---|---|---|
| Scheme / config / library compatibility | NEEDS WORK | Meta at `./` caches the whole repo; the rollback needs `forceRemoveDeletedPlugins` and burns the names; test from the git branch, not a local path; manifest `name` must equal the entry name; use qualified install names |
| Scale / math / blast radius | NEEDS WORK | An update that skips `/reload-plugins` leaves an empty meta with no warning (guard hook); PR 1 must soak; existing users save ~0 tokens; opt-out and a missing core are untested; the notice for partial installs |
| Existing-code audit | NEEDS WORK | The bim-viewer skill reads `mods/` at runtime; am-grill-me hard-codes `archi-magic:am-grilling`; sync-house-rules, design-templates, check-skills, check-version-bump and the CI list-skills step are root-relative; reuse `Get-DepsState` and the copy-plus-check pattern |
| Memory / priors / sequencing | NEEDS WORK | Scripts read the real `%USERPROFILE%\.claude` and `%LOCALAPPDATA%` (step 2 is not isolated); hook checks need a signed-in session; the Rhino branch must land before the split; stale user-facing paths; Revit file locks during migration |

## 1. What changes and why

Today one plugin, `archi-magic` (marketplace source `./`), ships 17 skills, the SessionStart hooks and the shared PowerShell log library. Of the skills, 13 need Revit/pyRevit, 1 needs Rhino and 3 are generic. Three more Rhino skills are being built in a worktree: `am-rhino-model-health`, `am-rhino-area-report` and `am-rhino-layer-cleanup`.

Target:

| Plugin | Source | Contents |
|---|---|---|
| `archi-magic` (meta, existing name) | `./` (unchanged, see trade-off T1) | No skills. One **guard hook** (G1). `dependencies`: archi-magic-core, archi-magic-revit, archi-magic-rhino |
| `archi-magic-core` | `./plugins/core` | am-welcome (made app-neutral), am-grilling, am-grill-me; the rules hook and the update-notice hook; shared libs; `dependencies`: superpowers, frontend-design |
| `archi-magic-revit` | `./plugins/revit` | the 13 Revit skills, including am-doctor, am-model-viewer (renamed from am-bim-viewer on 2026-12-01) and am-markup-intake (it uses am-schedule-view's `render-table.ps1`, so it must stay with it); `dependencies`: archi-magic-core |
| `archi-magic-rhino` | `./plugins/rhino` | am-rhino-setup + 3 new skills; `dependencies`: archi-magic-core |

The mods and the external pins (superpowers, frontend-design, rhino-mcp) are unchanged.

**G1, guard hook in the meta.** It reads `installed_plugins.json` (from `CLAUDE_CONFIG_DIR`, falling back to `%USERPROFILE%\.claude`). If core, revit or rhino is missing or disabled, it shows a `systemMessage` with the exact fix: run `/reload-plugins`, and if they are still missing, the qualified `/plugin install archi-magic-<x>@archi-magic` lines. This covers the failure all reviewers flagged: an update that skips the reload leaves an empty meta, and the warning hook lives in the missing core.

**Why split:**
- People install what they use; for example, a Rhino-only office installs core + rhino.
- The repo shows the app boundary.
- Each app's checks live with that app.

**Token cost, measured honestly** (`claude plugin details archi-magic`, CLI 2.1.308, 2026-10-24):
- The current always-on cost is ~3,131 tokens per session: Revit ~2,520, Rhino ~220, generic ~400.
- With the 3 new Rhino skills, the full set is ~3.8k. Core + rhino is ~1.3k, and core + revit is ~2.9k.
- **Existing users save ~0**, because "install archi-magic" still means everything.

The split is justified by structure and opt-in, not tokens.

**Skill names:** `name` fields stay the same. The namespaced form changes (for example `archi-magic-revit:am-model-health`), with no alias mechanism. The repo itself uses the old form once (`am-grill-me/SKILL.md:7,11`). PR 1 removes it, and a check rejects `archi-magic:am-` anywhere.

## 2. Assumptions and how each is verified

| # | Assumption | Source | Verification |
|---|---|---|---|
| A1 | An installed plugin has nothing above its root | plugins/loading.md "Files outside the plugin directory aren't copied" | Grounded. Shared files are copied in, by one manifest-driven sync plus a check (S1) |
| A2 | Bare-name dependencies resolve within this marketplace and install transitively (meta → core → superpowers) | manifest-reference#dependencies; transitive install is only implied | Step 2(a): superpowers and frontend-design must arrive through core alone. Only then drop them from the meta |
| A3 | A manual update installs new dependencies only after `/reload-plugins`, or (worst case, ledger 0.1.0 → 0.4.1) not at all | dependencies.md; feature ledger | Step 2(b1–b3) records what is installed after each path. G1 must catch every failing path |
| A4 | A subfolder plugin's version is the repo commit (it is today for `./`: version `398ce25dd445` = gitCommitSha) | loading.md "commit SHA of the installed directory" (NOT DOCUMENTED per-folder vs repo) | Step 2(c): commits touching only `plugins/revit`, then read every version. The notice logic (U1) works either way |
| A5 | Only core has the rules and notice hooks; the meta has only G1 | hooks.md (all plugins' hooks run) | A check: exactly one rules hook and one G1. "Rules once" is measured in a **new** session (an old hook path can fire until a reload) |
| A6 | Manifest `name` equals the marketplace entry name for every plugin | manifest-reference#metadata-precedence | check-skills assertion, plus `claude plugin validate .` in CI |
| A7 | Uninstalling or disabling the meta leaves core/revit/rhino installed, so an office can switch to core + rhino | NOT DOCUMENTED | Step 2(e). Document the exact switch steps only after it is observed |
| A8 | The CLI refuses to disable or uninstall core while revit or rhino depend on it | cli-reference#plugin-disable (disable: documented; uninstall: NOT DOCUMENTED) | Step 2(f). If uninstall is allowed, am-doctor DEPS flags it, and G1 already flags a missing core |
| A9 | Rollback: remove the 3 entries, add `renames: {x: null}` and `forceRemoveDeletedPlugins: true`, and the caches go | host-marketplace#rename-or-remove-a-plugin; whether `null` counts as "renamed" or "removed" is NOT DOCUMENTED | Step 2(d) records whether the cache folders are removed. The names are then burned (renames are append-only) |

## 3. Rollout order, with rollback per step

1. **PR 1, prep (works under the flat layout and the new layout):**
   - **Shared installed-plugins lib:** move `Get-DepsState` (doctor.ps1:164-208) into `scripts/lib/am-plugins.ps1`. It resolves `CLAUDE_CONFIG_DIR` (fallback `%USERPROFILE%\.claude`) and resolves dependencies transitively from the meta. doctor, update-check, list-skills and rhino-setup use it, so no hard-coded `%USERPROFILE%\.claude` remains (doctor.ps1:47-48, rhino-setup.ps1:42,128). The DEPS fix text is updated.
   - **U1, update notice:** read `gitCommitSha` for every installed `archi-magic*` entry. Notify when any is behind the latest release, and name only the stale installed plugins. The steps include `/reload-plugins` and qualified names. One notice per day (existing cache). Tests: meta, core + rhino, core + revit, partial update.
   - **am-log.ps1:** the version lookup accepts any `archi-magic*` folder.
   - **list-skills.ps1:** lists the skills of the installed archi-magic plugins via am-plugins.ps1. The CI step uses a fixture `installed_plugins.json`.
   - **S1, one shared-files manifest:** generalise `sync-design-tokens.ps1` and `design-templates.ps1` into a single list of source → copy pairs (design tokens and theme, `am-log.ps1`, `am-plugins.ps1`, and the model-viewer `viewer/` files the skill reads at runtime), with one sync script and one check. The check is mutation-tested.
   - **sync-house-rules.ps1, check-skills.ps1, check-version-bump.ps1:** walk `skills/` and `plugins/*/skills`. They **fail on 0 matches**. They include `plugins/*/.claude-plugin/plugin.json`. They assert the A6 names, reject `archi-magic:am-`, and (after the split) reject a root `skills/`. Each new rule is mutation-tested.
   - **am-grill-me:** use the bare `am-grilling`.
   - **am-doctor:** flag an `installPath` that is missing or partly deleted (a half-swapped cache).

   Rollback: `git revert -m 1`. No layout change.
2. **PR 1 soak + Rhino skills land.**
   - Release PR 1, update this PC, and run it. Merge the Rhino skills PR in the flat layout, so the split's `git mv` carries them.
   - The soak lasts 2 weeks, so most installs get U1 and G1-aware text before the split.
   - The user tells colleagues through the channel they read (draft: a 3-step, non-developer message, written in this PR).
3. **Decision gate (ask the user):** go on to PR 2, or stop here. Stopping is a valid end state: PR 1 already gives app-grouped docs and safer tooling.
4. **Step 2, isolated trial, before PR 2 merges:**
   - Branch `split/trial` with the full layout. Use a throwaway `CLAUDE_CONFIG_DIR`, `LOCALAPPDATA` and `-CacheDir`, and the explicit desktop CLI (`%APPDATA%\Claude\claude-code\<ver>\<hash>\claude.exe`). Add the marketplace **from git**: `plugin marketplace add zsenarchitect/archi-magic#split/trial` (a local path loads in place and gives false passes).
   - Runs:
     - (a) a fresh install;
     - (b1) update with "Update marketplace" only;
     - (b2) update, then restart without a reload;
     - (b3) the documented steps;
     - (c) revit-only commits, checking A4;
     - (d) the rollback (A9);
     - (e) uninstall the meta (A7);
     - (f) uninstall or disable core (A8).
   - The CLI commands (`install`, `update`, `list`, `details`) are run by the agent. The hook checks (rules once, U1, G1) need a signed-in session in the throwaway dir, which **the user** does.
   - Every result is recorded here. Stop and re-plan if A2, A3 or A7 surprise.
5. **PR 2, the split:**
   - `git mv` into `plugins/<x>/skills`; the hooks go to core and G1 to the meta; plugin.json and the marketplace entries.
   - CI paths: `.github/workflows/check-skills.yml` and all test paths.
   - am-welcome app-neutral, branching on the installed plugins.
   - User-facing paths: README:58,116,154,166-175; am-doctor SKILL.md:59; release.yml notes adding `/reload-plugins`. The "For AI agents" procedure gains the core + rhino and core + revit installs, with qualified names.

   Rollback: a revert PR that restores the flat layout in the meta (so the meta gets the skills back), removes the 3 entries, and adds `null` renames plus `forceRemoveDeletedPlugins: true`. The release note tells direct core/rhino installers to `/plugin install archi-magic@archi-magic`. A retry later needs new names.
6. **Migrate this PC:** close Revit and Rhino first (file locks), run the documented update, then confirm `claude plugin list`, the rules hook in a new session, U1, G1 (by disabling rhino on purpose) and `am-doctor` DEPS.

## 4. Success metrics and how they are measured

- Step 2(a): a fresh install lists archi-magic, -core, -revit, -rhino, superpowers and frontend-design, all enabled, with superpowers and frontend-design coming in through core.
- Step 2(b1–b3): every path either ends fully installed or G1 shows the fix. No path ends silently empty.
- All 20 skills are listed exactly once, under the new namespaces (sum of `claude plugin details` per plugin = the skill folders).
- In a new session: the rules block appears once. The notice appears once when behind, and not when current.
- Core + rhino always-on is below 1.5k tokens.
- CI: every check passes, and each new rule has a recorded mutation proof (break → red, legitimate change → green, nonzero assertions).
- This PC: `am-doctor` healthy, apart from the known HEADLESS info line.

## 5. Open questions

1. A4: per-folder or repo-wide version? U1 handles both. The answer only changes how often notices fire.
2. Soak length: is 2 weeks right for this team's update habits? (The user decides.)
3. Should the meta pull in rhino by default? Proposed: yes ("archi-magic" = everything), with documented core + revit and core + rhino installs for opt-out, once A7 is observed.
4. If A7 or A8 fail badly (the meta can't be removed without its dependencies, or core can be pulled out from under revit), is the split still worth it? Decided at the gate.

## 6. External dependencies

- Claude Code plugin behavior (dependencies, versions, `renames`, `forceRemoveDeletedPlugins`, `/reload-plugins`), on CLI 2.1.308 (README states 2.1.299+). It is verified only by step 2.
- GitHub release workflow (unchanged, one tag per merge).
- The user: a sign-in for the hook checks, the soak announcement, and both go-aheads.
- Ledger check: the senzhang-todo ledger at `/p/github/Personal/senzhang-todo` returned "Permission denied" from this shell, so no duplicate check was possible there. Within archi-magic `docs/`, this is the only plan for the split.

## 7. Non-goals and trade-offs

- **T1: the meta stays at `./`.** Its cache copy holds the whole repo (as today), but every existing install keeps the same name and source. Moving it to `./plugins/meta` would shrink the cache, but it changes the source of an installed plugin, which is untested. A check requires the root to have no `skills/`, `agents/` or `SKILL.md`, and only G1 in `hooks/`.
- **No skill renames** (no `am-revit-*`): users keep their habits and trigger phrases.
- **No independent per-plugin versions or release tags** in this change.
- **No symlinks for shared files** (Windows authors need Developer Mode); copies plus the S1 check are used instead.
- **Existing users gain nothing in tokens.** The benefit is structure and opt-in for new or Rhino-only installs.

## PR 1 record (2026-10-24)

Built in worktree branch `feat/split-prep`. It works with today's flat layout; nothing moves.

| Plan item | Done | Evidence |
|---|---|---|
| Shared installed-plugins lib, `CLAUDE_CONFIG_DIR` | `scripts/lib/am-plugins.ps1`, used by doctor, the update hook and list-skills. The rhino-setup paths follow `CLAUDE_CONFIG_DIR` too | test-deps 14/14, including meta → core → superpowers, missing core, half-swapped core, core + rhino only, and the default path reading a throwaway `CLAUDE_CONFIG_DIR`. A grep finds 0 hard-coded `%USERPROFILE%\.claude` paths; the same grep on the old file finds 2 |
| U1 notice | Names each stale installed archi-magic* plugin, says `/reload-plugins`, uses qualified names, and keys its cache on the installed set | test-update-check 21/21. Live on this PC: "installed: archi-magic 398ce25dd445; latest 3e01797167cc" |
| am-log | `archi-magic-*@<commit>` for the split plugins; bare commit for archi-magic (log format unchanged) | doctor tests |
| list-skills | Sibling skills plus every installed archi-magic* plugin's skills, each once | test-list-skills 5/5. Live: the same 16 skills as before |
| am-grill-me | Bare `am-grilling` | check-skills rejects `archi-magic:am-` (mutation case 3) |
| S1 shared files | `scripts/lib/shared-files.ps1` and `sync-shared-files.ps1`. am-model-viewer reads its own `viewer/` copy | 4/4 copies in sync. A demo page built from the skill copy equals the mod build (127,929 chars) |
| Checks, both layouts | check-skills, sync-house-rules (fails on 0 matches) and check-version-bump (`plugins/*` manifests) | `scripts/tests/test-checks.ps1` 14/14: 8 break cases red, the control green, and a full simulated split green on all 3 checks |

Not in PR 1, by design: G1 (the guard hook ships with the meta in PR 2) and `claude plugin validate` in CI (no CLI in CI; run in step 4).

## Soak

- Starts when PR 1 is released (merge of PR #19); ends **2026-11-08**, after 2 weeks.
- During the soak: merge the Rhino skills PR (flat layout, step 2), then run the isolated trial (step 4) on the branch `split/trial`.
- At the end: the decision gate (step 3). The user decides whether PR 2 ships.

## Announcement draft for the soak (user sends it; non-developer wording)

> **archi-magic update: please do these 3 steps once**
> 1. In Claude, type `/plugin`. Open the **Marketplaces** tab, select **archi-magic**, and choose **Update marketplace**.
> 2. Type `/reload-plugins`, or close Claude and open it again.
> 3. Optional: in the same place, choose **Enable auto-update**, so future updates come by themselves.
>
> If Claude says something is "not installed" or "failed to load", ask Claude to "run am-doctor". It shows the exact fix.

## PR 2 prerequisite record (2026-12-17)

Base: main `3f20b32`. This section is new. It does not move any skill.
It supersedes the counts in section 1. Section 1 says 17 skills. The tree
now has 56 skills. The decision gate in section 3, step 3 still stands.
PR 2 still needs the user go-ahead and the isolated trial in section 3, step 4.

### A. Skill to plugin mapping (56 skills)

Rules, in order:

1. A skill goes to the plugin of its main host app. The `app` field in the
   SKILL.md metadata is the first evidence. It is not the only evidence.
2. A skill with no host app goes to core. A skill for files or office tools
   goes to core for now. See disputed item D3.
3. A skill that must run when another plugin is missing goes to core.
   This rule puts am-doctor in core.
4. Bridge rule: a bridge skill goes to the plugin that owns the gate and
   the main connection. It does not go by write target alone. Both bridge
   skills go to revit. am-rhino2revit writes in Revit and uses the Revit
   gate. am-revit2rhino reads and exports from Revit through pyRevit. A
   rhino-only install cannot run either bridge. That is correct: each
   bridge needs Revit.
5. Mods stay separate marketplace entries. They do not move into core,
   revit or rhino. The 3 mods are am-model-viewer, am-schedule-view and
   am-rhino-setback. Two mod names are the same as skill names. The skill
   and the mod are different things. Keep both names.
6. No skill is renamed. Only the namespace changes, for example
   `archi-magic-revit:am-model-health`.

Result: core 27, revit 25, rhino 4. Total 56. Each skill below exists in
the tree today. The place today is the real folder.

#### A.1 Core: archi-magic-core (27)

| Skill | Place today | `app` metadata | Basis |
|---|---|---|---|
| `am-welcome` | `skills/am-welcome` | none | Entry point for every install. It must branch on the installed plugins. See section C. |
| `am-grilling` | `skills/am-grilling` | none | Interview method. No host app. |
| `am-grill-me` | `skills/am-grill-me` | none | User command. It calls am-grilling, also in core. |
| `am-feedback` | `skills/am-feedback` | none | Session review for any architect work. It pairs with agents/am-feedback-scout.md in core. |
| `am-backlog` | `skills/am-backlog` | none | Repo backlog work. No host app. |
| `am-doctor` | `skills/am-doctor` | revit | DISPUTED D1. Metadata says revit. Core is still correct: the doctor must run when revit, rhino or core is missing or broken. |
| `am-research` | `skills/am-research` | none | Web research. No Revit or Rhino. |
| `am-typology` | `skills/am-typology` | none | Typology knowledge. No host app. |
| `am-design-principles` | `skills/am-design-principles` | none | Layout review rules. No host app. |
| `am-aia-contracts` | `skills/am-aia-contracts` | none | Contract form knowledge. No host app. |
| `am-are` | `skills/am-are` | none | ARE objective map. Its next skills are optional routes, not a host need. |
| `am-study-plan` | `skills/am-study-plan` | none | Study schedule math. No host app. |
| `am-masterformat` | `skills/am-masterformat` | none | Division classification. No host app. |
| `am-bep-docs` | `skills/am-bep-docs` | office | Word and Excel files. No model host. |
| `am-markup-intake` | `skills/am-markup-intake` | bluebeam | DISPUTED D2. Markup files first. The Revit check is optional. It uses the am-schedule-view renderer by a sibling path today. PR 2 must copy that renderer through the shared-files manifest, or move the renderer to core. |
| `am-pdf-set-compile` | `skills/am-pdf-set-compile` | files | PDF files and an Excel list. No model host. |
| `am-portfolio-layout` | `skills/am-portfolio-layout` | adobe | Portfolio pages. InDesign is optional and late. See D3. |
| `am-adobe-scripting` | `skills/am-adobe-scripting` | adobe | Other-app tool. See D3. |
| `am-excel-vba` | `skills/am-excel-vba` | office | Other-app tool. See D3. |
| `am-autocad-draw` | `skills/am-autocad-draw` | files | Writes a DXF file. It does not need AutoCAD. See D3. |
| `am-autocad-scripting` | `skills/am-autocad-scripting` | autocad | Other-app tool. It calls the am-model-health DWG audit by a sibling path today. PR 2 must copy that script through the shared-files manifest. See D3. |
| `am-ifc-check` | `skills/am-ifc-check` | files | Reads an IFC file. No Revit. |
| `am-sketchup-scripting` | `skills/am-sketchup-scripting` | sketchup | Other-app tool. See D3. |
| `am-blender-model` | `skills/am-blender-model` | files | Other-app tool. It can inspect files with no Blender. See D3. |
| `am-d5-lite` | `skills/am-d5-lite` | none | Other-app tool. The host can be SketchUp, Rhino or Revit. See D3. |
| `am-enscape-prep` | `skills/am-enscape-prep` | revit | DISPUTED D4. Metadata says revit. The skill text covers Revit and Rhino hosts. Core avoids a forced choice. |
| `am-model-viewer` | `skills/am-model-viewer` | revit | DISPUTED D5. Metadata says revit. The viewer reads a JSON export file. The mod stays separate. A Rhino-only user can view an export with no Revit plugin. |

#### A.2 Revit: archi-magic-revit (25)

| Skill | Place today | `app` metadata | Basis |
|---|---|---|---|
| `am-pyrevit7-setup` | `skills/am-pyrevit7-setup` | revit | Installs pyRevit 7 and connects Revit. |
| `am-revit-crash-doctor` | `skills/am-revit-crash-doctor` | revit | Reads Revit journals and crash data. |
| `am-safe-change` | `skills/am-safe-change` | revit | The Revit write gate: preview, dry run, Keep or Discard. |
| `am-import-from-manufacturer-rvt` | `skills/am-import-from-manufacturer-rvt` | revit | Copies types from a product .rvt into the project model. |
| `am-family-tools` | `skills/am-family-tools` | revit | Revit family library. The optional model mark is read-only in Revit. |
| `am-corner-guard` | `skills/am-corner-guard` | revit | Writes corner guards in Revit through am-safe-change. |
| `am-floor-drain` | `skills/am-floor-drain` | revit | Writes floor drains in Revit through am-safe-change. |
| `am-model-health` | `skills/am-model-health` | revit | Reads the open Revit model. |
| `am-param-qa` | `skills/am-param-qa` | revit | Reads Revit parameters. A rename goes through am-safe-change. |
| `am-material-audit` | `skills/am-material-audit` | revit | Reads Revit materials. |
| `am-quantity-takeoff` | `skills/am-quantity-takeoff` | revit | Reads Revit quantities in batches. |
| `am-fill-standards` | `skills/am-fill-standards` | revit | Revit fill types and patterns. |
| `am-reference-samples` | `skills/am-reference-samples` | revit | Revit reference sample views. |
| `am-workset-audit` | `skills/am-workset-audit` | revit | Revit worksets. |
| `am-issue-board` | `skills/am-issue-board` | revit | Issue note in the Revit model. Over the 300-line cap. See section A.5. |
| `am-shared-text-check` | `skills/am-shared-text-check` | revit | Revit text notes. |
| `am-accessibility-plan` | `skills/am-accessibility-plan` | revit | Reads Revit rooms and doors. Drawing changes go through am-safe-change. |
| `am-area-report` | `skills/am-area-report` | revit | Revit rooms and areas. |
| `am-modeling-helpers` | `skills/am-modeling-helpers` | revit | Revit room and floor reads. Writes go through am-safe-change. |
| `am-schedule-view` | `skills/am-schedule-view` | revit | Revit schedules and am-safe-change previews. The mod stays separate. |
| `am-naming-standards` | `skills/am-naming-standards` | revit | Revit type names. The apply goes through am-safe-change. |
| `am-revit-api-docs` | `plugins/revit/skills/am-revit-api-docs` | revit | Already in plugins/revit (pilot). Revit API docs for the installed year. |
| `am-pyrevit-docs` | `skills/am-pyrevit-docs` | revit | pyRevit docs and installed source. |
| `am-revit2rhino` | `skills/am-revit2rhino` | rhino | BRIDGE. Metadata app is the write target (Rhino). It stays in revit: the read, the export and the pyRevit connection are the main host work. It also calls the am-model-viewer exporter by a sibling path today. PR 2 must copy that exporter through the shared-files manifest. |
| `am-rhino2revit` | `skills/am-rhino2revit` | revit | BRIDGE. The write target and the gate are Revit: preview, dry run, Keep or Discard. |

#### A.3 Rhino: archi-magic-rhino (4)

| Skill | Place today | `app` metadata | Basis |
|---|---|---|---|
| `am-rhino-setup` | `skills/am-rhino-setup` | rhino | Connects Claude Code to Rhino through rhino-mcp. |
| `am-rhino-model-health` | `skills/am-rhino-model-health` | rhino | Reads the open Rhino document. |
| `am-rhino-area-report` | `skills/am-rhino-area-report` | rhino | Rhino areas by layer. |
| `am-rhino-layer-cleanup` | `plugins/rhino/skills/am-rhino-layer-cleanup` | rhino | Already in plugins/rhino (pilot). Writes in Rhino after a preview and an Apply answer. |

#### A.4 Disputed items. Decide each one at the gate.

- D1 am-doctor in core, with `app: revit` metadata. The plugin and the
  metadata disagree on purpose. PR 2 must say which one the skill index
  shows. Do not change the metadata in silence.
- D2 am-markup-intake in core. The old plan put it in revit. The reason
  was the am-schedule-view renderer. The renderer needs only PowerShell.
  Copy it to core through the shared-files manifest. Then core is clean.
- D3 Core holds 8 other-app tools: am-adobe-scripting, am-excel-vba,
  am-autocad-draw, am-autocad-scripting, am-sketchup-scripting,
  am-blender-model, am-d5-lite and am-enscape-prep. Core also holds
  office and file skills: am-bep-docs, am-markup-intake,
  am-pdf-set-compile, am-portfolio-layout and am-ifc-check. A core-only
  user pays the description cost of all of them. A future
  archi-magic-tools plugin can take the 8 tools. Do not make that plugin
  in PR 2. First measure the token cost. See section C.6. A new plugin
  name is a one-way door. See section C.7.
- D4 am-enscape-prep in core, with `app: revit` metadata. The skill
  covers two hosts. Core is the honest place today.
- D5 am-model-viewer skill in core, with `app: revit` metadata. The old
  plan put it in revit. The viewer reads a file. The exporter reads
  Revit, but a user can get the JSON file from another person. If the
  gate moves it to revit, am-revit2rhino loses its sibling-path problem
  and a rhino-only user loses the viewer. Record the choice.
- D6 am-are and am-markup-intake name revit skills in `next`. A `next`
  name is a route, not a file path. It is safe when the revit plugin is
  absent only if the text says the route needs that plugin. PR 2 must
  check each cross-plugin `next` line.

#### A.5 Cross-plugin file paths and the size cap

An installed plugin cannot read files above its own folder. A sibling
path such as `../am-schedule-view/...` works today in the flat layout.
It breaks after the split. These cross-plugin paths exist today:

| From (plugin after PR 2) | To (plugin after PR 2) | File |
|---|---|---|
| am-doctor (core) | am-revit-crash-doctor (revit) | recipes/local-not-compatible.md |
| am-doctor (core) | am-pyrevit7-setup (revit) | scripts/pyrevit7-setup.ps1, from doctor.ps1 |
| am-markup-intake (core) | am-schedule-view (revit) | scripts/render-table.ps1 |
| am-markup-intake (core) | am-safe-change (revit) | scripts/delete_approval.py |
| am-markup-intake (core) | am-revit-api-docs (revit) | SKILL.md link. The path is already stale: the skill is in plugins/revit/skills today, not in skills |
| am-autocad-scripting (core) | am-model-health (revit) | scripts/dwg_cad_audit.py |
| am-revit2rhino (revit) | am-model-viewer (core) | scripts/export_bim_json.py |

PR 2 must fix each row in one of two ways. Copy the file through the
shared-files manifest, or rewrite the text to name the skill and stop.
A link to a file in another plugin is not a fix.

Size cap: check-skills fails a moved skill over 300 lines without the
house rules. Two skills are over the cap today: am-issue-board (358
lines) and am-markup-intake (318 lines). The count uses a 53-line house
rules tail. Both skills need a split into references before they move.
scripts/tests/test-checks.ps1 still lists 4 skills over the cap. Two of
the 4 are under the cap now. Its simulated split also uses the old
groups: core 3, rhino 1, all other skills in revit. PR 2 must update
that test to this mapping. If it does not, the test proves a layout
that nobody plans to ship.

### B. Independent count check (2026-12-17, main 3f20b32)

Two methods. Method 1 counts the tree. Method 2 reads the documents and
the CI output. They agree on skills, mods and marketplace entries. They
do not agree on test coverage. Section B.3 and B.4 give the gaps.

#### B.1 Tree count against document count

| Item | Tree | Document or CI | Result |
|---|---|---|---|
| Skills in skills/ | 54 | README Skills table has 56 rows | See next row |
| Skills in plugins/*/skills/ | 2 (am-revit-api-docs, am-rhino-layer-cleanup) | check-skills CI output: "Checked 56 skill folder(s)" | 54 + 2 = 56. Agree |
| README Skills table | 56 skills in the tree | 56 rows, each skill once | Agree |
| README Mods table | 3 mods in mods/ | 3 rows | Agree. Two rows repeat skill names. A raw row count gives 59, not 59 skills |
| Marketplace entries | 9 in .claude-plugin/marketplace.json | archi-magic, archi-magic-rhino, archi-magic-revit, 3 mods, superpowers, frontend-design, rhino-mcp | 9. Agree |
| Plugin manifests | 6 plugin.json files: root, plugins/revit, plugins/rhino, 3 mods | check-skills: "split plugin manifests: 2", "mod manifests: 3" | Agree. There is no archi-magic-core manifest. See section C.8 |
| External pins | 3 entries with a sha | check-skills: "external dependency pins: 3" | Agree |
| Shared files | 55 copies in scripts/lib/shared-files.ps1 | check-skills: "55 of 55 copies in sync" | Agree |
| Agents | 1: agents/am-feedback-scout.md | README maintainer text names it | Agree |
| Hooks | See B.2 | hooks/hooks.json | Agree, with one note in B.2 |
| Tests folders | 58 folders named tests | CI: "Python test folders run: 51" | Not the same set. See B.3 |
| Skills with no tests folder | 3: am-grilling, am-grill-me, am-import-from-manufacturer-rvt | No document names them | 53 of 56 skills have a tests folder |
| am-welcome sibling list | 54 skills in skills/ | CI step: "Expected 53, listed 53" | The step counts skills/ minus am-welcome. It does not count the 2 plugin skills. A list of 53 is not a list of 56 |

The check-skills numbers above are from the CI run on main 3f20b32
(2026-12-17). The same numbers print in the check job and in the
windows-ps51 job.

#### B.2 Hooks inventory

hooks/hooks.json has 4 events and 10 hook entries.

| Event | Entries | Scripts |
|---|---|---|
| SessionStart | 6 | session-rules, session-language, update-check, session-start-feedback, feedback-scout-nudge, standards-recheck-reminder |
| SessionEnd | 1 | session-end-feedback |
| UserPromptSubmit | 2 | feedback-scout-nudge, usage-guard adapter |
| PreToolUse | 1 | usage-guard adapter |

That is 8 distinct scripts. hooks/ also holds session-rules.md and the
usage-guard folder (core script, RULES.md and provider adapters).
hooks/tests holds 15 test scripts. CI runs 4 of them. See B.3.
Note: the rules hook must stay in exactly one hooks.json. check-skills
already fails on two owners. After PR 2 the owner is core. The meta
guard hook G1 must not read session-rules.md, or the check fails.

#### B.3 Test coverage matrix: each tests folder against CI

CI is .github/workflows/check-skills.yml. It has 3 jobs: check,
windows-ps51 and windows-pytest. The Python loop in check runs each
folder in skills/*/tests, mods/*/tests, plugins/*/skills/*/tests and
scripts/tests that has a test_*.py file. It ran 51 folders. The
windows-pytest job runs scripts/run-python-tests.ps1. It also ran 51
folders. A folder with no test_*.py file is skipped in silence. That
skip hides the mods TypeScript gap.

| Tests folder | Python test files | ps1 files | CI truth |
|---|---|---|---|
| `design/tests` | 0 | 0 | node design/tests/theme.test.js runs in check. |
| `hooks/tests` | 0 | 15 | 4 of 15 ps1 run in windows-ps51 (update-check, session-start-feedback, session-end-feedback, standards-recheck). 11 ps1 parse only. |
| `mods/am-rhino-setback/tests` | 12 | 0 | Python runs in check and windows-pytest. |
| `mods/am-schedule-view/tests` | 0 | 0 | GAP. One TypeScript test (table.test.ts). No CI step runs it. The Python loop skips the folder: it has no test_*.py file. |
| `plugins/revit/skills/am-revit-api-docs/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `plugins/rhino/skills/am-rhino-layer-cleanup/tests` | 1 | 0 | Python runs in check (Linux) and windows-pytest. |
| `scripts/tests` | 5 | 6 | Python runs in check and windows-pytest. 2 of 6 ps1 run in windows-ps51 (test-checks, test-run-python-tests). 4 ps1 parse only. test-install-provider.sh does not run. |
| `skills/am-accessibility-plan/tests` | 7 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-adobe-scripting/tests` | 0 | 1 | 1 ps1 parse only. It does not run in CI. |
| `skills/am-aia-contracts/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-are/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-area-report/tests` | 3 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-autocad-draw/tests` | 1 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-autocad-scripting/tests` | 0 | 1 | 1 ps1 parse only. It does not run in CI. |
| `skills/am-backlog/tests` | 3 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-bep-docs/tests` | 6 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-blender-model/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-corner-guard/tests` | 1 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-d5-lite/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-design-principles/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-doctor/tests` | 3 | 10 | Python runs in check and windows-pytest. 5 of 10 ps1 run in windows-ps51. 5 ps1 parse only. |
| `skills/am-enscape-prep/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-excel-vba/tests` | 1 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-family-tools/tests` | 3 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-feedback/tests` | 8 | 1 | Python runs in check and windows-pytest. Its 1 ps1 (test-feedback-state) runs in windows-ps51. |
| `skills/am-fill-standards/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-floor-drain/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-ifc-check/tests` | 1 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-issue-board/tests` | 21 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-markup-intake/tests` | 13 | 1 | Python runs in check and windows-pytest. Its 1 ps1 (Bluebeam summary) parses only. |
| `skills/am-masterformat/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-material-audit/tests` | 6 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-model-health/tests` | 33 | 0 | Python runs in check and windows-pytest. The .NET AutoCAD contract tests in tests/autocad also run in check. |
| `skills/am-model-viewer/tests` | 10 | 0 | Python runs in check and windows-pytest. Node: npm test (14 test files) and npm run mutate run in check. browser-check.js is manual only. |
| `skills/am-modeling-helpers/tests` | 7 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-naming-standards/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-param-qa/tests` | 3 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-pdf-set-compile/tests` | 9 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-portfolio-layout/tests` | 3 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-pyrevit-docs/tests` | 0 | 1 | Its 1 ps1 runs in windows-ps51. No Python tests. |
| `skills/am-pyrevit7-setup/tests` | 0 | 8 | 5 of 7 test ps1 run in windows-ps51. test-files-in-use and test-update-check parse only. stub.ps1 is a helper. |
| `skills/am-quantity-takeoff/tests` | 3 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-reference-samples/tests` | 4 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-research/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-revit-crash-doctor/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-revit2rhino/tests` | 3 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-rhino-area-report/tests` | 1 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-rhino-model-health/tests` | 5 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-rhino-setup/tests` | 1 | 1 | Python runs in check and windows-pytest. Its 1 ps1 parses only. |
| `skills/am-rhino2revit/tests` | 1 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-safe-change/tests` | 86 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-schedule-view/tests` | 5 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-shared-text-check/tests` | 5 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-sketchup-scripting/tests` | 1 | 1 | Python runs in check and windows-pytest. Its 1 ps1 parses only. |
| `skills/am-study-plan/tests` | 1 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-typology/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |
| `skills/am-welcome/tests` | 4 | 4 | Python runs in check and windows-pytest. 1 of 4 ps1 runs in windows-ps51 (test-list-skills), plus the sibling-list step. 3 ps1 parse only. |
| `skills/am-workset-audit/tests` | 2 | 0 | Python runs in check (Linux) and windows-pytest. |

Gaps from the matrix:

1. Mods TypeScript tests do not run in CI. mods/am-schedule-view/tests/
   table.test.ts has no CI step. mods/am-model-viewer/hooks/
   register.test.ts also has no CI step. It is not in a tests folder,
   so a tests-folder count misses it. The am-model-viewer SKILL.md says
   to run `claude plugin test mods/am-model-viewer` by hand.
2. PowerShell tests run by name, not by folder. 49 test-*.ps1 files
   exist. CI runs 19 of them in windows-ps51. The other 30 parse under
   Windows PowerShell 5.1 and do not run. A new ps1 test does not run
   until a person adds its name to the workflow. This plan does not
   change the workflow. PR 2 must add each moved ps1 test by name, or
   accept parse-only cover in writing.
3. hooks/tests runs 4 of 15. The usage-guard tests (8 files) and the
   session-rules, session-language and feedback-scout-nudge tests
   parse only.
4. The viewer browser check is manual. No CI step opens a browser.

#### B.4 CONTRIBUTING checks table against the workflow

CONTRIBUTING.md says: "These are the checks CI runs." Row by row:

| CONTRIBUTING row | Workflow truth | Verdict |
|---|---|---|
| check-skills.ps1 | Runs in check (pwsh) and windows-ps51 (PowerShell 5.1). CI has no private-terms list | True, with the private-terms note |
| check-version-bump.ps1 | Runs in check, with the base commit from the event | True |
| scripts/tests/test-checks.ps1 | Runs in windows-ps51 | True |
| node design/tests/theme.test.js | Runs in check | True |
| Viewer npm ci, npm test, npm run mutate | Runs in check, with --prefix skills/am-model-viewer | True |
| Viewer in a real browser | No CI step | Not true. It is a manual check |
| Python tests in skills/*/tests and mods/*/tests | CI also runs plugins/*/skills/*/tests and scripts/tests. The row omits both. The Windows text also omits them, but run-python-tests.ps1 includes them | Row is short. CI runs more than the row says |
| Hooks and doctor: hooks/tests/*.ps1, skills/am-doctor/tests/*.ps1 | CI runs named files only: 4 of 15 hook tests, 5 of 10 doctor tests | Not true as a glob. See B.3 gap 2 |
| Every .ps1 parses under PowerShell 5.1 | windows-ps51 parses 120 ps1 files, 0 errors | True |

CI also runs checks that the table does not name: shell script parse
and merge-queue help, the .NET AutoCAD contract tests, the
run-python-tests runner test, and the am-welcome sibling-list step.
Fix the table in PR 2, or in a small docs change before PR 2. Do not
fix it by a workflow change in this prerequisite step.

### C. archi-magic-core design page

#### C.1 Manifest

File: plugins/core/.claude-plugin/plugin.json. Draft content:

```json
{
  "name": "archi-magic-core",
  "description": "Core archi-magic skills for Claude Code: welcome, feedback, backlog, research, typology, office and file tools, and the session hooks. Revit and Rhino skills are separate plugins.",
  "author": {
    "name": "zsenarchitect"
  },
  "repository": "https://github.com/zsenarchitect/archi-magic",
  "keywords": ["aec", "architecture", "bim"],
  "dependencies": ["superpowers", "frontend-design"]
}
```

Rules for the manifest:

- `name` is archi-magic-core. It must equal the marketplace entry name.
  check-skills already fails on a mismatch for plugins/*.
- `dependencies` is exactly superpowers and frontend-design. Bare names
  resolve in this marketplace. Assumption A2 still needs the trial.
- No `version` field. check-version-bump fails on a pinned version.
  The commit is the version, as today.
- The marketplace entry is name archi-magic-core, source ./plugins/core.
  Its description must not say "Pinned to vX". check-skills fails a
  local entry with that text.

#### C.2 Content boundary

Core holds:

- The 27 skills in section A.1, in plugins/core/skills/.
- All hooks: hooks/hooks.json and every script under hooks/, in
  plugins/core/hooks/. The rules hook lives here and nowhere else.
- agents/am-feedback-scout.md, in plugins/core/agents/.
- The shared libraries that core skills and hooks need at run time.
  Each one arrives by the shared-files manifest. See C.4.

Core does not hold Revit skills, Rhino skills, mods, or the meta guard
hook. A core-only install must start a session with no Revit and no
Rhino on the PC. No core hook may fail when Revit or Rhino is absent.
The hooks already promise to never block the session. Keep that promise
as a test, not as a comment.

#### C.3 The meta plugin after PR 2

The meta keeps the name archi-magic and the source ./ (trade-off T1).
After PR 2 it holds only:

- The G1 guard hook. It reads installed_plugins.json. It warns when
  core, revit or rhino is missing or disabled. It prints the exact fix.
- `dependencies`: archi-magic-core, archi-magic-revit, archi-magic-rhino.

The meta holds no skills, no agents and no other hook. In particular,
superpowers and frontend-design leave the meta. They arrive through
core. Drop them from the meta only after trial step 2(a) proves that
path. Until then, keep them in both places. A duplicate dependency is
safe. A missing dependency breaks the load.

#### C.4 Shared files

The manifest is scripts/lib/shared-files.ps1. It has 55 copies today.
Source is the one place to edit. The sync script writes each copy.
check-skills fails on a drifted or missing copy. PR 2 uses the same
manifest. It does not add a second copy system.

New copies that PR 2 needs, at a minimum:

- The 7 cross-plugin files in section A.5, or a text rewrite for each.
- am-log.ps1, am-plugins.ps1 and am-json.ps1 for each plugin that
  reads them at run time. Today they live in scripts/lib. An installed
  plugin cannot read scripts/lib. Each user plugin needs its own copy,
  or the code must move into core and ship as a copy in revit and rhino.
- handoff.py copies follow their skills. The manifest paths change
  with the skill paths. The sync must stay green after each move.

Test rule: break one copy, see check-skills fail, restore it, see it
pass. Record that mutation proof in the PR 2 description.

#### C.5 am-welcome must become app-neutral

Today am-welcome is a Revit welcome. Its SKILL.md names Revit 85 times
and Rhino 2 times. The description promises "how to use Claude with
Revit". That text is wrong for a core-only or core+rhino user.

PR 2 changes am-welcome to branch on the installed plugins:

1. Read the installed archi-magic plugins. Use am-plugins.ps1 logic.
2. Show only the skill table for the installed plugins.
3. Ask about Revit setup only when archi-magic-revit is installed.
   Ask about Rhino setup only when archi-magic-rhino is installed.
4. Keep the office file record, the language record and the
   orchestrator-mode record. They are app-neutral today.
5. Keep the list-skills step honest. It must list skills from every
   installed archi-magic plugin. The CI sibling step must count 56
   after the split, not 53.

#### C.6 Token cost: how to measure again

The section 1 numbers are stale. They measure 17 skills. Do not reuse
the 1.5k core+rhino target. It was set for 20 skills.

Description text today, as a size proxy only: core 27 skills use
20,961 characters. Revit 25 skills use 21,270 characters. Rhino 4
skills use 3,739 characters. Total 45,970 characters. Characters are
not tokens. Use them only to plan the measurement.

Measurement rules for PR 2:

1. Measure before the split and after the split, on the same Claude
   Code version, in a throwaway CLAUDE_CONFIG_DIR.
2. Use `claude plugin details <name>` for each plugin. Record the
   always-on token cost per plugin. Record the CLI version.
3. Measure 4 installs: meta (all), core only, core+revit, core+rhino.
   Mods stay off in all 4. Superpowers and frontend-design stay on.
   Report their cost as a separate line. Do not hide it in core.
4. The skill counts must sum to 56 in the meta install. Core only
   shows 27. Core+revit shows 52. Core+rhino shows 31.
5. Set the pass mark from the before numbers, before PR 2 merges.
   A fair mark: core+rhino always-on cost is at most 60 percent of
   the meta cost, with superpowers and frontend-design excluded from
   both sides. If the mark fails, the split is still valid for
   structure. Say so in the release note. Do not claim a token saving
   that the numbers do not show.
6. Existing meta users save about 0 tokens. That sentence from
   section 1 is still true. Keep it in the release note.

#### C.7 Rollback and the name burn warning

Rollback is a revert PR. It restores the flat layout in the meta. It
removes the core, revit and rhino entries. It adds null renames and
forceRemoveDeletedPlugins. The release note tells direct core, revit
and rhino installers to install archi-magic@archi-magic.

Warning: renames are append-only. A rollback burns the names
archi-magic-core, archi-magic-revit and archi-magic-rhino. A retry
needs new names. The same warning applies to a future
archi-magic-tools plugin. Do not create a plugin name to test an idea.
Test on the split/trial branch from the git remote, as section 3,
step 4 says. A local path install gives false passes.

#### C.8 Risk today: two pilot plugins depend on a plugin that does not exist

This risk is live on main 3f20b32. It is not a PR 2 problem only.

- plugins/revit/.claude-plugin/plugin.json declares
  `dependencies: ["archi-magic-core"]`.
- plugins/rhino/.claude-plugin/plugin.json declares the same.
- The marketplace has entries archi-magic-revit and archi-magic-rhino.
  Both descriptions say "Needs archi-magic-core."
- There is no archi-magic-core entry in the marketplace. There is no
  plugins/core folder. The dependency points at nothing.

A user who installs archi-magic-revit or archi-magic-rhino today asks
Claude Code to resolve a dependency that this marketplace cannot
supply. The exact failure is not verified here. It needs a live
install test in a throwaway config. Do not guess the error text.

Fix order: ship core first, or remove the dependency from both pilots
until core exists. The safe short fix is to remove the dependency and
the "Needs archi-magic-core" text from both pilots. Add them back in
the same PR that adds the core entry. PR 2 is that PR. Until then, the
marketplace must not promise a plugin it does not have.

#### C.9 PR 2 checklist, from this record

1. User go-ahead at the decision gate.
2. Isolated trial from the git branch. Record A2, A3, A7 and A8.
3. Move skills by the mapping in section A. Update the simulated
   split test to the same mapping.
4. Split am-issue-board and am-markup-intake under the 300-line cap.
5. Fix the 7 cross-plugin paths in section A.5.
6. Add the core manifest and entry. Restore the pilot dependencies in
   the same PR. See C.8.
7. Make am-welcome app-neutral. See C.5.
8. Measure tokens by C.6. Set the pass mark before the merge.
9. Add each moved ps1 test to the workflow by name, or accept
   parse-only cover in writing. This prerequisite change does not
   touch the workflow.
10. Fix the CONTRIBUTING checks table. See B.4.

## PR 2 record (2026-12-17)

Mapping final at merge base: core 30, revit 26, rhino 4. Total 60.
The prerequisite table (core 27) plus am-sun-study, am-scan-to-bim and
am-site-terrain in core, and am-detail-sheet in revit. Two skills were
still in flight at the freeze point (am-coord-round for revit,
am-photo-plan for core); their PRs place them in the plugin folder when
they land. am-issue-board and am-markup-intake were split under the
300-line cap (net 252 and 259).

Step 4 isolation trial, Claude Code CLI 2.1.352, throwaway config dirs,
marketplace added from the git branch (not a local path):

- A2 transitive dependencies: PASS. Fresh install of archi-magic-core
  pulled superpowers and frontend-design. Fresh install of the meta
  plugin (declares only the three parts) pulled all five. Fresh install
  of archi-magic-revit pulled core plus both external plugins. The meta
  manifest therefore drops the two external names.
- A3 update path: PASS with the documented steps. Simulated with a
  local git marketplace: old flat archi-magic installed, source advanced
  to the split tree, marketplace update alone left the meta plugin
  "failed to load" (visible, not silent), then plugin update pulled the
  three parts and all six plugins showed enabled after restart. The
  README update steps say: update the marketplace, update the plugin,
  run /reload-plugins.
- A7 uninstall meta: parts stay installed and enabled; the CLI names
  them as no longer needed and offers prune. The guard hook leaves with
  the meta plugin.
- A8 disable or uninstall core: disabling core is refused while revit
  or rhino is enabled, with the exact command to disable all three.
  Uninstalling core warns it is required; revit and rhino then show
  "failed to load" in the plugin list. No silent half-state. With the
  meta plugin present, the G1 guard hook also warns at session start
  and names the install command.

Token cost (plugin details, always-on): core ~5,858, revit ~5,474,
rhino ~973, meta ~0. Parts total ~12,305. Core plus rhino ~6,831,
which is 55% of the parts total, under the 60% pass mark in C.6.
Superpowers (~706) and frontend-design (~59) are separate. Existing
meta users save about nothing; the saving is for core-only and
core-plus-rhino installs.

Not proven by the CLI trial: the guard hook and the core session hooks
inside a signed-in interactive session, and the update on a real user
machine. Those stay on the desktop acceptance list.
