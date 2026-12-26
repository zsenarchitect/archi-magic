# Shared files (S1, docs/plans/2026-10-24-plugin-split.md): files that more than one plugin or skill
# needs at run time. An installed plugin cannot read files above its own folder, so each user gets
# a byte-identical copy. Source is the single place to edit; Copy is generated.
#   scripts/sync-shared-files.ps1  writes every Copy from its Source
#   scripts/check-skills.ps1       fails when a Copy differs from its Source or is missing
# Paths are relative to the repo root. Dot-sourced; defines $AmSharedFiles, $AmSharedParts and the
# Get-AmShared* functions for the parts (second half of this file; see shared/README.md).
# Order: run scripts/sync-design-tokens.ps1 first (it updates the mod's template.html), then this.
$AmSharedFiles = @(
    # am-model-viewer skill: build-viewer.mjs builds the page from these. The mod is the source; its own
    # tests (plugins/core/skills/am-model-viewer/tests) test the source copy.
    @{ Source = 'mods/am-model-viewer/viewer/build.mjs';       Copy = 'plugins/core/skills/am-model-viewer/viewer/build.mjs' },
    @{ Source = 'mods/am-model-viewer/viewer/template.html';   Copy = 'plugins/core/skills/am-model-viewer/viewer/template.html' },
    @{ Source = 'mods/am-model-viewer/viewer/viewer-core.mjs'; Copy = 'plugins/core/skills/am-model-viewer/viewer/viewer-core.mjs' },
    @{ Source = 'mods/am-model-viewer/viewer/demo.json';       Copy = 'plugins/core/skills/am-model-viewer/viewer/demo.json' },
    # Publishing a page as a claude.ai artifact (docs/publishing-artifacts.md). Each skill that publishes gets its own copy,
    # because an installed skill cannot read files above its own folder. Add one line here for each such skill.
    @{ Source = 'docs/publishing-artifacts.md';                Copy = 'plugins/core/skills/am-markup-intake/references/publishing-artifacts.md' }
    # Rhino gotchas (plugins/rhino/skills/am-rhino-setup/references/rhino-gotchas.md). The moved
    # am-rhino-layer-cleanup skill reads the "Slots" and "Which document and slot"
    # pages, and an installed plugin cannot read files above its own folder, so it
    # holds its own copy. Edit the source, then run scripts/sync-shared-files.ps1.
    @{ Source = 'plugins/rhino/skills/am-rhino-setup/references/rhino-gotchas.md'; Copy = 'plugins/rhino/skills/am-rhino-layer-cleanup/references/rhino-gotchas.md' }
    @{ Source = 'plugins/rhino/skills/am-rhino-setup/references/rhino-gotchas.md'; Copy = 'plugins/rhino/skills/am-rhino-surface-pattern/references/rhino-gotchas.md' }
    # Plan picture page and its pinned optional package (matplotlib). Rhino and Revit skills are separate
    # plugins, so am-safe-change holds a copy of both files.
    @{ Source = 'plugins/rhino/skills/am-rhino-setup/references/plan-picture.md'; Copy = 'plugins/revit/skills/am-safe-change/references/plan-picture.md' },
    @{ Source = 'plugins/rhino/skills/am-rhino-setup/requirements-plan-picture.txt'; Copy = 'plugins/revit/skills/am-safe-change/requirements-plan-picture.txt' },
    # JSON helper for Windows PowerShell 5.1 (no 2 MB limit, arrays stay arrays). The scripts/lib file is the source.
    @{ Source = 'scripts/lib/am-json.ps1'; Copy = 'plugins/revit/skills/am-schedule-view/scripts/lib/am-json.ps1' },
    # Units helpers for Revit-Rhino moves. The source is the am-revit2rhino copy;
    # am-rhino2revit holds the copy. A test in each skill checks that the two files
    # match. Edit the source, then run scripts/sync-shared-files.ps1.
    @{ Source = 'plugins/revit/skills/am-revit2rhino/scripts/transfer_units.py'; Copy = 'plugins/revit/skills/am-rhino2revit/scripts/transfer_units.py' },
    # New-view side elements (issue #593). The am-safe-change copy is the source;
    # the am-issue-board clash view holds the copy. Edit the source, then run
    # scripts/sync-shared-files.ps1.
    @{ Source = 'plugins/revit/skills/am-safe-change/scripts/view_side_elements.py'; Copy = 'plugins/revit/skills/am-issue-board/scripts/view_side_elements.py' },
    # Bounded CAD file reader. The DWG audit qualification (issue #188) needs it without the revit plugin.
    @{ Source = 'plugins/revit/skills/am-model-health/scripts/cad_file_inventory.py'; Copy = 'plugins/core/skills/am-autocad-scripting/scripts/cad_file_inventory.py' },
    # Skill loader tests (issue #297). One file, 14 copies. VERSIONED comes from a
    # scan of the skill's own scripts/, so every copy is the same file. Edit the
    # source, then run scripts/sync-shared-files.ps1.
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/revit/skills/am-issue-board/tests/test_script_loader.py' },
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/revit/skills/am-modeling-helpers/tests/test_script_loader.py' },
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/revit/skills/am-quantity-takeoff/tests/test_script_loader.py' },
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/revit/skills/am-shared-text-check/tests/test_script_loader.py' },
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/revit/skills/am-area-report/tests/test_script_loader.py' },
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/revit/skills/am-fill-standards/tests/test_script_loader.py' },
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/revit/skills/am-floor-drain/tests/test_script_loader.py' },
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/core/skills/am-markup-intake/tests/test_script_loader.py' },
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/revit/skills/am-material-audit/tests/test_script_loader.py' },
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/revit/skills/am-model-health/tests/test_script_loader.py' },
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/revit/skills/am-param-qa/tests/test_script_loader.py' },
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/revit/skills/am-safe-change/tests/test_script_loader.py' },
    @{ Source = 'plugins/revit/skills/am-accessibility-plan/tests/test_script_loader.py'; Copy = 'plugins/revit/skills/am-workset-audit/tests/test_script_loader.py' },
    # Hand-off files (docs/plans/2026-12-13-skill-family-tree.md, section 3). One writer and reader; the
    # scripts/lib file is the source. Every skill that declares produces or consumes holds a copy.
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-accessibility-plan/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-adobe-scripting/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-area-report/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-autocad-draw/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-blender-model/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-enscape-prep/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-autocad-scripting/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-d5-lite/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-fill-standards/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-ifc-check/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-issue-board/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-markup-intake/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-material-audit/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-model-health/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-model-viewer/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-modeling-helpers/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-naming-standards/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-param-qa/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-pdf-set-compile/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-portfolio-layout/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-quantity-takeoff/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-revit2rhino/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/rhino/skills/am-rhino-area-report/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/rhino/skills/am-rhino-model-health/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-rhino2revit/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-safe-change/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-schedule-view/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-shared-text-check/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-sketchup-scripting/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-sun-study/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-scan-to-bim/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-site-terrain/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-coord-round/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/core/skills/am-photo-plan/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/revit/skills/am-workset-audit/scripts/handoff.py' },
    @{ Source = 'scripts/lib/handoff.py'; Copy = 'plugins/rhino/skills/am-city-context/scripts/handoff.py' },
    # Phase 3: watched runner
    # Watched child process runner (ConvertTo-ArgString, Invoke-CliWatched). Every app helper uses its own
    # copy. scripts/revit-auto-test.ps1 lives in the repo and dot-sources the source directly.
    @{ Source = 'scripts/lib/am-run-watched.ps1'; Copy = 'plugins/core/skills/am-adobe-scripting/scripts/lib/am-run-watched.ps1' },
    @{ Source = 'scripts/lib/am-run-watched.ps1'; Copy = 'plugins/core/skills/am-autocad-scripting/scripts/lib/am-run-watched.ps1' },
    @{ Source = 'scripts/lib/am-run-watched.ps1'; Copy = 'plugins/core/skills/am-sketchup-scripting/scripts/lib/am-run-watched.ps1' },
    @{ Source = 'scripts/lib/am-run-watched.ps1'; Copy = 'plugins/core/skills/am-markup-intake/scripts/lib/am-run-watched.ps1' },
    # Modular split (PR 2): an installed plugin cannot read files above its own folder.
    # The core hooks, am-doctor and am-welcome read the shared libs at the plugin root
    # (plugins/core/scripts/lib); the Revit setup and docs skills read am-log the same way.
    @{ Source = 'scripts/lib/am-log.ps1'; Copy = 'plugins/core/scripts/lib/am-log.ps1' },
    @{ Source = 'scripts/lib/am-log.ps1'; Copy = 'plugins/revit/scripts/lib/am-log.ps1' },
    @{ Source = 'scripts/lib/am-plugins.ps1'; Copy = 'plugins/core/scripts/lib/am-plugins.ps1' },
    @{ Source = 'scripts/lib/am-standards-state.ps1'; Copy = 'plugins/core/scripts/lib/am-standards-state.ps1' },
    @{ Source = 'scripts/lib/am-standards-state.ps1'; Copy = 'plugins/revit/scripts/lib/am-standards-state.ps1' },
    # am-doctor (core) reads the add-in trust helper at the plugin root the same way.
    @{ Source = 'scripts/lib/revit-addin-trust.ps1'; Copy = 'plugins/core/scripts/lib/revit-addin-trust.ps1' },
    @{ Source = 'scripts/lib/revit-bridge-diagnostic.ps1'; Copy = 'plugins/core/scripts/lib/revit-bridge-diagnostic.ps1' },
    @{ Source = 'scripts/record-standards-check.ps1'; Copy = 'plugins/core/scripts/record-standards-check.ps1' },
    # am-issue-board and am-naming-standards (plugin revit) record a standards recheck from their own plugin.
    @{ Source = 'scripts/record-standards-check.ps1'; Copy = 'plugins/revit/scripts/record-standards-check.ps1' },
    # Cross-plugin skill files (plan section A.5): the reader skill holds a checked copy.
    @{ Source = 'plugins/revit/skills/am-schedule-view/scripts/render-table.ps1'; Copy = 'plugins/core/skills/am-markup-intake/scripts/render-table.ps1' },
    @{ Source = 'scripts/lib/am-json.ps1'; Copy = 'plugins/core/skills/am-markup-intake/scripts/lib/am-json.ps1' },
    @{ Source = 'plugins/revit/skills/am-model-health/scripts/dwg_cad_audit.py'; Copy = 'plugins/core/skills/am-autocad-scripting/scripts/dwg_cad_audit.py' },
    @{ Source = 'plugins/core/skills/am-model-viewer/scripts/export_bim_json.py'; Copy = 'plugins/revit/skills/am-revit2rhino/scripts/export_bim_json.py' },
    @{ Source = 'plugins/core/skills/am-model-viewer/scripts/project_page.py'; Copy = 'plugins/revit/skills/am-issue-board/scripts/project_page.py' },
    @{ Source = 'plugins/core/skills/am-markup-intake/scripts/document_tables.py'; Copy = 'plugins/revit/skills/am-safe-change/scripts/document_tables.py' },
    @{ Source = 'plugins/revit/skills/am-issue-board/scripts/issue_board.py'; Copy = 'plugins/core/skills/am-model-viewer/scripts/issue_board.py' }
    # am-safe-change runs the preview page and the texture recipe from its own folder (an installed
    # skill cannot read the folder of another skill).
    @{ Source = 'plugins/revit/skills/am-schedule-view/scripts/render-table.ps1'; Copy = 'plugins/revit/skills/am-safe-change/scripts/render-table.ps1' },
    @{ Source = 'plugins/revit/skills/am-schedule-view/scripts/screenshot-html.ps1'; Copy = 'plugins/revit/skills/am-safe-change/scripts/screenshot-html.ps1' },
    @{ Source = 'scripts/lib/am-json.ps1'; Copy = 'plugins/revit/skills/am-safe-change/scripts/lib/am-json.ps1' },
    @{ Source = 'plugins/revit/skills/am-schedule-view/assets/viewer-template.html'; Copy = 'plugins/revit/skills/am-safe-change/assets/viewer-template.html' },
    @{ Source = 'plugins/revit/skills/am-material-audit/scripts/read_texture_paths.py'; Copy = 'plugins/revit/skills/am-safe-change/scripts/read_texture_paths.py' },
    @{ Source = 'plugins/revit/skills/am-material-audit/scripts/texture_report.py'; Copy = 'plugins/revit/skills/am-safe-change/scripts/texture_report.py' },
    @{ Source = 'plugins/revit/skills/am-material-audit/scripts/lib/texture_paths.py'; Copy = 'plugins/revit/skills/am-safe-change/scripts/lib/texture_paths.py' }
    # Modules that a script imports from its own folder: the family thumbnail writer and the batch audit
    # (am-model-health), and the MEP route trial preflight (am-safe-change).
    @{ Source = 'plugins/revit/skills/am-safe-change/scripts/family_preview_plan.py'; Copy = 'plugins/revit/skills/am-model-health/scripts/family_preview_plan.py' },
    @{ Source = 'plugins/revit/skills/am-safe-change/scripts/focus_view_preview.py'; Copy = 'plugins/revit/skills/am-model-health/scripts/focus_view_preview.py' },
    @{ Source = 'plugins/revit/skills/am-safe-change/scripts/view_side_elements.py'; Copy = 'plugins/revit/skills/am-model-health/scripts/view_side_elements.py' },
    @{ Source = 'plugins/revit/skills/am-safe-change/scripts/lib/run_record.py'; Copy = 'plugins/revit/skills/am-model-health/scripts/lib/run_record.py' },
    @{ Source = 'plugins/revit/skills/am-safe-change/scripts/lib/side_effects.py'; Copy = 'plugins/revit/skills/am-model-health/scripts/lib/side_effects.py' },
    @{ Source = 'plugins/revit/skills/am-param-qa/scripts/param_qa.py'; Copy = 'plugins/revit/skills/am-model-health/scripts/param_qa.py' },
    @{ Source = 'plugins/revit/skills/am-issue-board/scripts/read_mep.py'; Copy = 'plugins/revit/skills/am-safe-change/scripts/read_mep.py' },
    @{ Source = 'plugins/revit/skills/am-issue-board/scripts/issue_board.py'; Copy = 'plugins/revit/skills/am-safe-change/scripts/issue_board.py' },
    # The copy of render-table.ps1 in am-markup-intake reads this page from its own assets folder.
    @{ Source = 'plugins/revit/skills/am-schedule-view/assets/viewer-template.html'; Copy = 'plugins/core/skills/am-markup-intake/assets/viewer-template.html' }
)

