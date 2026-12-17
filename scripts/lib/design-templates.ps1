# Page templates that must carry the design tokens block (see design/DESIGN-SYSTEM.md).
# Used by scripts/sync-design-tokens.ps1 and scripts/check-skills.ps1. Add new page templates here.
$AmDesignTemplates = @(
    'mods/am-model-viewer/viewer/template.html',
    'plugins/revit/skills/am-schedule-view/assets/viewer-template.html',
    'plugins/core/skills/am-markup-intake/assets/tracker-artifact-template.html',
    'plugins/revit/skills/am-model-health/assets/report.html',
    'plugins/revit/skills/am-safe-change/assets/material-colors-panel.html'
)
