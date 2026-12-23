package app.forge3d

import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.BufferedInputStream
import java.util.zip.GZIPInputStream
import java.util.Properties
import java.util.UUID

/**
 * App-private project catalog. Each import receives a stable opaque ID so two
 * documents with the same display name never overwrite one another.
 *
 * This class stages bytes only; it does not parse or validate Blender contents.
 */
internal class ProjectWorkspaceStore(private val root: File) {
    private companion object {
        const val BLEND_HEADER_SIZE = 12
    }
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
            validateBlendHeader(temporaryFile)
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
            validateBlendHeader(temporaryFile)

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
        val backupFile = File(directory, "project.blend.previous")
        if (!metadataFile.isFile) return null

        // Recover a save interrupted after the old project was moved aside.
        if (!blendFile.isFile && backupFile.isFile && !backupFile.renameTo(blendFile)) {
            return null
        }
        if (!blendFile.isFile) return null

        return try {
            validateBlendHeader(blendFile)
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

    /**
     * Checks Blender's fixed 12-byte file signature before accepting a staged
     * document. This rejects renamed arbitrary files; it is not a full parser or
     * a guarantee that Blender can read the complete project payload.
     */
    private fun validateBlendHeader(file: File) {
        if (!file.isFile || file.length() < BLEND_HEADER_SIZE) {
            throw IOException("Document is too small to contain a Blender project header")
        }
        val header = ByteArray(BLEND_HEADER_SIZE)
        BufferedInputStream(file.inputStream()).use { buffered ->
            buffered.mark(2)
            val first = buffered.read()
            val second = buffered.read()
            buffered.reset()
            val payload = if (first == 0x1f && second == 0x8b) {
                GZIPInputStream(buffered)
            } else {
                buffered
            }
            payload.use { input ->
                var offset = 0
                while (offset < header.size) {
                    val count = input.read(header, offset, header.size - offset)
                    if (count < 0) throw IOException("Incomplete Blender project header")
                    offset += count
                }
            }
        }

        val signature = String(header, 0, 7, Charsets.US_ASCII)
        val pointerSize = header[7].toInt().toChar()
        val byteOrder = header[8].toInt().toChar()
        val version = header.sliceArray(9..11)
        if (signature != "BLENDER" ||
            pointerSize !in charArrayOf('_', '-') ||
            byteOrder !in charArrayOf('v', 'V') ||
            version.any { it.toInt().toChar() !in '0'..'9' }
        ) {
            throw IOException("Selected document does not have a valid Blender .blend header")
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
