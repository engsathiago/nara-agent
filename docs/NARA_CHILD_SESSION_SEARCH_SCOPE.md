# Delegated child `session_search` profile gate

When a delegated child calls `session_search`, a named `profile` or an embedded
`<profile>/<session_id>` link may refer only to the child's active Nara home.
The tool compares the resolved profile home before opening another profile's
session database. A different profile returns an error without history content.
The primary agent may still read a named profile, and a child may name its
own profile.

The focused test seeds two temporary session databases, reads the other
profile as the primary, then checks that a child can read its own profile but
cannot read the other through either the direct function or registered tool
handler. It does not touch a personal profile.

This gate applies only to `session_search`. It is not complete per-worker
memory isolation: `file` and `terminal` can still read accessible memory
files directly, and arbitrary plugin tools may expose other data. A full
memory scope requires a separate storage/process boundary and provider-level
grants before it can be claimed.
