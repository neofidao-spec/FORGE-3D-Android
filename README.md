# FORGE 3D — Android Creative Studio

FORGE 3D is a mobile-first 3D creation environment for Android. Its defining requirement is **real Blender project compatibility**: the application must use Blender's actual data model and file-handling implementation, not merely import/export a similarly named format.

> **Development status: foundation / feasibility validation.** This repository does not yet contain a working Android application. No device compatibility, rendering performance, or `.blend` round-trip claim is made until it has been tested.

## Product principles

1. **Real `.blend` compatibility** — open, edit, save, close, and reopen real Blender files. File compatibility must be demonstrated with round-trip tests against a desktop Blender reference.
2. **Custom touch-first UX** — purpose-built mobile navigation, large touch targets, contextual tools, gesture-safe viewport interaction, and adaptive portrait/landscape layouts. Do not shrink Blender desktop panels onto a phone.
3. **Blender-native capability** — preserve Blender scene, mesh, object, modifier, material, animation, and dependency semantics wherever the selected integration supports them.
4. **Local-first and no mandatory fees** — core editing and local project storage must not depend on a paid API, subscription, or hosted backend.
5. **Measured performance** — establish device-specific memory, frame-time, thermal, and file-operation budgets through repeatable tests.
6. **Honest capability boundaries** — unsupported Blender features must be clearly identified; never silently discard data on save.

## Target device

Initial validation target: Xiaomi Redmi Note 13 Pro 4G. The exact Android build, available memory, GPU driver, and thermal behavior must be recorded from the physical test device before setting compatibility guarantees.

## Architecture direction

The intended separation is:

- **FORGE Experience** — mobile UI, design system, navigation, panels, accessibility, and responsive layouts.
- **FORGE Interaction** — touch/gesture interpretation, command routing, selection, undo/redo coordination, and lifecycle handling.
- **Blender Integration** — the actual Blender runtime/data model and file I/O, subject to a proven Android integration path.
- **Platform Services** — Android storage access, document picker, permissions, background/lifecycle handling, and diagnostics.

This is an architectural direction, not a claim that an Android-compatible Blender runtime is already integrated.

## First milestone: prove the foundation

Before building extensive UI, validate these gates in order:

1. Identify a reproducible, legally distributable Blender Android integration path and pin its exact source revision.
2. Build a minimal Android proof of concept on a clean CI runner.
3. Run it on the target phone and record device/OS/GPU details, crashes, memory, frame time, and thermal behavior.
4. Verify `.blend` open/save/reopen round trips using representative files created by desktop Blender.
5. Document unsupported features and data-loss safeguards.
6. Only then commit to the production app architecture and UI implementation.

See [Architecture](docs/ARCHITECTURE.md), [Android port source audit](docs/ANDROID_PORT_AUDIT.md), [Upstream Android runtime audit](docs/UPSTREAM_ANDROID_RUNTIME_AUDIT.md), [Pinned Blender Android runtime manifest](upstream/blender-android.lock.json), [Runtime preparation script](scripts/prepare_blender_android_runtime.sh), [FORGE Command Protocol](docs/FORGE_COMMAND_PROTOCOL.md), [Native integration POC gates](docs/NATIVE_INTEGRATION_POC_GATE.md), [Build reproducibility plan](docs/BUILD_REPRODUCIBILITY.md), [Feasibility gates](docs/FEASIBILITY.md), [Compatibility test plan](docs/BLEND_COMPATIBILITY.md), and [UX principles](docs/UX_PRINCIPLES.md). The custom interface direction is documented in [Design System](design/DESIGN_SYSTEM.md), [Workspace Specification](design/WORKSPACE_SPEC.md), [Component Specification](design/COMPONENTS.md), [Screen Flows](design/SCREEN_FLOWS.md), and [Icon System](design/ICON_SPEC.md). The first hand-authored portrait workspace blueprint is [here](design/mockups/01-workspace-portrait.svg).

## Build status

There is no Android application build yet. The first CI gate now compiles and tests the standalone C++ command queue with AddressSanitizer/UndefinedBehaviorSanitizer and validates the FCP JSON schema. This does not build Blender, Kotlin, or an APK. The workflow and its exact scope are documented in the open integration POC pull request.

## Licensing

Blender is GPL-licensed. The final distribution model and complete dependency/license inventory must be reviewed before publishing binaries or selecting a definitive project license. See [Licensing notes](docs/LICENSING.md).

## Non-goals for the first milestone

- A fake `.blend` importer/exporter.
- A WebView that only wraps a desktop website.
- A cloud dependency for basic modeling or file access.
- A promise of full Cycles support or desktop feature parity on the target phone.
- Performance claims based on hardware specifications alone.

## Contributing and quality bar

Every implementation change should include:
- the reason for the change and the affected user flow;
- a reproducible validation command or manual test;
- evidence of the result (CI output or device test record);
- explicit notes for known limitations and regressions.

Do not mark a feature complete because its screen exists. It is complete only when the user flow works and its failure states are handled.
