# AI conversation evidence

This directory holds curated evidence of how AI assistance (Claude Code) was used while completing
this assessment: the prompts that were given, the AI's replies, and one real example of an AI mistake
that was identified and corrected.

| File | What it contains |
|---|---|
| [01-prompts-and-responses.md](01-prompts-and-responses.md) | All 16 prompts of the session and all 46 visible AI replies, in order, verbatim. |
| [02-python311-test-harness-mistake.md](02-python311-test-harness-mistake.md) | A worked example: an AI-written test that passed on Python 3.14 but failed on Python 3.11 (CI's version), how it was found, the AI's diagnosis and the fix. Includes the original code, the failing output, the fix and the passing output. |

## Where the text comes from

It was copied, by script, from the Claude Code session log of this assessment. Nothing was retyped or
reworded. The `[L123]` markers give the line of that log each piece came from. The log is on the
developer's machine and is not part of this repository.

## What was removed or changed (and nothing else)

- **Redacted:** the user's name and e-mail address, the user name in local file paths, local
  machine and temporary-directory paths (replaced by `<repo>`, `<user-home>`, `<scratchpad>`, `~`
  and similar), and the session identifier.
- **Left out:** the AI's internal reasoning blocks, tool-call plumbing, account identifiers, and the
  editor's automatic "the user opened file X" notices. None of these is a prompt or an AI reply.
- **Wrapper tags:** pasted prompts were wrapped by the tool in `<pasted_content id="…">` tags; the
  numeric id was dropped and the text inside is unchanged.
- **Whitespace:** spaces and tabs at the end of lines, and the blank line at the end of files 01 and
  02, were removed so the files pass `git diff --check`. No words, characters or line order changed.
- **Interruption marker:** "Prompt 12" in file 01 is not text the user wrote. It is the tool's own record
  that the user interrupted a running command, kept so the sequence of events is complete.
- **Tool output:** raw tool output (commands run, test results) is included only in file 02, where it
  is the evidence for the example.

## Limitations

- The log keeps the AI's end-of-turn report for every prompt, but it does not keep every short
  explanatory sentence the AI wrote between tool calls. For example, the paragraph written just before
  the Python 3.11 fix is missing; the same diagnosis is preserved in that turn's report, which is what
  file 02 quotes. Nothing missing has been reconstructed.
- Only the AI's mistakes that are visible in its own reports and tool output are shown. Others may exist
  that were never noticed.
- The session was still in progress when this evidence was exported, so the last prompt (the request to
  create this directory) has no complete reply.
