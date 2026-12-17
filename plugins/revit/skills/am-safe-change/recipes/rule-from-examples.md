# Recipe: learn a rule from the user's example edits, confirm it, then apply it to the rest

Use this recipe when the user changes a few elements by hand "as examples" and asks you to do the rest. For example: "I changed two of the cabinets, make the others the same." It comes from issue #431.

The examples are evidence, not a rule. Users edit examples quickly. One example can also hold an accidental change, for example a cabinet that moved when the user only meant to change its height. Never copy the examples blindly.

## Steps

1. **Read the current state.** Run the read query for all elements of the group, not only the examples. Read the values that matter (parameters, location, drawn extent in the view for 2D items). Save it to the work folder.
2. **Find the examples.** Compare the read with the last verified read of the same elements (the `reread.json` of an earlier change, or a baseline snapshot). The elements that changed are the examples. If you have no earlier read, ask the user which elements are the examples. Do not guess from the values.
3. **Write the rule.** Describe the examples in one sentence each, with the values before and after. Then write one rule that covers them, for example: "toe kick 3 in, door height 15 in, appliance bottom on the cabinet top".
4. **Show where the examples disagree.** Compare each example with the rule. List every value that does not fit, for example "example B also moved its bottom up 0.47 in". Also list the other elements that the rule changes in a direction the user may not expect, for example "these 5 elements go up 1/16 in, not down".
5. **Ask once.** Use AskUserQuestion. Give the rule as the recommended option, and one realistic alternative (for example "only the elements that differ by more than X"). Say back the chosen rule in one sentence.
6. **Apply it with the 8 steps.** Build the preview for the whole group. Include the examples when the rule changes them too (for example to undo the accidental move). Then dry run, real run with Keep/Discard, and verify.
7. **Save the rule.** In step 8 of the skill, offer to save the confirmed rule with `decisions.py add` (scope `project`, unless the user says `office`). Put the examples in `--evidence`.

## Rules

- A rule comes from the user's confirmation, not from the examples alone.
- Report each example that does not fit the rule. Do not hide it in the preview.
- When the examples disagree and the user does not choose, stop. Do not average the examples.
