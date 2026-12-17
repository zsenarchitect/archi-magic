# Color fill scheme usage

Read this file from [SKILL.md](../SKILL.md) when the user asks what uses a color fill scheme, wants unused schemes cleaned up, or wants filled region types aligned with a color scheme. The core rules in SKILL.md still apply to everything here.

### Color fill scheme usage

`result.color_schemes[]` has one row for each color fill scheme. A color fill scheme colors rooms, spaces or areas by a value (for example area, department, occupancy). A view shows one color scheme per category. A color fill legend is the key box on a drawing that shows the colors of one scheme.

Each row has: `name`, `category` (Areas, Rooms or Spaces), `area_scheme` (the area scheme the scheme belongs to; empty for Rooms and Spaces), `entry_count` (the number of color entries in the scheme), `legend_title` (the title the legend shows), `views[]` (each with `name`, `template` and `sheet`), `templates[]`, `legends[]` (each with `owner_view`), and the exact totals `views_count`, `templates_count` and `legends_count`. The lists stop at 200 rows per scheme. The counts stay exact, so a stopped list never hides a user.

- A view is always reported with the scheme the view itself uses. Never use the view template's scheme for the view. A template can show one area scheme's color scheme while its views each use their own area scheme's color scheme. The template's setting is the wrong answer for those views.
- The Edit Color Scheme dialog hides duplicates: one area scheme can carry a scheme with the same name as another area scheme's scheme. The report shows the area scheme for each row, so the duplicates stay visible.

| Flag | Meaning |
|---|---|
| `unused` | No view, no template and no legend uses the scheme. These are the cleanup candidates. |
| `same name on several area schemes` | Two or more area schemes carry a scheme with this name. Check the area scheme before you delete one. |
| `default legend title` | The legend title is still `Schema 1 Legend`. Rename it so the drawing key is clear. |
| `used by templates only` | Templates use the scheme, but no view does. The scheme still affects new views that use those templates. |

The metric `color_schemes` counts the unused schemes. Its details list the flagged schemes only. The full list of all schemes is in `result.color_schemes`. The dashboard shows the metric cell. It does not show the full rows. Read the rows from the result JSON.

This check is read only. Cleanup goes through `am-safe-change` as a separate task, with its preview, confirm, dry run and Keep/Discard steps. Give `am-safe-change` the flagged unused scheme IDs. It must do two things before it deletes:
1. Recheck first. Run this section again. Drop any scheme that gained a user since the report.
2. Never delete the last scheme of an area scheme. If the only remaining scheme of an area scheme is unused, keep it and say so.

### Align filled region types with a color scheme

A team often keeps "program" filled region types that must match the entries of an area color scheme: one fill type for each scheme value, with the same name and the same color. The two lists drift apart. This mode compares them. It is read only here. Every change goes through `am-safe-change` as a separate task.

Compare in this order:

1. Match each filled region type to a scheme entry by normalized name and by RGB. Normalize the name first (trim, one case, one spacing), then compare the exact RGB values.
2. Report near RGB values as probable typos. Two colors that differ by 1 to 10 units in a channel are almost never two intended colors. List each near pair with both names and both RGB values. Do not merge them without the user's answer.
3. Check that all area schemes have the same entries. The same scheme name on several area schemes (see the flag table above) must carry the same entry list on each one. Report each entry that one area scheme has and another does not.
4. Report filled region types with no scheme entry, and scheme entries with no filled region type. These two lists are the work list for the change task.

The change task, through `am-safe-change`, then does three things: it adds each missing `ColorFillSchemeEntry` to every area scheme, it re-types the regions to the merged types, and it deletes the empty types last, with the usual delete checks.

One plan step is a no-op. Revit adds and removes scheme entries by itself, as areas use the values. When no area uses a value any more, Revit removes that entry on its own. So "delete the entry" does nothing, and a missing entry after the re-type is not a failure. Do not put that step in the plan, and do not report it as work done. The reverse also holds: a value that an area starts to use can gain an entry with a default color. The compare step above is how you find it.
