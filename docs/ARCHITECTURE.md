# Architecture — initial proposal

**Status:** Proposed; implementation is gated on Android Blender feasibility.

## 1. Core constraint
The product requires genuine Blender project compatibility. The app must not implement a private scene format and rename it `.blend`. Blender's native serialization and data model must remain authoritative. Any Android integration must be pinned, reproducible, and legally redistributable.

## 2. Logical layers

### A. FORGE Experience
Owns the user-facing mobile experience: design tokens, typography, spacing, colors, iconography, navigation, contextual tool panels, portrait/landscape layouts, accessibility, haptics, and loading/error/recovery states. UI callbacks must not mutate Blender data structures directly.

### B. FORGE Interaction
Owns pointer and gesture arbitration, tool state, selection synchronization, command validation, undo/redo coordination, cancellation, and error reporting. A gesture must have one clear owner; viewport navigation must not accidentally trigger object edits or panel scrolling.

### C. Blender Integration
Owns Blender-native scene and datablock access, object/mesh/material/modifier operations, native undo integration, `.blend` open/save, version compatibility, and rendering according to verified runtime capability. Expose a narrow, versioned bridge; avoid leaking Blender internals into UI code.

### D. Android Platform Services
Owns Storage Access Framework/document URIs, scoped storage, permissions, lifecycle, process death, memory pressure, backup, Save As, autosave, and diagnostics.

## 3. Data flow
1. User performs a gesture or selects a tool.
2. FORGE Interaction resolves intent and validates context.
3. A typed command is sent through the Blender Integration bridge.
4. Blender applies the operation and returns state/result/error.
5. UI observes resulting state and updates selection, panels, and status.
6. Save uses Blender-native serialization and is verified by reopening in test workflows.

## 4. Threading and lifecycle
- Keep expensive evaluation and file I/O off the Android main thread.
- Define one owner/thread policy for Blender runtime access; do not assume thread safety.
- UI state must tolerate startup, shutdown, backgrounding, and recreation.
- On memory pressure, release caches and previews before risking project data.
- Never terminate a save silently; preserve the previous valid file on failure.

## 5. File safety
Prefer save-to-temporary-then-atomic-replace where platform semantics allow. Preserve the original until the new save is verified. Offer Save As before destructive format/version changes. Never claim a successful save solely because a write call returned.

## 6. FORGE-native experience direction

The preferred experiment is a controlled Blender 3D viewport with a separately authored Android-native FORGE control surface. This is not yet an approved implementation: the team must prove surface layering, input arbitration, native command queueing, lifecycle/rotation, and undo/redo on a real Blender object. If the overlay approach is unstable, fall back to a Blender-native custom workspace or a deeper GHOST/window-manager adaptation. See docs/ANDROID_PORT_AUDIT.md and design/WORKSPACE_SPEC.md.

## 7. Integration decision gates
Do not choose Kotlin/Java UI, native bridge details, rendering backend, or build-system versions solely by preference. Select them after proving the available Blender Android integration and toolchain. Keep UI architecture independent so the integration can be replaced without redesigning the product.

## 8. Explicitly deferred
Full Cycles support; all Blender editor areas and desktop parity; plugin/add-on compatibility; collaboration/cloud sync; AI features requiring paid API calls.
