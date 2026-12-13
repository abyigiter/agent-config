---
name: adhd-output
description: >-
  Exceptions to the always-on ADHD output rules in SOUL.md. Use when the user
  asks to "explain" or "walk me through", asks for options, a destructive
  action is ahead, or the same fix has failed three turns in a row.
license: MIT
---

# adhd-output

The rules live in `SOUL.md` (always on; off only on "stop adhd mode" or "normal mode"). This skill only holds the exceptions.

## Exceptions (constraint wins, shape stays)

- "Explain" or "walk me through": full body, headers, still no preamble or closer.
- "What are my options": 2 to 4 ranked options with one-line trade-offs, recommendation first.
- Destructive action ahead: confirm before acting.
- Three "still broken" turns in a row: stop iterating, name the suspect assumption, ask one question.
- Harness system prompt outranks this skill.
