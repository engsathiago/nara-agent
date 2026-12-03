# Nara Office receipt recovery probe — 2026-12-03

Base: `503e6b68a9` (`main`, including PR #209). The probe used an isolated
`NARA_HOME` created by `mktemp`, a loopback `uvicorn` server, and
the versioned `plugins/mission_control/dashboard/dist/index.js` bundle.

The server seeded one real `pending` receipt and invoked
`MissionSupervisor.flag_preexisting_effects`, which moved `ui-recovery` to
`needs_input`. Chromium loaded the actual bundle in a minimal HTML document
on the server's origin, with the loopback session header. It clicked the
form and the resumed mission action against the real authenticated plugin API.

Observed receipt:

```json
{"before":"needs_input with receipt, resume hidden","after":"running after documented observation","pageErrors":[]}
```

The browser asserted that `ui-effect` and `destination-record` appeared,
`Retomar` was hidden before reconciliation, the form accepted a destination
query with reference `record-123`, and `Retomar` then moved the mission to
`running`. `node --check` passed. The five focused Python test files passed
23/23; `scripts/check` passed 16 checks.

This is a browser run of the Office plugin bundle plus live API. The checkout
did not have a built SPA at `/` (HTTP 404), so the probe injected the bundle
into same-origin HTML. It does not assert the Electron shell or full dashboard
navigation. The reference is a user-recorded observation, not independent
verification of the external destination.

For a repeat run, seed a temp `NARA_HOME` with a mission, a pending receipt,
and the supervisor call as in
`tests/plugins/mission_control/test_office_actions.py::test_office_recovers_after_observing_every_restart_effect`.
Serve `nara_cli.web_server.app` on loopback with a disposable
`NARA_DASHBOARD_SESSION_TOKEN`, then run the following Playwright probe from
the repository root after installing the desktop development dependencies.
Pass the base URL, disposable session token, and local Chromium executable
path as its three arguments:

```js
const {createRequire} = require('module');
const fs = require('fs');
const path = require('path');
const requireDesktop = createRequire(path.resolve('apps/desktop/package.json'));
const {chromium} = requireDesktop('@playwright/test');

(async () => {
  const browser = await chromium.launch({headless: true, executablePath: process.argv[4]});
  const context = await browser.newContext({
    extraHTTPHeaders: {'X-Nara-Session-Token': process.argv[3]},
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`${process.argv[2]}/api/plugins/mission-control/state`);
  await page.setContent('<!doctype html><html><body></body></html>');
  const source = fs.readFileSync('plugins/mission_control/dashboard/dist/index.js', 'utf8');
  await page.evaluate(source => {
    const script = document.createElement('script');
    script.textContent = source;
    document.body.append(script);
  }, source);
  await page.locator('.mission.needs_input').waitFor();
  const before = await page.locator('.mission').innerText();
  if (!before.includes('ui-effect') || !before.includes('destination-record')) {
    throw Error('observation target missing');
  }
  if (await page.getByRole('button', {name: 'Retomar'}).count()) throw Error('unsafe resume shown');
  const form = page.locator('form[data-reconcile]');
  await form.locator('select[name=status]').selectOption('confirmed');
  await form.locator('input[name=observation_method]').fill('destination query');
  await form.locator('input[name=evidence_reference]').fill('record-123');
  await form.locator('textarea[name=observation]').fill('record exists once');
  await form.getByRole('button', {name: 'Registrar conciliação'}).click();
  await page.getByRole('button', {name: 'Retomar'}).click();
  await page.locator('.mission.running').waitFor();
  if (errors.length) throw Error(errors.join('; '));
  await browser.close();
})().catch(error => { console.error(error); process.exit(1); });
```
