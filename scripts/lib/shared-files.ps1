# Shared files (S1, docs/plans/2026-10-24-plugin-split.md): files that more than one plugin or skill
# needs at run time. An installed plugin cannot read files above its own folder, so each user gets
# a byte-identical copy. Source is the single place to edit; Copy is generated.
#   scripts/sync-shared-files.ps1  writes every Copy from its Source
#   scripts/check-skills.ps1       fails when a Copy differs from its Source or is missing
# Paths are relative to the repo root. Dot-sourced; defines $AmSharedFiles.
# Order: run scripts/sync-design-tokens.ps1 first (it updates the mod's template.html), then this.
$AmSharedFiles = @(
    # am-model-viewer skill: build-viewer.mjs builds the page from these. The mod is the source; its own
    # tests (skills/am-model-viewer/tests) test the source copy.
    @{ Source = 'mods/am-model-viewer/viewer/build.mjs';       Copy = 'skills/am-model-viewer/viewer/build.mjs' },
    @{ Source = 'mods/am-model-viewer/viewer/template.html';   Copy = 'skills/am-model-viewer/viewer/template.html' },
    @{ Source = 'mods/am-model-viewer/viewer/viewer-core.mjs'; Copy = 'skills/am-model-viewer/viewer/viewer-core.mjs' },
    @{ Source = 'mods/am-model-viewer/viewer/demo.json';       Copy = 'skills/am-model-viewer/viewer/demo.json' },
    # Publishing a page as a claude.ai artifact (docs/publishing-artifacts.md). Each skill that publishes gets its own copy,
    # because an installed skill cannot read files above its own folder. Add one line here for each such skill.
    @{ Source = 'docs/publishing-artifacts.md';                Copy = 'skills/am-markup-intake/references/publishing-artifacts.md' }
    # Rhino gotchas (skills/am-rhino-setup/references/rhino-gotchas.md). The moved
    # am-rhino-layer-cleanup skill reads the "Slots" and "Which document and slot"
    # pages, and an installed plugin cannot read files above its own folder, so it
    # holds its own copy. Edit the source, then run scripts/sync-shared-files.ps1.
    @{ Source = 'skills/am-rhino-setup/references/rhino-gotchas.md'; Copy = 'plugins/rhino/skills/am-rhino-layer-cleanup/references/rhino-gotchas.md' }
    # JSON helper for Windows PowerShell 5.1 (no 2 MB limit, arrays stay arrays). The scripts/lib file is the source.
    @{ Source = 'scripts/lib/am-json.ps1'; Copy = 'skills/am-schedule-view/scripts/lib/am-json.ps1' },
    # Units helpers for Revit-Rhino moves. The source is the am-revit2rhino copy;
    # am-rhino2revit holds the copy. A test in each skill checks that the two files
    # match. Edit the source, then run scripts/sync-shared-files.ps1.
    @{ Source = 'skills/am-revit2rhino/scripts/transfer_units.py'; Copy = 'skills/am-rhino2revit/scripts/transfer_units.py' },
    # Skill loader tests (issue #297). One file, 14 copies. VERSIONED comes from a
    # scan of the skill's own scripts/, so every copy is the same file. Edit the
    # source, then run scripts/sync-shared-files.ps1.
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-issue-board/tests/test_script_loader.py' },
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-modeling-helpers/tests/test_script_loader.py' },
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-quantity-takeoff/tests/test_script_loader.py' },
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-shared-text-check/tests/test_script_loader.py' },
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-area-report/tests/test_script_loader.py' },
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-fill-standards/tests/test_script_loader.py' },
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-floor-drain/tests/test_script_loader.py' },
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-markup-intake/tests/test_script_loader.py' },
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-material-audit/tests/test_script_loader.py' },
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-model-health/tests/test_script_loader.py' },
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-param-qa/tests/test_script_loader.py' },
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-safe-change/tests/test_script_loader.py' },
    @{ Source = 'skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'skills/am-workset-audit/tests/test_script_loader.py' }
)
