# FCP Undoable Transform — Integration Design Gate

Status: design note; implementation is intentionally not claimed.

## Why the current setter is not acceptable

The current `forge_set_object_transform()` writes `Object.loc`, `Object.rotmode`, `Object.rot`, and `Object.scale` directly, then tags the depsgraph. This changes data but does not create a Blender undo step. Its current FCP result is also emitted before a fresh snapshot verifies the post-state.

Do not paper over this by calling `ED_undo_push()` from the Android creator bridge after the write. Blender's editor undo implementation owns undo-step creation and depends on a valid window-manager/editor context. A push after mutation is not equivalent to running an undoable operator and can capture the wrong state boundary.

## Source-level findings

The pinned runtime is Blender 5.3.0 Android. The Blender 5.3 undo implementation exposes editor-layer helpers such as `ED_undo_push`, `ED_undo_push_op`, and the `ED_OT_undo` / `ED_OT_redo` operators. The undo/redo operators have screen-active polling requirements. The operator execution path is therefore the correct integration boundary to investigate, not direct writes plus a best-effort undo push.

References:
- Blender 5.3.0 `ed_undo.cc`: https://fossies.org/dox/blender-5.3.0/ed__undo_8cc_source.html
- Blender 5.3.0 window-manager operator implementation: https://fossies.org/dox/blender-5.3.0/wm__operators_8cc_source.html
- Upstream editor undo source: https://projects.blender.org/blender/blender/src/branch/main/source/blender/editors/undo/ed_undo.cc

## Proposed implementation boundary

1. Add a dedicated internal Blender operator for one atomic local-transform transaction. Its execute callback validates the object identity and all numeric values again on the Blender thread, captures the pre-state, applies location/rotation/scale together, and participates in Blender's normal undo system.
2. Register and compile that operator in the appropriate Blender editor target. Do not put editor-only symbols into `source/creator` merely to avoid defining a proper editor integration boundary.
3. Invoke it through Blender's window-manager operator-call path using an explicit, valid context. Verify the Android runtime context supplies the window/screen/area/region requirements; if it does not, provide a deliberate FORGE editor context rather than bypassing the poll checks.
4. Treat operator cancellation as FCP failure. Never publish `SUCCEEDED` merely because a queue item was drained.
5. After the operator finishes, build a new scene snapshot on the Blender thread. Verify the target object's local transform against the requested values using a documented tolerance before publishing the terminal success result and snapshot revision.
6. Implement Undo and Redo through the same Blender undo/operator system, then request and return a fresh snapshot. Test one transform -> one Undo -> one Redo.
7. Reject linked/read-only targets and define parent, constraint, and rotation-mode behavior before exposing the command to the mobile UI.

## Required tests before closing issue #15

- One transform request produces exactly one undoable step.
- One Undo restores all three transform channels and the original rotation mode.
- One Redo restores the requested values.
- A failed operator leaves the object unchanged and does not create an undo step.
- Linked, stale, invalid, non-finite, constrained, and parented-object cases have explicit expected outcomes.
- Result publication occurs only after post-state verification.
- Blender Android Lite build and bridge contract tests pass.
- Runtime logs demonstrate the above in the Android Blender process.

## Explicit non-goals for this change

- No fake undo stack in Kotlin.
- No snapshot-only rollback masquerading as Blender Undo.
- No direct mutation followed by a blind `ED_undo_push`.
- No merge of PR #14 until the runtime contract is proven.


## Confirmed Blender 5.3 API path

Inspection of the exact `simfeo/blender` Android branch confirms:

- `WM_api.hh` declares `WM_operator_name_call()` and `WM_operator_name_call_with_properties()`. These provide a named operator dispatch path from the Blender-owned bridge without linking the bridge directly to editor implementation symbols.
- The same header declares `WM_operator_call_py(..., bool is_undo)`; this is specifically documented as the Python operator-call path and should not be selected casually as a generic native dispatch shortcut.
- `source/blender/windowmanager/intern/wm_event_system.cc` creates the undo step in operator completion when `op->type->flag & OPTYPE_UNDO`, by calling `ED_undo_push_op(C, op)` (when not already nested under another undo push).
- Existing object operators in `source/blender/editors/object/object_transform.cc` use `ot->flag = OPTYPE_REGISTER | OPTYPE_UNDO` and register their RNA properties in the editor layer.

### Preferred integration shape

Implement and register a dedicated FORGE transform operator in the object editor module (or another correctly owned editor module), with `OPTYPE_REGISTER | OPTYPE_UNDO`. The operator should take a session object ID plus explicit location, Euler-radian rotation and scale properties, validate them, apply all fields as one operation, and emit the standard transform notifier.

The creator-side bridge should dispatch by registered operator name through `WM_operator_name_call_with_properties()` (or the typed properties variant) using `wm::OpCallContext::ExecDefault`, then inspect the returned `wmOperatorStatus`. This keeps editor code in the editor target and uses the Window Manager's ordinary completion/undo path. Confirm the exact property-construction API and runtime context against the pinned headers before coding.

Important qualification: `OPTYPE_UNDO` is not enough by itself. The operator must actually be invoked through the Window Manager completion path; calling its `exec` callback directly would bypass the automatic undo push. Poll/context requirements must be met and tested in the Android window. A successful dispatch must still be followed by a fresh snapshot and value verification before FCP publishes success.

### Exact source references inspected

- `source/blender/windowmanager/WM_api.hh`: declarations of `WM_operator_name_call`, `WM_operator_name_call_with_properties`, and `WM_operator_call_py`.
- `source/blender/windowmanager/intern/wm_event_system.cc`: operator completion and `OPTYPE_UNDO` handling.
- `source/blender/editors/object/object_transform.cc`: existing object operator registration patterns and undo flags.
- `source/creator/CMakeLists.txt`: Android creator target composition; editor implementation must remain in its own editor target.
