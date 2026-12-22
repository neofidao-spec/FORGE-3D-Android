# Mobile-first UX principles

## Product direction
FORGE should feel purpose-built, not like desktop Blender compressed onto a phone. The 3D viewport is the primary workspace; controls appear when relevant and recede when they are not.

## Navigation
- Keep a small set of primary destinations: workspace, assets/files, project settings.
- Keep modeling actions contextual to mode and selection.
- Avoid deep nested menus for frequent operations.
- Keep current mode, selected object, and active tool visible.

## Touch and viewport
- Set touch target dimensions using Android accessibility guidance.
- Separate viewport gestures from panel scrolling and system navigation.
- Show clear feedback for selection, transform axes, active tool, and modal operations.
- Provide cancel/confirm affordances for modal actions.
- Do not rely on tiny gizmos as the only transform method.
- Provide undo/redo access and clear feedback after destructive actions.

## Adaptive layouts
- Portrait: prioritize viewport and compact contextual controls; use bottom sheets/focused panels when appropriate.
- Landscape: wider viewport with optional side panels and collapsible tool rail.
- Preserve context across orientation changes.
- Respect cutouts, system bars, keyboard, and gesture navigation.

## Information hierarchy
Every screen should answer: Where am I? What is selected or active? What can I do now? How do I undo, cancel, or recover?

Use plain labels for important actions. Icons may accelerate recognition but must not replace labels for unfamiliar or high-impact commands.

## Required states
First launch/onboarding; no project/recent projects; loading/progress; file picker and permission denial; unsupported Blender version/feature; missing texture/linked asset; save progress/success/failure; recovery after crash/process death; low-memory warning; empty/multiple selection; active/cancelled/failed tool.

## Visual system
Create a consistent custom design system after validating workspace information architecture. Define semantic color tokens, type scale, spacing, elevation, icon grid, motion, and light/dark behavior. Avoid decorative gradients, excessive cards, and unrelated dashboard widgets inside the modeling workspace.

## Usability validation
Test real users on the target phone: create/open a project, select/transform an object, switch tool/mode, undo/redo, Save As a new `.blend`, reopen and verify. Record task success, time, errors, and confusion points. Visual review alone is not completion.
