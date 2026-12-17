# Recipe: what did a colleague delete since my last sync?

In a workshared model, a sync can remove elements that a colleague deleted. Revit does not list them. The user asks: "What did a colleague delete since my last sync?" This recipe gives two ways to answer. It is an opt-in report, not a default. It changes nothing in the model.

## Option A: an installed guard (DocumentChanged)

A pyRevit extension can watch deletions as they happen. One user built this as the second part of a delete guard, and tested it in Revit.

- The extension subscribes to `DocumentChanged` in its `startup.py`. Each event gives the deleted element ids of that change.
- It writes a deletion report after Synchronize, after Open, and after Reload Latest. Those are the three moments when a colleague's deletions can arrive in the local model.
- Tag each deletion with the operation that caused it. This tag is the point of the patch in the field report. The elements that the sync itself removes must not be counted as the user's own deletions. They are also not, by themselves, proof of a colleague's delete: a sync removes dependent elements too. Report three groups apart: the user's own deletions before the sync, the deletions that arrived with the sync, and the dependent elements that the sync removed with them. Never merge the three groups into one list.
- A deleted id has no name any more. If the report must name the element, the extension must save the name and category of each element before it can be deleted, for example at the last sync. Without that snapshot, report ids and categories only, and say so.

Not verified beyond that one user-tested extension. The exact patch that separates the three groups is not in this repository. Test the grouping on a copy of a workshared model before a team relies on the report.

## Option B: no install (compare ids before and after the sync)

No extension is needed for a scoped answer. Save the ids before the sync, then compare after it.

1. Before the sync, run a read-only query. Save the id, name and category of each element in the categories the user cares about (for example ceilings and floors). Keep the list in a file outside the model.
2. The user syncs. Do not sync for the user.
3. After the sync, run the same query again. Compare the two id lists.
4. An id that was present before and is absent after was deleted since the first list. Report it with the name and category from the first list. A new id is an addition, not a deletion. Report additions only if the user asks.

Limits of this option:

- It covers only the categories in the first list. A deletion outside that scope is invisible. Say which categories the list covered.
- It cannot say who deleted the element, or when. It also cannot separate a colleague's delete from the user's own delete in the same window. Take the first list as late as you can, and ask the user to sync at once after it.
- It needs the first list before the sync. After the sync, the deleted ids are gone and cannot be rebuilt from the model.

## Which option

- One question, one sync, a known scope: use option B. It needs no install and no code in Revit.
- A standing report after every sync: use option A, with the three-group rule above. Offer it; do not install it as a default.