# Shared parts (shared/README.md). Key: skill folder. Value: files or folders below shared/. A part
# lands at <skill>/_shared/<same path>, so a relative link between two parts works in the source and
# in the copy. The sync script removes each file below _shared/ that no part explains.
$AmSharedParts = [ordered]@{
    'plugins/revit/skills/am-safe-change'       = @('apps/revit/card.md', 'thinking/scope.md')
    'plugins/revit/skills/am-area-report'       = @('apps/revit/card.md')
    'plugins/rhino/skills/am-rhino-area-report' = @('apps/rhino/card.md')
    'plugins/core/skills/am-markup-intake'      = @('thinking/scope.md')
    'plugins/rhino/skills/am-rhino-setup'       = @('thinking/scope.md')
}

# A junction or a symbolic link. Other reparse points (for example cloud files) are normal items.
function Test-AmSharedLink($Item) {
    # Read LinkType only for a reparse point: for a plain file, 5.1 looks for hard links, which is slow.
    if (-not ($Item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return $false }
    return ('Junction', 'SymbolicLink') -contains $Item.LinkType
}

# True when a folder or file on the way from $Root to $Rel is a link, so that path can leave the repo.
function Test-AmSharedLinkPath([string]$Root, [string]$Rel) {
    # GetAttributes is much faster than Get-Item, and each listed copy goes through here.
    $path = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Root)
    foreach ($seg in $Rel.Split('/')) {
        $path = [IO.Path]::Combine($path, $seg)
        try { $attr = [IO.File]::GetAttributes($path) } catch { return $false }
        if (($attr -band [IO.FileAttributes]::ReparsePoint) -and (Test-AmSharedLink (Get-Item -LiteralPath $path -Force))) { return $true }
    }
    return $false
}

