# FORGE component specification — v0.1

**Status:** Custom component contract. Requires implementation and device validation.

## 1. ToolButton

Purpose: activate a primary modeling tool.

- Minimum hit area: 52×52dp.
- Glyph: 22–24dp custom FORGE SVG.
- Label: visible in the dock; no icon-only guessing for primary tools.
- States: idle, active, pressed, disabled, unavailable.
- Active: surface-3 plus forge accent marker; no glowing outline.
- Accessibility: announce tool name and active state.
- Behavior: one tap activates exactly one tool; second tap may open tool options only when the tool defines options.

## 2. NumericField

Purpose: precise transform entry for location, rotation, and scale.

- Label includes axis or property name.
- Value uses tabular monospace numerals.
- Unit is visible where applicable (degrees, meters/scene units).
- Tap opens a numeric keypad/editor with Apply and Cancel.
- Preserve sign, decimal precision, and locale-safe parsing.
- Invalid input must not mutate the scene.
- Entering a value and pressing Apply creates one undoable operation, not a stream of partial commits.

## 3. SelectionContext

Purpose: keep current selection and mode visible without a permanent inspector.

- Appears only when an object/element is selected.
- Shows object name, current mode, and a compact action entry point.
- Empty selection uses a short instruction, not a blank card.
- Multi-selection reports a count and exposes only valid shared actions.

## 4. ToolOptionsSheet

Purpose: expose options for the active operation.

- Bottom sheet in portrait; contextual side panel in landscape.
- Snap points: compact and expanded; do not introduce arbitrary nested sheets.
- Drag handle has a 48dp hit area.
- Modal operations show explicit Confirm and Cancel.
- Dismissing a sheet must not silently commit or discard an operation.
- Sheet gestures must be arbitrated separately from viewport gestures.

## 5. Inspector

Purpose: show editable properties for the current selection.

- Sections are grouped by user task: Transform, Object, Geometry, Material.
- Transform is first and expanded by default for object selection.
- Advanced/unsupported sections are hidden or clearly marked unavailable.
- Numeric changes commit through the Blender command bridge and participate in Blender undo.
- No fake placeholder rows.

## 6. SaveStatus

Purpose: communicate file integrity state.

States:
- Saved: “Saved” with subtle success marker.
- Dirty: “Unsaved changes”.
- Saving: progress indicator and “Saving”.
- Failed: concise reason and Retry action.
- Recovery available: explicit recovery entry point.

The status must not report Saved before the write has completed. A failed save must preserve the previous valid file.

## 7. ProjectRow

Purpose: identify a local Blender project in the project browser.

- Show filename, modified time, and file size only when known.
- Show missing linked assets or recovery state as meaningful status.
- Thumbnail is optional and must not block listing.
- Row tap opens; overflow contains Rename, Duplicate, Reveal, and Delete where supported.
- Delete is destructive and requires confirmation.

## 8. Dialogs

Use dialogs only for decisions that need confirmation or focused input:
- Save changes before closing;
- overwrite an existing destination;
- unsupported feature/data-loss risk;
- delete project;
- missing linked assets.

Do not use dialogs for ordinary navigation or routine status messages.

## 9. Component completion gate

A component is not complete because it renders. It must have:
- a documented semantic purpose;
- real callback/command wiring;
- all relevant states;
- accessibility labels and focus behavior;
- touch target validation;
- failure and cancellation behavior;
- at least one test covering its primary interaction.
