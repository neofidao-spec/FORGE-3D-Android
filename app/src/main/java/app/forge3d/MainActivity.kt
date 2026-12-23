package app.forge3d

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import java.io.File
import java.io.FileOutputStream
import java.io.IOException

/**
 * First Android shell and SAF boundary.
 *
 * This screen deliberately does not pretend to edit Blender scenes: the Blender
 * runtime is not yet connected to an Android editor module. It establishes safe
 * document acquisition and an app-private working copy without broad storage access.
 */
class MainActivity : Activity() {
    private lateinit var status: TextView
    private lateinit var projectName: TextView
    private var activeProject: File? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        buildWorkspace()
        restoreLastProject()
    }

    private fun buildWorkspace() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.TOP
            setPadding(dp(24), dp(28), dp(24), dp(24))
            setBackgroundColor(0xFF101318.toInt())
        }

        val brand = text("FORGE 3D", 26f, 0xFFF4F6F8.toInt(), true)
        root.addView(brand)
        root.addView(text("MOBILE CREATIVE STUDIO  /  FOUNDATION 0.1", 11f, 0xFF8E9AA8.toInt()))
        root.addView(space(28))
        root.addView(text("PROJECT", 11f, 0xFF8E9AA8.toInt(), true))
        projectName = text("No project opened", 18f, 0xFFF4F6F8.toInt(), true)
        root.addView(projectName)
        root.addView(space(18))

        root.addView(actionButton("OPEN BLENDER PROJECT", 0xFFB8D7FF.toInt()) {
            launchOpenDocument()
        })
        root.addView(space(10))
        root.addView(actionButton("SAVE AS…", 0xFF26313D.toInt()) {
            launchCreateDocument()
        })
        root.addView(space(28))

        root.addView(text("WORKSPACE STATUS", 11f, 0xFF8E9AA8.toInt(), true))
        status = text(
            "Storage foundation ready. Blender editing runtime is not connected yet.",
            14f,
            0xFFC4CCD5.toInt()
        )
        root.addView(status)
        root.addView(space(18))
        root.addView(text(
            "Files are copied into private app storage before use. No broad storage permission is requested.",
            12f,
            0xFF8E9AA8.toInt()
        ))
        setContentView(root)
    }

    private fun launchOpenDocument() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "*/*"
            putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("application/octet-stream", "application/x-blender"))
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)
        }
        startActivityForResult(intent, REQUEST_OPEN)
    }

    private fun launchCreateDocument() {
        val current = activeProject
        if (current == null || !current.isFile) {
            showStatus("Open a .blend project first. Save As does not create an empty or fake Blender file.")
            return
        }
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "application/octet-stream"
            putExtra(Intent.EXTRA_TITLE, current.name)
            addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)
        }
        startActivityForResult(intent, REQUEST_SAVE_AS)
    }

    @Deprecated("Uses the platform SAF result contract to keep this first module dependency-free.")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (resultCode != RESULT_OK) return
        val uri = data?.data ?: return

        try {
            val flags = data.flags and
                (Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            if (flags != 0) contentResolver.takePersistableUriPermission(uri, flags)

            when (requestCode) {
                REQUEST_OPEN -> importProject(uri)
                REQUEST_SAVE_AS -> exportProject(uri)
            }
        } catch (error: Exception) {
            showStatus("Document operation failed: ${error.message ?: error.javaClass.simpleName}")
        }
    }

    private fun importProject(uri: Uri) {
        val displayName = queryDisplayName(uri)?.takeIf { it.isNotBlank() } ?: "project.blend"
        if (!displayName.endsWith(".blend", ignoreCase = true)) {
            showStatus("Unsupported file: choose a .blend project.")
            return
        }

        val workspace = File(filesDir, "projects")
        if (!workspace.isDirectory && !workspace.mkdirs()) {
            throw IOException("Could not create the private project workspace")
        }

        val safeName = displayName.replace(Regex("[^A-Za-z0-9._-]"), "_")
            .take(120)
            .ifBlank { "project.blend" }
        val destination = File(workspace, safeName)
        val temporary = File(workspace, "${safeName}.importing")
        val backup = File(workspace, "${safeName}.previous")

        try {
            if (temporary.exists() && !temporary.delete()) {
                throw IOException("Could not clear an interrupted import file")
            }

            contentResolver.openInputStream(uri)?.use { input ->
                FileOutputStream(temporary).use { output ->
                    input.copyTo(output)
                    output.flush()
                    output.fd.sync()
                }
            } ?: throw IOException("Provider returned no readable stream")

            if (!temporary.isFile || temporary.length() == 0L) {
                throw IOException("Selected project is empty or could not be staged")
            }

            // Preserve the previous working copy until the new copy is safely in place.
            if (backup.exists() && !backup.delete()) {
                throw IOException("Could not clear a previous recovery file")
            }
            val hadPrevious = destination.exists()
            if (hadPrevious && !destination.renameTo(backup)) {
                throw IOException("Could not protect the previous working copy")
            }

            if (!temporary.renameTo(destination)) {
                if (hadPrevious && backup.exists() && !backup.renameTo(destination)) {
                    throw IOException("Import failed and the previous copy needs recovery")
                }
                throw IOException("Could not finalize the private working copy")
            }

            activeProject = destination
            getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                .putString(KEY_LAST_PROJECT, destination.name)
                .apply()
            projectName.text = destination.name
            showStatus(
                "Staged ${destination.length()} bytes in private storage. " +
                    "Blender parsing, scene editing, and round-trip verification are not available yet."
            )

            // The new copy is now committed; backup cleanup is best-effort.
            if (backup.exists()) backup.delete()
        } finally {
            if (temporary.exists()) temporary.delete()
            // Recover the previous copy if a failure happened between the two renames.
            if (!destination.exists() && backup.exists()) backup.renameTo(destination)
        }
    }

    private fun exportProject(uri: Uri) {
        val source = activeProject ?: throw IOException("No active project")
        contentResolver.openOutputStream(uri, "wt")?.use { output ->
            source.inputStream().use { input -> input.copyTo(output) }
        } ?: throw IOException("Provider returned no writable stream")
        showStatus("Saved a copy to the selected document provider. Reopen/round-trip verification is still pending.")
    }

    private fun restoreLastProject() {
        val name = getSharedPreferences(PREFS, MODE_PRIVATE).getString(KEY_LAST_PROJECT, null) ?: return
        val candidate = File(File(filesDir, "projects"), name)
        if (candidate.isFile) {
            activeProject = candidate
            projectName.text = candidate.name
            showStatus("Restored private working copy. Blender runtime is not connected.")
        }
    }

    private fun queryDisplayName(uri: Uri): String? {
        contentResolver.query(uri, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)
            ?.use { cursor ->
                if (cursor.moveToFirst()) return cursor.getString(0)
            }
        return null
    }

    private fun actionButton(label: String, color: Int, action: () -> Unit): Button =
        Button(this).apply {
            text = label
            setTextColor(if (color == 0xFFB8D7FF.toInt()) 0xFF101318.toInt() else 0xFFF4F6F8.toInt())
            setBackgroundColor(color)
            isAllCaps = false
            textSize = 14f
            setOnClickListener { action() }
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                dp(54)
            )
        }

    private fun text(value: String, size: Float, color: Int, bold: Boolean = false) =
        TextView(this).apply {
            text = value
            textSize = size
            setTextColor(color)
            if (bold) setTypeface(typeface, android.graphics.Typeface.BOLD)
        }

    private fun space(height: Int): View = View(this).apply {
        layoutParams = LinearLayout.LayoutParams(1, dp(height))
    }

    private fun showStatus(message: String) {
        status.text = message
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    companion object {
        private const val REQUEST_OPEN = 4101
        private const val REQUEST_SAVE_AS = 4102
        private const val PREFS = "forge_workspace"
        private const val KEY_LAST_PROJECT = "last_project_name"
    }
}
