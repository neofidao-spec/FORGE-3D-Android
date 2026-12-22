# Feasibility and release gates

**Status:** Open. No technical feasibility claim is approved yet.

## Gate 0 — Source and license audit
Identify candidate Blender Android ports/build paths. Verify source origin, maintenance, exact commit/tag, build instructions, license, bundled dependencies, and redistribution conditions. Confirm the path uses Blender's real runtime and serialization. Reject undocumented binary-only dependencies and unpinned downloads.

**Pass evidence:** reviewed source references, pinned revisions, dependency/license inventory, reproducible build instructions.

## Gate 1 — Clean build
Build from a clean checkout on a documented runner. Pin Android SDK/NDK, JDK, Gradle, CMake, Python, Blender source/toolchain versions as required. Caches must not be the only reason a build succeeds.

**Pass evidence:** successful clean CI run and debug APK artifact with recorded commit SHA.

## Gate 2 — Target-device launch
On the physical Xiaomi Redmi Note 13 Pro 4G, record exact model identifier, Android version/security patch, RAM configuration, available memory, GPU/driver details, launch time, crashes/ANRs, and thermal observations. Test cold/warm start, background/foreground, rotation, low-memory recovery, and force-stop/relaunch.

**Pass evidence:** repeatable device test record. Emulator-only success is insufficient.

## Gate 3 — Blender file round trip
Use desktop-Blender-authored files covering a simple mesh, multiple objects/collections, materials/textures, modifiers, cameras/lights, animation, external assets, and a deliberately unsupported feature. Open, inspect, make a supported edit, Save As, close, reopen on Android, then reopen in desktop Blender and compare expected properties.

**Pass evidence:** round-trip results and known limitations. Unsupported data must be preserved or destructive save must be blocked with a clear warning.

## Gate 4 — Usability and performance
Measure viewport frame-time distribution (median/p95), memory footprint and peak during file operations, open/save duration, thermal throttling, touch latency, and gesture conflict rate. Set numeric release thresholds only after baseline measurements. Maintain light, medium, and stress scenes.

## Gate 5 — Release readiness
Verify critical flows, save integrity/recovery, privacy/offline behavior, license notices/source obligations, accessibility, and reproducible release builds from a tagged commit.

A failed gate blocks dependent work. Do not hide failures by weakening tests.
