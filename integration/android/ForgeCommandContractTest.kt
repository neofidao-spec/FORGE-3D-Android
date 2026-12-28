package app.forge3d.bridge

/** Dependency-free contract tests; executed by the Kotlin CLI in CI. */
fun main() {
    val validId = "00000000-0000-4000-8000-000000000001"
    val validRequest = ForgeRequest(
        requestId = validId,
        sequence = 1L,
        command = ForgeCommand.RequestSceneSnapshot,
    )
    check(ForgeRequestValidator.validate(validRequest) == null)
    check(ForgeRequestValidator.validate(validRequest.copy(protocolVersion = 1)) == "UNSUPPORTED_VERSION")
    check(ForgeRequestValidator.validate(validRequest.copy(requestId = "not-a-uuid")) == "INVALID_ARGUMENT")
    check(ForgeRequestValidator.validate(validRequest.copy(sequence = 0L)) == "INVALID_ARGUMENT")
    check(
        ForgeRequestValidator.validate(
            validRequest.copy(sequence = 9_007_199_254_740_992L),
        ) == "INVALID_ARGUMENT",
    )

    // Undo/Redo are intentionally payload-free FCP commands. Validate both
    // the command and their complete request envelopes before JNI transport.
    check(ForgeCommandValidator.validate(ForgeCommand.Undo) == null)
    check(ForgeCommandValidator.validate(ForgeCommand.Redo) == null)
    check(
        ForgeRequestValidator.validate(
            ForgeRequest(requestId = validId, sequence = 2L, command = ForgeCommand.Undo),
        ) == null,
    )
    check(
        ForgeRequestValidator.validate(
            ForgeRequest(requestId = validId, sequence = 3L, command = ForgeCommand.Redo),
        ) == null,
    )

    check(ForgeCommandValidator.validate(ForgeCommand.SelectObject("Cube")) == null)
    check(ForgeCommandValidator.validate(ForgeCommand.SelectObject(" ")) == "INVALID_ARGUMENT")

    val validTransform = ForgeCommand.SetObjectTransform(
        objectId = "Cube",
        location = Vector3(0.0, 1.0, 2.0),
        rotationEuler = Vector3(0.0, 0.0, 1.5707963267948966),
        scale = Vector3(1.0, 1.0, 1.0),
    )
    check(ForgeCommandValidator.validate(validTransform) == null)
    check(
        ForgeCommandValidator.validate(
            validTransform.copy(location = Vector3(Double.POSITIVE_INFINITY, 0.0, 0.0)),
        ) == "INVALID_ARGUMENT",
    )
    check(
        ForgeCommandValidator.validate(
            validTransform.copy(location = Vector3(Float.MAX_VALUE.toDouble() * 2.0, 0.0, 0.0)),
        ) == "INVALID_ARGUMENT",
    )
    check(ForgeCommandValidator.validate(ForgeCommand.SaveProject("")) == "INVALID_ARGUMENT")
    check(ForgeCommandValidator.validate(ForgeCommand.SaveProject("/data/user/0/org.blender.blender/files/forge-projects/00000000-0000-4000-8000-000000000001/scene.blend")) == null)
    check(ForgeCommandValidator.validate(ForgeCommand.SaveProject("x".repeat(2049))) == "INVALID_ARGUMENT")
    println("FCP Kotlin contract tests passed")
}