# Files and links below $Dir, as $Rel/<path>. A link is listed and never entered. Python caches are
# not listed: a script that runs from _shared/ makes them.
# $Failed: a list that takes @{ Path; Failure } for each folder that cannot be listed. Without it,
# such a folder is an error.
function Get-AmSharedTree([string]$Dir, [string]$Rel, $Failed = $null) {
    try { $items = @(Get-ChildItem -LiteralPath $Dir -Force -ErrorAction Stop) }
    catch {
        if ($null -eq $Failed) { throw }
        $Failed.Add(@{ Path = $Rel; Failure = $_ }); return
    }
    foreach ($i in $items) {
        $r = "$Rel/$($i.Name)"
        if (Test-AmSharedLink $i) { $r }
        elseif (-not $i.PSIsContainer) { $r }
        elseif ($i.Name -ne '__pycache__') { Get-AmSharedTree $i.FullName $r $Failed }
    }
}

# True when each segment of $Rel is on disk with the same case, as on the file system of CI.
function Test-AmSharedExactPath([string]$Root, [string]$Rel) {
    $path = $Root
    foreach ($seg in $Rel.Split('/')) {
        $names = @(Get-ChildItem -LiteralPath $path -Force -ErrorAction SilentlyContinue | ForEach-Object { $_.Name })
        if ($names -cnotcontains $seg) { return $false }
        $path = Join-Path $path $seg
    }
    return $true
}

