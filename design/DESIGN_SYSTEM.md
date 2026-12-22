# FORGE visual system — v0.1

**Status:** Design specification. Not yet implemented in an APK.

## 1. Design intent

FORGE should feel like a precision instrument for making 3D objects: calm, tactile, dense only where useful, and visually subordinate to the work in the viewport. It must not resemble a generic AI dashboard, a template admin panel, or Blender desktop shrunk to phone size.

The interface is custom-built for FORGE. Blender remains the 3D data/runtime foundation; it does not dictate the FORGE visual language.

## 2. Visual direction: graphite + forged copper

Use a restrained dark workshop palette. The 3D object is the hero; UI surfaces should not compete with it.

| Token | Value | Use |
|---|---|---|
| canvas | #101316 | App background |
| surface-1 | #171C20 | Primary control surfaces |
| surface-2 | #20272C | Elevated panels and sheets |
| surface-3 | #293238 | Selected/pressed surfaces |
| line-subtle | #303A40 | Dividers and boundaries |
| text-primary | #F1F3F2 | Primary labels |
| text-secondary | #A5AFB3 | Supporting labels |
| text-muted | #748187 | Disabled/tertiary information |
| accent-forge | #D98252 | Active tool, primary action, selection accent |
| success | #65B88A | Saved/complete state |
| warning | #E5B65C | Warnings and unsaved changes |
| danger | #D96B66 | Destructive/error state |

Accent is used sparingly. Do not put orange borders around every card or use gradients as decoration. Semantic colors are reserved for meaning.

## 3. Typography

Use Android system sans-serif for interface labels and system monospace for exact numeric values in the first implementation. This avoids adding font payload or licensing complexity before the runtime is stable.

- Display/project title: 18sp, medium.
- Primary section label: 14sp, semibold.
- Control label: 12sp, medium.
- Numeric transform values: 13sp, tabular/monospace.
- Helper/error text: 12sp, regular.
- Minimum readable text: 11sp; never use tiny desktop-like labels.

Use sentence case, not all-caps headings. Keep labels short and verb-led.

## 4. Geometry and touch

- 4dp base spacing grid.
- Standard control height: 48dp minimum.
- Icon-only touch target: 48×48dp minimum even when the glyph is 20–24dp.
- Main top bar: 52–56dp.
- Primary bottom tool dock: 64–72dp plus system inset.
- Compact chips: 36dp minimum height.
- Panel corner radius: 16dp; small control radius: 10dp.
- Divider: 1dp, low contrast.
- Motion: 140–220ms for ordinary state changes; no spring/bounce for critical editing actions.

Touch target sizes are design constraints, not suggestions. Do not pack frequent actions into tiny icon rows.

## 5. Icon language

Create a FORGE-owned vector icon family:
- 24×24 viewBox;
- 1.8px nominal stroke;
- round caps and joins;
- optical centering;
- consistent line weight;
- no emoji, Unicode pictograms, or unlicensed third-party icon pack;
- filled variant only for selected/high-emphasis state where it improves recognition.

Every icon-only control must have a label in a tooltip, accessibility description, or adjacent text. High-impact actions always require a readable label.

## 6. Surface rules

- Keep the viewport visually open; avoid permanent large cards over the canvas.
- Panels use opaque/near-opaque surfaces for legibility, not frosted-glass blur.
- Use one-pixel separators and spacing before adding shadows.
- Reserve elevated surfaces for sheets, dialogs, and floating contextual controls.
- Do not place decorative charts, fake activity summaries, or empty metrics on the modeling workspace.

## 7. State design

Every interactive component must define idle, pressed, selected/active, disabled, loading/busy, success where applicable, and error/retry where applicable.

Selected tools use the forge accent plus a shape/state change, not color alone. Save status uses concise text and a small state marker. Destructive actions require confirmation and undo where possible.

## 8. Responsive behavior

Portrait and landscape are separate compositions, not one layout scaled:
- Portrait prioritizes a tall viewport and bottom tool dock.
- Landscape allocates more width to the viewport and uses a collapsible side inspector.
- Preserve selection, active tool, and panel state during rotation.
- Respect display cutouts, system bars, keyboard, and Android gesture navigation.

## 9. Anti-slop acceptance checklist

Reject a screen if it contains:
- generic dashboard cards unrelated to 3D work;
- decorative gradients or glow without functional meaning;
- random icon styles or inconsistent corner radii;
- labels that sound impressive but do not describe an action;
- placeholder controls that do nothing;
- repeated controls with unclear hierarchy;
- tiny desktop menus;
- empty state panels without a useful next action;
- generated stock imagery standing in for product UI;
- fake feature claims or disabled controls presented as working.

A screen is approved only after visual review and a real task test.
