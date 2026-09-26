# Checkpoint Loop

Read this example only when the caller explicitly selects `loop_mode: checkpoint-loop`.

After one accepted batch, preserve controller state and emit a handoff with `closeout_status: handoff`, the current and
pending batch lists, remaining budget, validation evidence, and `resume_prompt`. Do not label the topic complete.

A worker health response uses this shape:

```text
Checkpoint status:
- current_phase: validating owned scope
- changed_files: [path]
- last_validation: command and result
- next_action: finish validation and return closeout
- can_continue: true
- estimated_remaining_minutes: 5
- eta_confidence: medium
- risks_or_blockers: []
```

Continue the same worker after `can_continue: true`. Use handoff only because checkpoint mode was explicit or a real
budget/blocker condition prevents safe continuation.
