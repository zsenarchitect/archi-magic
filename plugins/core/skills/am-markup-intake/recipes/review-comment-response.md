# Recipe: answer a written review comment

Example request: "I got this review comment (RFI style) on a floor finish plan. I do not understand it. How do I change my drawings?"

A review comment is reviewer input. It can be text, a screenshot or a photo. This recipe turns it into claims, checks them, finds who owns the answer, and splits the changes by where they live. It changes nothing by itself. Every model change goes to `am-safe-change`.

An RFI is a Request For Information. If the user asks what it means, say so in one sentence first.

Files (paths relative to the am-markup-intake skill folder):

| Step | File | Where it runs |
|---|---|---|
| All | `scripts/review_comment.py` | Terminal, CPython 3. It reads and writes one JSON record. |
| 2 Check claims | `scripts/read_model_index.py` | Revit, `run_query` only (read only) |
| 5 Take back | `delete_approval.py` in the `am-safe-change` skill (archi-magic-revit) | Terminal, CPython 3 |

## Rules

- Answer in the language of the user. If the user asks for another language, use it. Keep ids, sheet numbers and assembly codes as written.
- Read before you act. Use only read-only searches in steps 1 to 3. Never use `run_modify` before step 4.
- Keep each search small. Search one category, one sheet or one view at a time. A text search over every view of a large model ran for 600 seconds and timed out (issue #259). Read "Slow scans" and "Named slow patterns and their fast forms" in the `am-revit-api-docs` skill (archi-magic-revit) first. Set `timeout_s`.
- Never edit a synced table, a linked source or a PDF. Give the text for its owner.
- Never guess a word of the comment. If a word is not clear, ask the user.
- The user can send the comment as an image. The image goes to the AI provider. Follow the data warning in step 2 of the skill.

## Step 1: restate the comment

1. Start a record in a private work folder:
   `python "<skill dir>\scripts\review_comment.py" new "<work>\review.json" --comment "<verbatim text>"`
2. Copy the comment word for word.
3. Write the **claims**. A claim is a fact that the reviewer states or assumes. Example: "Assembly F-1 is shown on sheet A-101."
4. Write the **requested changes**. A requested change is an action that the reviewer asks for. Example: "Show the extent of F-1 on the plan."
5. Give each claim an id `C1`, `C2`. Give each change an id `R1`, `R2`. Link each change to its claims.
6. Show both lists to the user in the language of the user. Ask the user to correct them. Do not continue before the user agrees.

## Step 2: check each claim

1. Look for each claim in the model and in the documents. Use read-only queries. Use the documents that the user names: specifications, details, index sheets, schedules.
2. For each claim, set `verdict` to `agrees`, `disagrees` or `unchecked`.
3. For each claim that disagrees, write `evidence`: the document, the sheet or view, and the text that disagrees.
4. Say which documents disagree with each other. Use a short table: claim, source A, source B.
5. Do not change the model in this step.

## Step 3: ask who owns the answer

Many comments are decisions for a colleague or a consultant. The architect cannot decide them alone.

1. Name the owner of each change: the user, a colleague, the consultant, or the reviewer.
2. Ask with AskUserQuestion, before the first model change: **Send the question to the owner first (Recommended)** / **I own it, continue** / **Stop**.
3. For the first option, write a ready message to the owner. Keep it short. State the comment, the claims that disagree with the evidence, and the one question that the owner must answer. Give the message as text. Do not send it.
4. Write the owner in the record (`owner`). Set `owner_confirmed` to `true` only when the user says that the owner agreed or that the user owns the answer.
5. If the owner has not answered, stop here. Give the user the message and the record.

## Step 4: sort the changes

Set `kind` for each change in the record:

| `kind` | Where the change lives | What you do |
|---|---|---|
| `model` | The open Revit model | Hand it to `am-safe-change`. See "Hand off" below. |
| `synced-source` | A synced or linked source: a keynote file, an Excel table that Revit reads, a linked model | Do not edit it. Write the text for its owner in `text_for_owner`. |
| `pdf-image` | A PDF or an image, for example an index sheet that is a picture of a PDF | Do not edit it. Write the text for its owner in `text_for_owner`. |
| `decision-for-others` | A choice for a colleague, a consultant or the reviewer | Write the question in `text_for_owner`. |

Then run `python "<skill dir>\scripts\review_comment.py" check "<work>\review.json"`. The command says which model changes are blocked and which changes are text only. Fix every `PROBLEM` line. Give the user the text for each text-only change.

## Hand off

1. Hand a `model` change to `am-safe-change` only when `check` says `ready for am-safe-change`.
2. Hand over one change at a time. Use the preview, the dry run and the Revit Keep/Discard of `am-safe-change`.
3. After each Keep, read the ids of the new elements from the run record. Use `get_run` with the run id when the answer was cut short. Record them:
   `python "<skill dir>\scripts\review_comment.py" record-ids "<work>\review.json" --change R1 --ids <id> <id> --run-id <run id>`
4. Tell the user how to take each change back (step 5).

## Step 5: take a change back

The user can ask to take a change back. A delete is a model change. It uses the same gate as every other change.

1. Run `python "<skill dir>\scripts\review_comment.py" takeback "<work>\review.json" --change R1`. It prints the recorded ids and run ids. Do not search the model for the elements again.
2. Read these ids in the model. Stop if one is missing or changed. Tell the user.
3. Give the ids to `am-safe-change` as the `deletions` list of one preview. Include the dependent elements and annotation that `am-safe-change` asks for.
4. Run `delete_approval.py` as step 5 of `am-safe-change` says. Use `--run-id` when the installed version has it (PR #392). Otherwise use `get_run` to read the run. The user approves the full Delete list once. This is one approval for the whole take back.
5. Do the dry run, the real run and the Keep/Discard as `am-safe-change` says.

## Worked example

The user sends this comment, as a screenshot, on a floor finish plan of Project A: "Sheet A-101 shows assembly F-1 in the corridor. The spec and detail 3/A-501 show F-2. Clarify, and show the extent."

- Claims: C1 "A-101 shows F-1 in the corridor". C2 "The spec and 3/A-501 show F-2."
- Changes: R1 "Show the extent of F-1 on A-101". R2 "Add F-1 to the finish index on A-001". R3 "Clarify F-1 or F-2".
- Check: C1 agrees. C2 agrees: the spec and detail 3/A-501 say F-2. The documents disagree.
- Owner: R3 is a decision for the design lead. The agent offers a message: "A-101 shows F-1 in the corridor. The spec and detail 3/A-501 show F-2. Which one is right?"
- Sort: R1 is `model`. R2 is `pdf-image`: the index on A-001 is a picture of a PDF. The agent gives the row text to its owner. R3 is `decision-for-others`.
- The design lead answers. The user confirms the owner. `check` says R1 is ready. `am-safe-change` marks the extent. The agent records the new ids with `record-ids`.
- Later the user asks to take R1 back. The agent runs `takeback`, shows the recorded ids as one Delete list, and the user approves it once.
