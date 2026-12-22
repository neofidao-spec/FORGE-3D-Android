# FORGE workspace — interaction and layout specification

**Status:** UX specification v0.1. Requires native-surface feasibility prototype before implementation.

## 1. Primary workspace goal

The workspace is for manipulating a real 3D scene. The viewport owns most of the screen. The user must always know the active tool, selected object, current mode, save state, and how to undo/cancel.

No home-dashboard metrics or decorative cards belong inside the modeling workspace.

## 2. Portrait composition

For a phone in portrait:
1. **Top bar (52–56dp):** back/project switch, project name, save state, overflow. Do not show a row of tiny desktop menus.
2. **Viewport:** maximum practical height. Only lightweight contextual overlays may cover it.
3. **Selection context strip:** appears only when selection exists; shows object name and current mode.
4. **Bottom tool dock (64–72dp plus system inset):** Select, Move, Rotate, Scale, Add, and More. Each target is at least 48dp.
5. **Tool options sheet:** opens from the bottom, supports drag-to-expand, has explicit Done/Cancel for modal operations, and never covers critical viewport status without a clear close affordance.

The tool dock must not become a grid of every Blender operator. Frequent actions are visible; advanced actions are grouped by task.

## 3. Landscape composition

For landscape:
- viewport takes the largest central region;
- a narrow left rail holds primary tools;
- a right inspector shows context-sensitive transform/object data;
- top bar remains shallow;
- panels can collapse independently;
- no permanent file browser or properties editor consumes the viewport.

Landscape is not allowed to become a direct copy of Blender's desktop workspace.

## 4. Main navigation

Keep three primary destinations:
- **Create:** current 3D workspace;
- **Projects:** recent/open/import/save-as/recovery;
- **Assets:** local materials, brushes, and project assets supported by the runtime.

Settings live under the project/app overflow, not as a fourth always-visible destination.

## 5. Tool hierarchy

### Primary tools
- Select
- Move
- Rotate
- Scale
- Add

### Contextual actions
- Duplicate
- Delete
- Rename
- Apply/clear transform where supported
- Undo / Redo

### Mode actions
- Object Mode
- Edit Mode
- Sculpt Mode (only if verified in the selected build profile)

The app must never show a tool as available if the Blender runtime has not registered or enabled the underlying operation.

## 6. Gesture contract — initial proposal

Gestures must be validated against the Blender native event system before implementation.

- One-finger drag on empty viewport: orbit.
- Two-finger drag: pan.
- Pinch: zoom.
- Tap object: select.
- Drag a visible transform handle: transform along the indicated axis.
- Tap a tool: activate tool; it must not also move the viewport.
- Drag a sheet handle: resize sheet; it must not orbit the scene.
- Two-finger tap: optional undo only if it does not conflict with text entry or OS gestures; provide visible undo control regardless.

No gesture may be the only way to access an important operation. Every modal gesture has a visible cancel/confirm route.

## 7. File and recovery flow

Projects screen:
- Open recent project;
- Browse files;
- Save;
- Save As;
- Recover autosave;
- inspect missing linked assets.

Safety rules:
- never overwrite the only copy during initial testing;
- save to a new path for round-trip tests;
- preserve relative asset paths;
- show save progress and failure explicitly;
- preserve the previous valid file on failed save;
- warn before saving if the app cannot guarantee preservation of unsupported Blender data.

## 8. First vertical slice

Do not implement every Blender feature at once. First prove one complete path:
1. launch into a clean FORGE workspace;
2. create or open a real Blender scene;
3. select the default object;
4. move, rotate, and scale it through FORGE controls;
5. undo and redo;
6. save as a new .blend;
7. close and reopen the saved file;
8. verify the edited transform remains correct.

A screen is not done until this flow works on device.
