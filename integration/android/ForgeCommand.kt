package app.forge3d.bridge

/**
 * Typed FORGE Command Protocol v0 models.
 *
 * These are transport-neutral DTOs. They intentionally contain no Blender
 * pointers, Android Views, Context objects, or executable script payloads.
 */
data class ForgeRequest<T : ForgeCommand>(
    val protocolVersion: Int = 0,
    val requestId: String,
    val sequence: Long,
    val command: T,
)

sealed interface ForgeCommand {
    object RequestSceneSnapshot : ForgeCommand
    data class SelectObject(val objectId: String) : ForgeCommand
    data class SetObjectTransform(
        val objectId: String,
        val location: Vector3,
        val rotationEuler: Vector3,
        val scale: Vector3,
    ) : ForgeCommand
    object Undo : ForgeCommand
    object Redo : ForgeCommand
    data class SaveProject(val documentToken: String) : ForgeCommand
    data class OpenProject(val documentToken: String) : ForgeCommand
}

data class Vector3(val x: Double, val y: Double, val z: Double) {
    fun isFinite(): Boolean = x.isFinite() && y.isFinite() && z.isFinite()

    /** Blender transform storage is float-based; reject values that overflow on conversion. */
    fun isFloatRepresentable(): Boolean {
        val limit = Float.MAX_VALUE.toDouble()
        return isFinite() && kotlin.math.abs(x) <= limit &&
            kotlin.math.abs(y) <= limit && kotlin.math.abs(z) <= limit
    }
}

enum class ForgeCommandStatus {
    ACCEPTED, SUCCEEDED, REJECTED, FAILED, CANCELLED
}

data class ForgeCommandResult(
    val protocolVersion: Int = 0,
    val requestId: String,
    val sequence: Long,
    val status: ForgeCommandStatus,
    val errorCode: String? = null,
    val message: String? = null,
    val sceneRevision: Long? = null,
)

data class ForgeObjectSnapshot(
    val objectId: String,
    val displayName: String,
    val objectType: String,
    val selected: Boolean,
    val location: Vector3,
    val rotationEuler: Vector3,
    val scale: Vector3,
)

data class ForgeSceneSnapshot(
    val sceneRevision: Long,
    val activeObjectId: String?,
    val objects: List<ForgeObjectSnapshot>,
)

/** Validates values before serialization or crossing JNI. */
object ForgeCommandValidator {
    fun validate(command: ForgeCommand): String? = when (command) {
        ForgeCommand.RequestSceneSnapshot,
        ForgeCommand.Undo,
        ForgeCommand.Redo -> null

        is ForgeCommand.SelectObject ->
            if (command.objectId.isBlank() || command.objectId.length > 128)
                "INVALID_ARGUMENT" else null

        is ForgeCommand.SetObjectTransform ->
            when {
                command.objectId.isBlank() || command.objectId.length > 128 ->
                    "INVALID_ARGUMENT"
                !command.location.isFloatRepresentable() ||
                    !command.rotationEuler.isFloatRepresentable() ||
                    !command.scale.isFloatRepresentable() -> "INVALID_ARGUMENT"
                else -> null
            }

        is ForgeCommand.SaveProject ->
            if (command.documentToken.isBlank() || command.documentToken.length > 2048)
                "INVALID_ARGUMENT" else null

        is ForgeCommand.OpenProject ->
            if (command.documentToken.isBlank() || command.documentToken.length > 2048)
                "INVALID_ARGUMENT" else null
    }
}


/** Validates the complete envelope before a request is serialized or sent to JNI. */
object ForgeRequestValidator {
    private val canonicalUuid = Regex(
        "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
    )

    fun validate(request: ForgeRequest<out ForgeCommand>): String? = when {
        request.protocolVersion != 0 -> "UNSUPPORTED_VERSION"
        !canonicalUuid.matches(request.requestId) -> "INVALID_ARGUMENT"
        request.sequence <= 0L || request.sequence > 9_007_199_254_740_991L -> "INVALID_ARGUMENT"
        else -> ForgeCommandValidator.validate(request.command)
    }
}
