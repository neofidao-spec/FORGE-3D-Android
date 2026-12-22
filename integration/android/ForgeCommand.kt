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
    data object RequestSceneSnapshot : ForgeCommand
    data class SelectObject(val objectId: String) : ForgeCommand
    data class SetObjectTransform(
        val objectId: String,
        val location: Vector3,
        val rotationEuler: Vector3,
        val scale: Vector3,
    ) : ForgeCommand
    data object Undo : ForgeCommand
    data object Redo : ForgeCommand
    data class SaveProject(val documentToken: String) : ForgeCommand
    data class OpenProject(val documentToken: String) : ForgeCommand
}

data class Vector3(val x: Double, val y: Double, val z: Double) {
    fun isFinite(): Boolean = x.isFinite() && y.isFinite() && z.isFinite()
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
                !command.location.isFinite() ||
                    !command.rotationEuler.isFinite() ||
                    !command.scale.isFinite() -> "INVALID_ARGUMENT"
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
