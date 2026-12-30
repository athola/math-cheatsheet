---
maturity: growing
type: lessons
updated: 2026-12-30
---

# Lessons Learned

Insights, failed approaches, rework, and blockers, captured blamelessly
so the team replicates what worked and avoids what did not.

## Active index

| ID | Status | Title | Date |
|----|--------|-------|------|
| LL-001 | actioned | A green check may not be checking anything | 2026-12-30 |

## Lessons

## LL-001: A green check may not be checking anything

- Status: actioned
- Date: 2026-12-30
- Phase: review
- Category: testing
- Owner: -
- Links: PR #66; commits ef6f5f0, 1aea3c2, ef9bc0b, ace9258
<!-- key: 63bb8c119493 -->

### What happened

While reviewing PR #66 we found several checks that passed without testing anything:

- The pre-commit test hooks piped `pytest` into `tail`, so they passed whatever the tests did.
- The Lean tests skipped themselves in CI, because no job installed Lean.
- The Rust binding tests ran in no job at all.
- The attribution hook was never installed, and it read the previous commit instead of the new one.
- `formal_validation` called a claim verified when a file contained matching words.
- Later, the `anthropic` 2 update made six error-handling tests skip, because the SDK had changed its HTTP client.

### What went well / where we got lucky

Breaking the code on purpose showed which tests were real. Running the same tests on unmodified code as a control also exposed a fault in the experiment itself: its copies lacked `equations.txt`, so they failed for the wrong reason.

### What did not work

Relying on the green result alone. Skips are listed in the test summary, but they do not turn it red, and a test that no job runs is not listed at all.

### Root cause

Each check had a quiet way out: a pipe that hid the exit code, a skip when a tool was missing, or a job that was never set up. None of them had ever been seen to fail.

### Recommendation / action item

- Make a new check fail once, on purpose, before relying on it.
- In CI, treat a missing tool as a failure, not a skip.
- Use `pipefail` when a check is piped.
- Compare the number of skipped tests before and after a dependency update.

The cases above are fixed in the linked commits.

## Archive

Superseded or deprecated entries sink here; nothing is deleted (git keeps history).

<!-- ENTRY TEMPLATE: copy a block into the Lessons section above the Archive
heading, assign the next LL-NNN id, and fill it in. The journal_append helper
does this automatically; this block is the fallback for hand-editing.

## LL-NNN: <short lesson title>

- Status: open
- Date: YYYY-MM-DD
- Phase: execute | review
- Category: process | technology | requirements | testing | communication
- Owner: <who carries the follow-up>
- Links: <PR/commit/issue>, <related TR-NNN>

### What happened

<blameless, factual: the situation/activity>

### What went well / where we got lucky

<successes worth replicating>

### What did not work

<the gap or failure>

### Root cause

<5 Whys / contributing factors>

### Recommendation / action item

- Action: <specific change>. Owner: <name>. Due: <date>. Status: <...>
-->