# Throw when a name has a character that is not ASCII: Windows PowerShell 5.1 reads this file without
# a BOM as other letters, and the sync then removes the old copies.
function Assert-AmSharedAscii([string]$List, [string[]]$Names) {
    foreach ($n in $Names) {
        if ($n -match '[^\x00-\x7F]') { throw "scripts/lib/shared-files.ps1 : bad entry in `$$List : '$n' is not ASCII" }
    }
}

# Throw unless both paths of a file entry are repo-relative with / between names. The sync owns
# _shared/, so a file entry cannot write there.
function Assert-AmSharedFile([string]$Source, [string]$Copy) {
    Assert-AmSharedAscii 'AmSharedFiles' $Source, $Copy
    foreach ($p in $Source, $Copy) {
        if ($p -notmatch '^[^/\\:]+(/[^/\\:]+)*$' -or $p -match '(^|/)\.\.?(/|$)') {
            throw "scripts/lib/shared-files.ps1 : bad entry in `$AmSharedFiles : '$p' must be a path from the repository root with / between names, and no '.' or '..'"
        }
    }
    if ($Copy -match '/_shared[. ]*(/|$)') { throw "scripts/lib/shared-files.ps1 : bad entry in `$AmSharedFiles : '$Copy' is below _shared/, which only `$AmSharedParts writes" }
}

