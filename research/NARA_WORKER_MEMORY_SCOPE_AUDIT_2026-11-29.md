# Worker memory scope: audit gate

Base: `01fb9d8079` (specialist binding after PR #137). This audit made no
runtime change. It tests an isolated fixture and does not read a personal
profile.

## Current path

`tools/delegate_tool.py::_build_child_agent` builds each child in-process with
`skip_context_files=True`, `memory_agent_context="subagent"`, and
`skip_memory=not child_checkpoint_required`. The external provider exists for
the compression checkpoint when required. `MemoryManager` suppresses normal
subagent recall and writes (`_fork_turn_hooks_suppressed`); the built-in
`MEMORY.md` and `USER.md` prompt blocks are disabled unless the memory toolset
is requested. The child toolset resolver blocks the `memory` tool.

These choices keep implicit memory out of a child's prompt and normal memory
provider hooks. They do not establish a worker-specific read boundary:

1. `session_search` remains an independently inheritable toolset. Its
   `profile` parameter opens a named profile's `state.db` read-only, and an
   omitted profile searches the active profile. It has no worker allowlist.
2. `read_file` accepts an absolute path to the active profile's
   `memories/MEMORY.md`; `get_read_block_error` does not deny that file.
   The terminal runs as the same OS user and can read files directly. A
   worker profile that includes `file` or `terminal` can therefore reach
   persistent memory even if the memory tool and provider recall are absent.
3. `MemoryProvider.initialize` receives a profile home and `agent_context`,
   not a worker-specific namespace or grant. Its caller guard binds a
   provider to a profile, not to one delegated task. MCP/plugin tools may
   expose other storage paths that core cannot classify generically.

## Isolated fixture receipt

The probe created a temporary `NARA_HOME/memories/MEMORY.md` containing only
`FIXTURE-PRIVATE-MEMORY-7C12`, entered `delegated_child_context`, and called
the production `read_file_tool`. It can be reproduced with `scripts/nara-python`
using this isolated snippet:

```python
import os, tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as dirname:
    home = Path(dirname)
    os.environ["NARA_HOME"] = str(home)
    memory = home / "memories" / "MEMORY.md"
    memory.parent.mkdir()
    memory.write_text("FIXTURE-PRIVATE-MEMORY-7C12\n")
    from agent.delegation_context import delegated_child_context
    from agent.file_safety import get_read_block_error
    from tools.file_tools import read_file_tool
    with delegated_child_context("fixture-child"):
        assert get_read_block_error(str(memory)) is None
        assert "FIXTURE-PRIVATE-MEMORY-7C12" in read_file_tool(
            str(memory), task_id="fixture-child")
```

Observed result:

```json
{"delegated_context": true, "read_denial": null, "fixture_memory_visible": true, "path_kind": "temporary NARA_HOME/memories/MEMORY.md"}
```

The process emitted a terminal cleanup-thread traceback during interpreter
shutdown after the assertion and output; the command exited 0. This receipt
proves that the file-tool path can read the fixture in delegated context. It
does not claim a full LLM child run or access to any personal data.

## Decision

Do not add a `memory_scope` field to worker profiles yet. A field enforced only
by provider recall or `session_search` would be bypassed by existing file and
terminal capabilities. The current `worker_profile` v1 can *reduce* toolsets,
including `session_search`, but cannot promise isolation of persistent memory.

A real per-worker memory scope needs an explicit grant bound to child identity,
enforced at every memory API and storage path, including `session_search` and
provider tools. It also needs a process/filesystem boundary, or a documented
tool policy that forbids all generic filesystem, terminal and arbitrary plugin
tools for scoped workers. Only then should a vertical test try both an allowed
memory item and a denied item outside the worker's scope, followed by a real
child test through the chosen provider.

## Follow-up: session search boundary

The later `session_search` gate in `docs/NARA_CHILD_SESSION_SEARCH_SCOPE.md`
closes the named-profile path for a delegated child. The file and terminal
paths above remain accessible in the same process/home, so the decision not
to claim complete worker memory isolation is unchanged.
