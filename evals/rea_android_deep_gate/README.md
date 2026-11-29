# REA Android static analysis gate

This opt-in gate uses the public [Appium ApiDemos v6.0.18 debug APK](https://github.com/appium/android-apidemos/releases/tag/v6.0.18) and the [jadx-headless-mcp v0.7.1 JAR](https://github.com/1013503897/jadx-headless-mcp/releases/tag/v0.7.1). Download both official release assets into a temporary directory; the repository does not redistribute them. Verify SHA-256 before use:

| Asset | SHA-256 |
| --- | --- |
| `ApiDemos-debug.apk` | `a9eecf37b26cd084855c530db81c2bb1b91f4c1b095a04f47aa7c20e2791f686` |
| `jadx-headless-mcp-0.7.1-all.jar` | `6e5eacf500b64292bfb73c49797c1958f6ee44646e43e868039ae7feb573ff75` |

The hashes match the release metadata served by GitHub's API for those tags. The tested host has REA CLI 6.4.0 and JDK 21. Run from the Nara repository root, using an output directory that does not exist:

```sh
python -m evals.rea_android_deep_gate.run_gate \
  --root /private/tmp/nara-rea-android-deep-run \
  --rea-cli /absolute/path/to/rea \
  --jadx-jar /absolute/path/to/jadx-headless-mcp-0.7.1-all.jar \
  --apk /absolute/path/to/ApiDemos-debug.apk
```

The runner validates the pinned APK and JAR, checks binary Android manifest and DEX headers, routes the file through Nara's Reverse Engineering Lab, and creates a Mission with a pending Receipt. REA runs `inspect-android-package`, `inspect-android-class`, and `inspect-android-method` twice each in separate processes. Evidence must be bound to the pinned APK/JAR, show a decoded manifest, enumerate the target class, and return an available Java method body. Matching semantic observations and source hashes settle the Receipt and complete the Mission. The APK is never installed or executed. Exit 0 means this narrow static gate passed; exit 2 means it blocked or failed.

Observed local result on 2026-11-29: `passed`, six Evidence records, package `io.appium.android.apis`, 2,876 classes, and a decompiled `activityIntent` body. The original APK hash was unchanged. The full local receipt is `/private/tmp/nara-rea-deep-android-live-20261129b/result.json`; the compact committed summary is `research/evidence/NARA_REA_ANDROID_DEEP_2026-11-29.json`.

This proves only static manifest and DEX analysis for one public APK on this host. REA itself reports that signatures, split APKs, native libraries, Android runtime behavior, and exact DEX descriptors are not verified by this provider. It does not establish general Android or firmware coverage.
