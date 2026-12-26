# RFC 004: Skills by architect job, with app pages inside

- **Status**: Proposed
- **Scope of this RFC**: a foundation that helps all skills, and a pilot with two jobs. No mass migration.

## 1. Problem

Architects think about a job first ("check the areas", "change this one only") and about the program second. Today a skill belongs to one program. A second program needs a new skill and a second copy of the method. Safety rules are written again in each writing skill.

## 2. Proposal

One skill for one job. The app pages are inside the skill.

```text
skills/am-<job>/
  SKILL.md              what an architect asks and decides; the gate for changes (generated)
  apps/revit.md         how this job is done in Revit
  apps/rhino.md         how this job is done in Rhino
  scripts/<app>/
  _shared/              checked copies of shared parts
shared/                 one source: gate, app cards, thinking pages, code
```

- A rule has three possible places: the job text (true with no program), the app page (about the program), or the decision store (one project or office decided it).
- A job with no general text stays a recipe with the label "proven in Revit only". Nobody writes filler text.
- Each job has a table: which question each app answers, and how well it was tested.
- An app with no page gets no write and no figure. The agent never changes to another app without telling the user.

## 3. What we tested, and what we did not

- Files outside a skill folder are lost in tools that link one folder for each skill. So shared parts are copied in, and CI checks the copies.
- One plugin in place of three saves about 1% of the always-on text. It is not a reason to merge the plugins.
- A list of skills by job did not route better in a small test (48 prompts, 3 models): 135 of 144 today, 130 of 144 new. On the 31 prompts with the same answer key: 173 of 186 today, 159 of 186 new. False picks when no skill fits: 9 of 30 today, 19 of 30 new. Two reviewers doubted the answer key. So names stay, and no skill is split for routing.
- In a paper merge of the two area skills, at most 11 of 44 rules were in both, the second app changed 44% of the text (target: under 20%), and the merge lost the shared house rules. So each move gets a rule audit, and the pilot measures the ratio again.
- Of three Revit-only skills, one held a general method (accessibility). Two did not (naming, corner guard).
- A shared page on the scope of a change filled a gap in three skills, but it replaced no text.
- **No test shows yet that job skills are better than today's skills with shared parts.** The pilot compares the two.
- Nothing was tested in a live app yet.

## 4. Steps

1. **Foundation, no skill moves.** The area reports say their basis, ask the phase and count each outline once. Shared parts with a sync and a check. App cards for Revit and Rhino. One page on the scope of a change. A check that no path leaves a skill folder.
2. **Pilot on a branch.** `am-safe-change` gets a Rhino page for block content (move or remove parts in one definition). `am-area-report` gets a Rhino page. Users see no change on `main`.
3. **Decision** against a baseline: today's skills plus the shared parts. After a pass, the two skills move to `plugins/core`, and `am-rhino-area-report` goes away.

The pilot stops if a safety rule is lost, if a write happens without a yes, or if a dry run happens where it is forbidden. If only the value tests fail, the foundation stays and the jobs stay one skill for each app.

## 5. Questions for the maintainer

1. Is the foundation (step 1) welcome on `main` before the pilot has a result?
2. Do you want one plugin in the long term, or three plugins with multi-app jobs in core?
3. Is there other planned work on `am-safe-change` in the next weeks that this pilot must wait for?
