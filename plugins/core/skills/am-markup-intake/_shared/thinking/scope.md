# The scope of a change: this place only, a group, or every place

Read this page before you change something that is used in more than one place. A change to a shared element reaches every use of it. A markup often shows one place only.

## Two sets

- **Asked**: the places that the request names.
- **Reached**: the places that the change touches.

Count the two sets before you change anything. The reached set must be equal to the asked set.

If the element has one use, there is no scope question. Make the change, and report that it was the only use.

## Scope words

| Words in the markup | Scope | Asked set |
|---|---|---|
| "typ.", "typical", "all doors", "every window", "each bay", "throughout", "U.N.O.", "unless noted otherwise" | `every` | Every place |
| "typ. at level 3", "all bays on the north side" | `group` | The places within that limit |
| "TYP OF 4", "typical of 6" | `group` | That number of places |
| "except 105", "all but 105", "typ., not at level 3" | `group` | The places that remain |
| "every other bay" | `group` | Each second place. Ask where to start if the markup does not show it. |
| "this bay only", "here only", "at this location", "not typ." | `one` | The marked place |
| "level 3 only", "only level 3", "only the north side", "only at grid 3" | `one` | The named place |

- A named place can hold many uses, for example "level 3 only". Count the uses in that place. All of them are the asked set.
- If your count does not agree with the number in the words, ask.
- If you cannot tell which places the words mean, ask.
- "Each other" is not a scope word.

## Other signs

| The markup shows | Scope |
|---|---|
| The comment is on a typical detail, a typical bay or a typical floor | Every place |
| It says "this" or "here", or it names one room, grid or door | This place only |
| A reason that is true at this place only, for example a column, a corner or an entrance | This place only |
| The same comment on some uses, but not on all of them | Not clear. Ask. |
| One cloud on a shared element with more than one use | Not clear. Ask. |
| Two markups give different scopes for the same place | Not clear. Ask. |

The words in the markup are stronger than the position of the cloud. The answer of the user is stronger than both.

## Ask or do not ask

- **The scope is clear:** do not ask. In the preview, write the scope, the words that show it, and the two counts.
- **The scope is not clear:** ask with AskUserQuestion before you change anything. Give the count: "The marked element is used in <count> places. Where does this change apply?" Options: **This place only (Recommended)** / **All <count> places** / **A group of places**.
- Never choose a scope in silence.

## Exceptions

Some places can be different on purpose: the places that are noted otherwise ("U.N.O."), and unique copies that someone made before. List them. Do not change them unless the user says yes. Take them out of the asked set, and say so in the preview.
