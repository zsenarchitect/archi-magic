# Check an engineer question with three AI reviewers

An optional step for step 9 of [option-test.md](option-test.md) (issue #699). It finds weak assumptions in a plan or a message **before** the real engineer reads it. It does not replace the engineer.

It starts three agents, so it uses more of the user's plan. Ask the user first. Recommend it only when the user cannot judge the engineering part.

## Steps

1. Write one **fact sheet**: sizes, positions, what must stay, what is not known. Remove project, client and office names.
   Leave out your opinion, the decision of the architect and the answer that you expect. Ask neutral questions: "What would you expect the architect to do?", not "The architect wants to do X. Is that right?"
2. Start three agents at the same time. Give each one another role in the same discipline: the designer, the reviewer who checks drawings against the code, and the person who installs and operates the system.
3. Give all three the same fact sheet, code extracts and questions. They do not see each other's answers.
4. Compare the answers in one table: question, what all say, difference, condition.
5. Report three lists: points where all agree, points that depend on missing data, and points that nobody had asked about.
6. Improve the message to the real engineer. Keep each value at "not confirmed" until the engineer answers.

## Prompt template

> You are a senior `<discipline>` engineer. Your role is `<designer / code reviewer / site and operation>`. Read only `<fact sheet>` and `<code extracts>`. You may search the web for codes and practice, but put no detail of this case in a query. Answer each question with YES, NO or DEPENDS first. Then give at most 4 sentences of reasons. Give the clause, and say if its wording is mandatory or advisory. Separate what a source says from your own judgement. Say what you are not sure of. Do not write files. Questions: `<list>`. End with your confidence in percent for `<the two key questions>`.

## Say this in the report

- "These are AI opinions, not an engineer's answer."
- "Three agents of one model can have the same blind spot. Agreement is not proof."

End with the message to the real engineer, never with an approval.

Used once, on a study case. No engineer has confirmed the answers yet.