# Throw unless the entry has the one permitted spelling and the skill folder exists. A different
# spelling would write outside _shared/, or remove a copy that the same run wrote.
function Assert-AmSharedEntry([string]$Root, [string]$Skill, [string]$Part) {
    $where = "scripts/lib/shared-files.ps1 : bad entry in `$AmSharedParts"
    $dots = '(^|/)\.\.?(/|$)'
    Assert-AmSharedAscii 'AmSharedParts' $Skill, $Part
    if ($Skill -cnotmatch '^plugins/[^/\\]+/skills/[^/\\]+$' -or $Skill -match $dots -or
        -not (Test-AmSharedExactPath $Root $Skill) -or -not (Test-Path -LiteralPath (Join-Path $Root $Skill) -PathType Container)) {
        throw "$where : skill '$Skill' must be an existing folder, written as plugins/<plugin>/skills/<skill>"
    }
    if ($Part -notmatch '^[^/\\]+(/[^/\\]+)*$' -or $Part -match $dots) {
        throw "$where : part '$Part' of '$Skill' must be a path below shared/ with / between names, and no '.' or '..'"
    }
}

# One @{ Source; Copy; Missing } for each file of each part. A part that is missing or has no files
# stays as one entry with Missing set. All entries are checked before the first one is returned.
function Get-AmSharedPartFiles([string]$Root) {
    foreach ($f in @($AmSharedFiles)) { Assert-AmSharedFile $f.Source $f.Copy }
    foreach ($skill in $AmSharedParts.Keys) {
        foreach ($part in @($AmSharedParts[$skill])) { Assert-AmSharedEntry $Root $skill $part }
    }
    foreach ($skill in $AmSharedParts.Keys) {
        foreach ($part in @($AmSharedParts[$skill])) {
            $source = "shared/$part"
            $full = Join-Path $Root $source
            $files = @()
            $exact = Test-AmSharedExactPath $Root $source
            if ($exact -and (Test-Path -LiteralPath $full -PathType Container) -and -not (Test-AmSharedLinkPath $Root $source)) {
                $files = @(Get-AmSharedTree $full $source)
            }
            $missing = $false
            if ($files.Count -eq 0) {
                $files = @($source)
                $missing = -not ($exact -and (Test-Path -LiteralPath $full -PathType Leaf))
            }
            foreach ($f in $files) { @{ Source = $f; Copy = "$skill/_shared/$($f.Substring('shared/'.Length))"; Missing = $missing } }
        }
    }
}

