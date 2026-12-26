# The scope of a change: this place only, a group, or every place

Read this page before you change something that is used in more than one place. A change to a shared element reaches every use of it. A markup often shows one place only.

This page decides the scope only. The preview and the approval of the skill stay the same.

## Two sets

- **Asked**: the places that the request names.
- **Reached**: the places that the change touches.

Count the two sets with a read-only query before you change anything. The reached set must be equal to the asked set. If the reached set is larger, do not change the shared element. First separate the asked places from the others. The skill for the application says how. If it does not say how, ask the user how to separate them. Do not ask about the scope again.

If the element has one use, there is no scope question. Continue, and report that it was the only use.

## Scope words

Look for these words first.

| Words in the markup | Scope | Asked set |
|---|---|---|
| "typ.", "typical", "all doors", "every window", "each bay", "throughout", "U.N.O.", "unless noted otherwise" | `every` | Every place |
| "typ. at level 3", "all bays on the north side" | `group` | The places within that limit |
| "TYP OF 4", "typical of 6" | `group` | That number of places |
| "except 105", "all but 105", "typ., not at level 3" | `group` | The places that remain |
| "every other bay" | `group` | Each second place, in the two directions from the marked place. If no place is marked, ask where to start. |
| "this bay only", "here only", "at this location", "not typ." | `one` | The marked place |
| "level 3 only", "only level 3", "only the north side", "only at grid 3" | `one` | The named place |

- The scope `one` means one marked or named place. It does not mean one use. "Level 3 only" can hold 12 uses, and all 12 are the asked set.
- If the words give a number, count the places that the words can mean. If the two numbers do not agree, ask which places: "The markup says 4 places, but I count 9. Which 4 places do you mean?" If the numbers agree only through a property that the markup does not name, for example a fire rating, ask if these are the places.
- "Typical" gives a scope only when it tells where the change applies. In "match the typical detail" it is the name of a drawing, and it gives no scope.
- On a typical drawing, "typ." means each place that the drawing stands for.
- Words that only point to an object give no scope, for example "this" in "make this wider", or "each other" in "align the two doors with each other".
- If you cannot tell which places the words mean, ask.

## Signs when the markup has no scope word

Use the first row that fits.

| The markup shows | Asked set |
|---|---|
| The same comment on some uses, but not on all of them | Not clear. Ask. |
| The comment is on a typical detail, a typical bay or a typical floor | The marked place, at each location that the typical drawing stands for. Read its title: on "Typical floor, levels 4 to 12", one marked door is 9 places. If the words name one level, room, grid or door, use that place only. |
| It says "here" or "this door", or it names one room, grid or door | This place only |
| A reason that is true at this place only, for example a column, a corner or an entrance | This place only |
| One cloud on a shared element with more than one use, and no other sign in this table | Not clear. Ask. |

The words in the markup are stronger than the position of the cloud. The answer of the user is stronger than both.

If two markups give different scopes for the same place, ask. Show the words of both.

## Ask or do not ask

- **The scope is clear:** do not ask about the scope. In the preview, write the scope, the words or the sign that shows it, and the two counts. For a group, also name the places, for example "bays 2, 4, 6, 8 and 10".
- **The scope is not clear:** ask with AskUserQuestion before you change anything. Give the count: "The marked element is used in <count> places. Where does this change apply?" Options: **This place only (Recommended)** / **All <count> places** / **A group of places**.
- If the comment is on more than one place, the first option is **The <count> marked places only (Recommended)**.
- Never choose a scope in silence.

## Exceptions

Some places can be different on purpose. List them in the preview, and take them out of the asked set.

- A place that is noted otherwise, for example "existing to remain": do not change it unless the user says yes.
- A unique copy that someone made before: ask if it gets the change too.
