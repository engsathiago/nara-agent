# CLI to authenticated dashboard mission continuity

This opt-in gate creates a real Mission Control mission through the Nara mission
CLI in a fresh profile. It starts the actual nara_cli.web_server.app twice as
separate loopback HTTP processes. The first process reads the draft mission;
the CLI then transitions it to planned; the second process reads the updated
mission and its event log. Requests use the dashboard's session token, while an
unauthenticated request must return HTTP 401. The CLI mission show output must
equal the second HTTP response, with one mission and two events.

Run from the repository root:

~~~sh
scripts/nara-python -m evals.mission_surface_gate.run \
  --output /private/tmp/nara-mission-surface-run
~~~

The output directory must not exist. The runner uses the current PM Python
environment but passes a new NARA_HOME only to its CLI and HTTP child processes,
avoiding a second package installation. It terminates only its own server process
groups and removes their temporary token files. The result.json file contains
counts and a digest, not the token or the mission objective.

The 2026-11-29 local run passed with two separate HTTP processes, HTTP 401 for
an unauthenticated read, one mission, and the same two durable events seen from
CLI and dashboard. The evidence summary is
research/evidence/NARA_MISSION_SURFACE_GATE_2026-11-29.json.

This uses the real dashboard ASGI app and route, but the small test host does
not exercise the full Nara serve launcher lifecycle, the Electron Desktop
client, or a gateway adapter. It proves a shared Mission Store projection;
direct mission resume from Desktop or a messaging gateway remains unverified.
