# REA static inventory of an owned APK-shaped archive

This local gate creates a deterministic ZIP file with an `.apk` extension,
a plaintext `AndroidManifest.xml` and one asset. It is **not an installable
Android application**. Nara's `ReverseEngineeringLab` must choose
`rea_android_static` and preserve the archive SHA-256. A durable Mission and
pending Receipt are written before REA 6.7.0 `inspect-artifact` runs.

The runner invokes REA twice in separate processes. Each Evidence record must
name the archive hash and `apk` format, complete its artifact-inventory
substep, list exactly the frozen entries with verified content hashes, and
report no integrity contradiction. Both runs must produce the same graph
digest. The Evidence is saved through Nara's content-addressed Artifact Store;
an independent Verification closes the Mission. An identical second Evidence
record deduplicates to one Artifact without losing the two-run check.

Run from the repository root:

```sh
python -m evals.rea_android_archive_gate.run_gate \
  --root /private/tmp/nara-rea-android-archive-run \
  --rea-cli /absolute/path/to/rea
```

The root must not exist. Exit 0 means the limited archive gate passed; exit 2
means the provider or evidence contract blocked it. The real local run on
2026-11-29 is at `/private/tmp/nara-rea-android-archive-live-20261129b/result.json`:
REA 6.7.0, route `rea_android_static`, two Evidence runs, two verified archive
entries, same graph digest, mission completed, receipt confirmed, and target
SHA-256 unchanged.

REA explicitly limits `inspect-artifact` to static container inventory. Its
ZIP view covers central-directory entries, not APK Signing Blocks or ZIP
comments. This gate does not decode binary Android resources, analyze DEX,
install or run an APK, or claim that the fixture is valid for Android. The
deeper `inspect-android-package` provider is unavailable here without a
caller-supplied `jadx-headless-mcp` 0.7.1 JAR. Firmware region inspection
requires Linux and a caller-supplied absolute Binwalk path; neither is
available on this Mac. Those are separate future gates, not inferred from
the successful archive inventory.