# The _shared folders of the skills, repo-relative. A folder that is reached through a link is not
# listed. -LiteralPath: [ ] in the path of the repo is part of the name, not a wildcard.
function Get-AmSharedFolders([string]$Root, $Failed = $null) {
    foreach ($plugin in @(Get-ChildItem -LiteralPath (Join-Path $Root 'plugins') -Directory -Force)) {
        $skills = Join-Path $plugin.FullName 'skills'
        if (-not (Test-Path -LiteralPath $skills -PathType Container)) { continue }
        try { $items = @(Get-ChildItem -LiteralPath $skills -Directory -Force -ErrorAction Stop) }
        catch {
            if ($null -eq $Failed) { throw }
            $Failed.Add(@{ Path = "plugins/$($plugin.Name)/skills"; Failure = $_ }); continue
        }
        foreach ($skill in $items) {
            $rel = "plugins/$($plugin.Name)/skills/$($skill.Name)/_shared"
            if (-not (Test-Path -LiteralPath (Join-Path $Root $rel) -PathType Container)) { continue }
            if (-not (Test-AmSharedLinkPath $Root $rel)) { $rel }
        }
    }
}

# Repo-relative paths below plugins/*/skills/*/_shared that no part explains. A link is never
# explained.
function Get-AmSharedOrphans([string]$Root, $Failed = $null) {
    # Case matters for a listed file, as on the file system of CI.
    $known = New-Object 'System.Collections.Generic.HashSet[string]' -ArgumentList ([StringComparer]::Ordinal)
    $missing = @()
    foreach ($f in @(Get-AmSharedPartFiles $Root)) {
        if ($f.Missing) { $missing += $f.Copy }   # keep the old copies of a missing part
        else { [void]$known.Add($f.Copy) }
    }
    foreach ($rel in @(Get-AmSharedFolders $Root $Failed)) {
        foreach ($path in @(Get-AmSharedTree (Join-Path $Root $rel) $rel $Failed)) {
            if (-not (Test-AmSharedLinkPath $Root $path)) {
                if ($known.Contains($path)) { continue }
                # Without case: a part with a case error is missing, and its old copies stay.
                if (@($missing | Where-Object { $path -eq $_ -or $path.StartsWith("$_/", [StringComparison]::OrdinalIgnoreCase) }).Count) { continue }
            }
            $path
        }
    }
}
