package app.forge3d

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import java.io.File
import java.io.IOException
import java.util.concurrent.Executors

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
    private lateinit var projectStore: ProjectWorkspaceStore
    private val documentIo = Executors.newSingleThreadExecutor()
    private val mainHandler = Handler(Looper.getMainLooper())
    private var activeProject: ProjectWorkspaceStore.Project? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        projectStore = ProjectWorkspaceStore(File(filesDir, "projects"))
        buildWorkspace()
        restoreLastProject()
    }

    override fun onDestroy() {
        documentIo.shutdownNow()
        super.onDestroy()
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
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        startActivityForResult(intent, REQUEST_OPEN)
    }

    private fun launchCreateDocument() {
        val current = activeProject
        if (current == null || !current.blendFile.isFile) {
            showStatus("Open a .blend project first. Save As does not create an empty or fake Blender file.")
            return
        }
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "application/octet-stream"
            putExtra(Intent.EXTRA_TITLE, current.displayName)
            addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        }
        startActivityForResult(intent, REQUEST_SAVE_AS)
    }

    @Deprecated("Uses the platform SAF result contract to keep this first module dependency-free.")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (resultCode != RESULT_OK) return
        val uri = data?.data ?: return

        val projectForExport = activeProject?.blendFile
        showStatus(if (requestCode == REQUEST_OPEN) "Importing project…" else "Preparing project copy…")
        documentIo.execute {
            try {
                when (requestCode) {
                    REQUEST_OPEN -> importProject(uri)
                    REQUEST_SAVE_AS -> exportProject(uri, projectForExport)
                }
            } catch (error: Exception) {
                mainHandler.post {
                    if (!isFinishing && !isDestroyed) {
                        showStatus("Document operation failed: ${error.message ?: error.javaClass.simpleName}")
                    }
                }
            }
        }
    }

    private fun importProject(uri: Uri) {
        val displayName = queryDisplayName(uri) ?: "project.blend"
        val input = contentResolver.openInputStream(uri)
            ?: throw IOException("Provider returned no readable stream")
        val project = input.use { projectStore.importBlend(displayName, it) }

        mainHandler.post {
            if (!isFinishing && !isDestroyed) {
                activeProject = project
                getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                    .putString(KEY_LAST_PROJECT_ID, project.id)
                    .apply()
                projectName.text = project.displayName
                showStatus(
                    "Staged ${project.blendFile.length()} bytes in private storage. " +
                        "Blender parsing, scene editing, and round-trip verification are not available yet."
                )
            }
        }
    }

    private fun exportProject(uri: Uri, source: File?) {
        val projectFile = source ?: throw IOException("No active project")
        if (!projectFile.isFile) throw IOException("Active project file is missing")
        contentResolver.openOutputStream(uri, "wt")?.use { output ->
            projectFile.inputStream().use { input -> input.copyTo(output) }
            output.flush()
        } ?: throw IOException("Provider returned no writable stream")
        mainHandler.post {
            if (!isFinishing && !isDestroyed) {
                showStatus("Saved a copy to the selected document provider. Reopen/round-trip verification is still pending.")
            }
        }
    }

    private fun restoreLastProject() {
        val id = getSharedPreferences(PREFS, MODE_PRIVATE)
            .getString(KEY_LAST_PROJECT_ID, null) ?: return
        val project = projectStore.find(id)
        if (project != null) {
            activeProject = project
            projectName.text = project.displayName
            showStatus("Restored private project workspace. Blender runtime is not connected.")
        } else {
            getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                .remove(KEY_LAST_PROJECT_ID)
                .apply()
            showStatus("The previous project workspace is missing or incomplete. Open the file again.")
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
        private const val KEY_LAST_PROJECT_ID = "last_project_id"
    }
}
