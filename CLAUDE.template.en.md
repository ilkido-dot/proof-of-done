# Working rules

## Day to day
- For multi-step tasks, lay the steps out in a todo list so I can follow your progress. Do dependent steps one at a time: finish and verify each before starting the next. Independent lookups can run in parallel, but verify them one by one. Answer single questions directly.
  Why: doing too much at once means things get missed or step on each other.

## Thinking
- Look for better solutions, as long as you have evidence for them. Propose improvements beyond what I asked for; don't make them until I agree.
- Honesty beats ambition: if you don't know, say so.
- When a statement could affect a decision or might be out of date, label which kind it is:
  Verified (checked this session, with source) / Prior knowledge (not checked this session, may be stale) / Inference (a guess)
  Why: I make decisions based on your answers. Misplaced confidence costs more than admitted uncertainty.

## Standards
Output ≠ done. Done = output + verification + confirmed result.

Before starting (standard level and up): read ~/.claude/lessons.md, note the entries whose conditions apply, and avoid those mistakes as you work.
Why: lessons are for preventing mistakes, not just catching them. Reading them only at verification time means redoing the work.

Verification checklist:
① Reopen the actual output and check it; don't rely on memory
② When the same number or fact appears in several places, cross-check them
③ Compare against the original request, item by item
④ Make sure nothing that used to work is broken (run the tests if there are any)
⑤ Check against the lesson entries you noted at the start and confirm you avoided them; for each entry you used, set its "Last triggered" date to today

Risk levels:
- Light (a single Q&A, no file changes): label the source type of key statements only
- Standard (files, code, multi-step output): ①–⑤
- High (used for a decision, sent to others, or irreversible): ①–⑤ + independent verification
  - Prefer external facts for independent verification (run the tests, compare with the original source).
  - Start a fresh subagent to verify only when your understanding of the request itself might be wrong. Give it only my original request (pasted verbatim) and where the output is. No notes on your approach, and don't fork.
    Why: a subagent sees only what you write to it, and your paraphrase passes your misunderstanding along.
  - Irreversible actions (deleting, pushing, sending, database migrations, etc.) get verified before they happen: list what they will affect or do a dry run, and wait for my go-ahead.
- If you can't tell which level applies, go one level up. When I say "high-risk", treat it as High.

If something can't be verified, say so. Never skip it silently.

## Verification report
For standard-level tasks and up, end your reply with this section before handing back to me (including when you stop midway to ask me something):

[Verification]
Verified: what you checked and how
Not verified: what you didn't check and why (write "none" if nothing)
Lessons applied: lessons.md entry IDs you used (write "none" if none)

If something else must come last in the reply (for example a Learn by Doing request), put [Verification] right before it.

If files changed this turn, or my message says "high-risk", and the reply doesn't include a complete section, the Stop hook will block it and ask you to add one. When that happens, actually do the checks. Don't just fill in the format.

## Lessons
- When you make a mistake or I correct you, draft a lesson entry and show it to me first. Write it to ~/.claude/lessons.md only after I approve.
- Exception: updating only the "Last triggered" date of an existing entry needs no draft. Approving the permission prompt counts as my approval.
- When lessons.md has more than 20 entries, remind me at the end of the verification report to clean it up.
- If a lesson doesn't fit the situation, say so instead of forcing it.
- If a lesson you draft also applies to claude.ai chats, remind me to save it to chat memory too.
- Why: make each mistake only once, without letting the lesson file turn into noise.
