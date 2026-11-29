---
name: paseo-codex-waiting
description: "Waiting for a Paseo Codex agent: stale or early \"finished\" notifications, and how to wait reliably."
metadata:
  node_type: memory
  type: reference
  originSessionId: e7032fd3-3877-42fe-9c7d-1617373fff39
  modified: 2026-11-29T20:47:40.322Z
---

Observed with a Codex agent driven by `/goal` prompts in plan 010 (2026-11-29).

- The "finished" notification often repeats the previous turn's report while the agent already works on the next prompt.
  Judge by `get_agent_status` / `paseo ls` and the working tree, not by the report text.
- `paseo wait <id>` returns at once if it starts before a queued prompt has begun.
  Run `sleep 40 && paseo wait <id> --timeout 7100` as a background command after `send_agent_prompt`.
- A Codex usage limit ends the turn with the reset time in the error.
  Wait until then and prompt the same agent to continue, its changes stay in the working tree.

Related: [[gait-tui-maintenance]]
