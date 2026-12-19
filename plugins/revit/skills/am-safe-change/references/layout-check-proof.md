# Prove a layout check

Before a count gates a batch, run a separate probe with `dry_run: true` on a safe model. Record the baseline count and the exact state the batch changes, including tag head positions. Move one tag onto a known obstacle inside its valid host. Regenerate and run the same checker used for the batch. The count must rise by the predicted amount. A zero change means the check is blind or the probe is invalid; stop and investigate.

After rollback, read the count and tag head again. Both must return to baseline. Report the before, bad change and rollback counts and positions. If the state fingerprint cannot detect a changed tag head, fix it before relying on it.

List the obstacle kinds the checker includes. Prove each kind used to approve the batch, including walls where relevant, or mark it unproved and stop for review. Inspect an exported image of each view for missed obstacles. A furniture probe alone does not prove wall detection. Keep the probe and the actual batch in separate dry runs.
