# Check packs: team-authored rules (issue #180)

This page belongs to `am-issue-board`. Read it before you run a check pack.

Teams can define custom quality checks as JSON packs without writing code. Each rule defines a target category, parameter, condition (`not_empty`, `empty`, `equals`, `not_equals`, `contains`, `not_contains`, `greater_than`, `less_than`), severity (`error`, `warning`, `info`), message, and fix hint.

- **Available built-in packs**:
  - `packs/door-data.json`: Fire Rating, Frame Type, Comments.
  - `packs/room-data.json`: Department, Occupancy load.
  - `packs/sheet-data.json`: Sheet Name, Drawn By, Checked By.
- **Run evaluation**:
  `python plugins/revit/skills/am-issue-board/scripts/check_packs.py evaluate --pack door-data.json --data <elements.json>`
- **Hand-off to issue board**:
  Findings convert directly to issue board items via `to_issue_board_findings()`.
