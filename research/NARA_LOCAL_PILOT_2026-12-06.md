# Nara local pilot — 2026-12-06

The installed `nara` command was exercised on macOS with a new named profile,
`homologacao`, and local Ollama `qwen3.5:4b`. This profile has separate state
under the default Nara home; no cloud credential was copied into it. The
source checkout was at `e487ab283c` before this pilot.

1. `nara profile create homologacao --no-alias` created the profile.
2. `nara -p homologacao mission create ...` persisted a draft mission.
   `mission list` recovered it and the authenticated local Office API returned it.
3. A CLI chat asked Nara to write and read a file in the profile. The first
   attempt failed on every tool call with `handle_function_call() got an
   unexpected keyword argument 'durable_input_ref'`. The supervised gateway
   had booted before the current checkout; it retained the old dispatcher in
   memory while the chat used newer files. There were no running Kanban cards.
4. `nara gateway restart` started a new supervised process. The same local
   model then called `terminal` and `read_file` and reported the file contents.
5. An independent byte read found `Nara operacional\n` (17 bytes), one newline
   beyond the requested text. The same chat session was resumed. Its first
   correction attempt failed after five model calls, including a patch with an
   empty match and an overwrite rejected for lack of a full-file observation.
   A further turn wrote the exact bytes and read them back. Independent
   `Path.read_bytes()` returned `b'Nara operacional'` (16 bytes).

This proves the installed command can execute local model tool calls and resume
the same session across corrective turns after a gateway restart. It does not
prove a general mission worker run, automatic self-correction within a bounded
turn, acoustic wake-word detection, or held-out learning gain. The gateway
status warning added with this receipt makes a boot-commit mismatch visible.
