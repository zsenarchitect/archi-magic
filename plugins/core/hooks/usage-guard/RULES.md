# archi-magic usage guard: rules

This file is the single source of the usage guard rules. Hooks and adapters point here. Do not copy this text.

## What the guard does

- The guard helps you stop before the plan usage runs out in the middle of a task.
- It is a soft guard. It gives a short nudge and asks for a usage check. It never blocks a tool.
- It never reads a token or a credential file. A usage reading comes from you (the usage tool of the provider) or from the status line.

## Limits and checks

- Wrap up at 85% of the 5-hour limit, or at 90% of the weekly limit.
- Weekly means the highest weekly window (all models, or one model).
- Check usage before you start a subagent or a sub-session. During long work, check about every 10 minutes.
- Record each reading with `usage-guard.ps1 -Record -FiveHour <percent> -FiveHourResetsAt <iso> -Weekly <percent> -WeeklyResetsAt <iso> -Overage <percent> -Source <tool>`. Leave out a reset time that the tool does not give.
- A reset time is an ISO 8601 text or a Unix time in seconds. A time with no Z and no offset is UTC.
- Plan status `not_applicable` (API key, Bedrock, Vertex, gateway): the guard does nothing. Record it with `-PlanStatus not_applicable`.
- Plan status `unavailable`: record it with `-PlanStatus unavailable`. Do not wrap up. Check again at the next check.

## Wrap-up steps

Do these steps when the result of `-Record` says WRAPUP:

1. Start no new subagent and no new sub-session.
2. Tell each running worker to stop at a safe point. Use the message tool of the provider. Do not kill a worker while it writes.
3. Write a handoff note: what is done, what is left, the next step, and the open approvals.
4. Tell the user the percent used, the reset time, and what is paused.
5. Schedule the resume with the method that the result of `-Record` names.

## Resume steps

1. Read usage again and record it. Continue only when both limits are below the thresholds.
2. Continue only work that the user already approved.
3. Leave each pending approval to the user. Examples: Keep/Discard in Revit, a post, a push, a merge, a message to another person.
4. If a limit is still over, do no work. Tell the user the new reset time. Schedule the resume again.

## Paid extra usage (overage)

- Paid extra usage (usage credits, extra usage, overage billing) needs a yes from the user in chat.
- Before work goes on past a limit, ask in chat. Say the amount spent and the monthly limit.
- After a yes, run `usage-guard.ps1 -ApproveOverage`. One yes is valid for the current limit window only. After the window resets, ask again.
- Never change the usage-credit settings or the overage settings of the user.

## Adapters

- An adapter is a small data file in `hooks/usage-guard/adapters/`. It tells how to read usage and how to resume on one provider.
- When an adapter has no usage source, say so one time in the session. Then only these rules apply. Do not guess a reading.
- Adapters: `claude-desktop`, `claude-cli`, `codex`, `cursor`, `antigravity`. In Codex, Cursor or Antigravity, add `-Adapter <name>` to each `usage-guard.ps1` command. The name selects the resume text. Claude Code needs no flag.
- Codex: the hook reads the rate-limit numbers in the newest Codex session log. The log gives percent used. The `/status` screen shows percent left. When the hook finds no numbers, ask the user for the `/status` numbers.
- Cursor: no tool, no file and no hook give usage. Ask the user for the numbers on the usage page. The resume is a notice to the user.
- Antigravity: only the status line helper in `hooks/usage-guard/adapters/` gives usage. Without it, say once that there is no reading.
