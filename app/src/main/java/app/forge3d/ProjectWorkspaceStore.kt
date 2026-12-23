package app.forge3d

import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.util.Properties
import java.util.UUID

/**
 * App-private project catalog. Each import receives a stable opaque ID so two
 * documents with the same display name never overwrite one another.
 *
 * This class stages bytes only; it does not parse or validate Blender contents.
 */
internal class ProjectWorkspaceStore(private val root: File) {
    data class Project(
        val id: String,
        val displayName: String,
        val blendFile: File
    )

    fun importBlend(displayName: String, input: InputStream): Project {
        val normalizedName = normalizeDisplayName(displayName)
        if (!normalizedName.endsWith(".blend", ignoreCase = true)) {
            throw IOException("Only .blend documents can be staged")
        }
        if (!root.isDirectory && !root.mkdirs()) {
            throw IOException("Could not create project catalog")
        }

        val id = UUID.randomUUID().toString()
        val projectDirectory = File(root, id)
        if (!projectDirectory.mkdir()) throw IOException("Could not allocate project workspace")

        val stagedFile = File(projectDirectory, "project.blend")
        val temporaryFile = File(projectDirectory, "project.blend.importing")
        try {
            FileOutputStream(temporaryFile).use { output ->
                input.use { source -> source.copyTo(output) }
                output.flush()
                output.fd.sync()
            }
            if (!temporaryFile.isFile || temporaryFile.length() == 0L) {
                throw IOException("Selected project is empty")
            }
            if (!temporaryFile.renameTo(stagedFile)) {
                throw IOException("Could not commit staged project file")
            }

            val metadata = Properties().apply {
                setProperty("id", id)
                setProperty("displayName", normalizedName)
            }
            val metadataTemporary = File(projectDirectory, "project.properties.tmp")
            val metadataFile = File(projectDirectory, "project.properties")
            FileOutputStream(metadataTemporary).use { output ->
                metadata.store(output, "FORGE 3D project metadata")
                output.flush()
                output.fd.sync()
            }
            if (!metadataTemporary.renameTo(metadataFile)) {
                throw IOException("Could not commit project metadata")
            }
            return Project(id, normalizedName, stagedFile)
        } catch (error: Exception) {
            projectDirectory.deleteRecursively()
            throw error
        } finally {
            if (temporaryFile.exists()) temporaryFile.delete()
        }
    }

    /**
     * Replaces the private working copy only after the new stream has been fully
     * staged and synced. The previous file is retained until the commit succeeds.
     */
    fun replaceProjectContents(id: String, input: InputStream): Project {
        val project = find(id) ?: throw IOException("Project does not exist or is incomplete")
        val directory = project.blendFile.parentFile
        val temporaryFile = File(directory, "project.blend.saving")
        val backupFile = File(directory, "project.blend.previous")

        try {
            if (temporaryFile.exists() && !temporaryFile.delete()) {
                throw IOException("Could not clear interrupted save staging file")
            }
            if (backupFile.exists() && !backupFile.delete()) {
                throw IOException("Could not clear previous save recovery file")
            }

            FileOutputStream(temporaryFile).use { output ->
                input.use { source -> source.copyTo(output) }
                output.flush()
                output.fd.sync()
            }
            if (!temporaryFile.isFile || temporaryFile.length() == 0L) {
                throw IOException("Refusing to replace project with an empty file")
            }

            if (!project.blendFile.renameTo(backupFile)) {
                throw IOException("Could not protect the last known-good project")
            }
            if (!temporaryFile.renameTo(project.blendFile)) {
                if (!backupFile.renameTo(project.blendFile)) {
                    throw IOException("Save failed; previous project remains in recovery file")
                }
                throw IOException("Could not commit the staged project")
            }

            if (backupFile.exists()) backupFile.delete()
            return project
        } finally {
            if (temporaryFile.exists()) temporaryFile.delete()
            if (!project.blendFile.exists() && backupFile.exists()) {
                backupFile.renameTo(project.blendFile)
            }
        }
    }

    fun find(id: String): Project? {
        val parsedId = try {
            UUID.fromString(id).toString()
        } catch (_: IllegalArgumentException) {
            return null
        }
        val directory = File(root, parsedId)
        val metadataFile = File(directory, "project.properties")
        val blendFile = File(directory, "project.blend")
        if (!metadataFile.isFile || !blendFile.isFile || blendFile.length() == 0L) return null

        return try {
            val properties = Properties()
            metadataFile.inputStream().use { input -> properties.load(input) }
            val storedId = properties.getProperty("id") ?: return null
            val displayName = properties.getProperty("displayName") ?: return null
            if (storedId != parsedId || !displayName.endsWith(".blend", ignoreCase = true)) {
                return null
            }
            Project(parsedId, displayName, blendFile)
        } catch (_: Exception) {
            null
        }
    }

    private fun normalizeDisplayName(name: String): String {
        val leafName = name.substringAfterLast('/').substringAfterLast('\\')
        val safeName = leafName.replace(Regex("[^A-Za-z0-9._ -]"), "_")
            .trim()
            .trim('.')
            .take(120)
        return safeName.ifBlank { "project.blend" }
    }
}
