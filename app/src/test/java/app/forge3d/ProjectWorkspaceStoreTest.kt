package app.forge3d

import java.io.ByteArrayInputStream
import java.io.File
import java.nio.file.Files
import java.io.ByteArrayOutputStream
import java.util.zip.GZIPOutputStream
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ProjectWorkspaceStoreTest {
    @Test
    fun importsSameDisplayNameIntoDistinctProjectIds() {
        withStore { store ->
            val first = store.importBlend("scene.blend", ByteArrayInputStream(blendBytes(1, 2, 3)))
            val second = store.importBlend("scene.blend", ByteArrayInputStream(blendBytes(4, 5, 6)))

            assertNotEquals(first.id, second.id)
            assertEquals("scene.blend", first.displayName)
            assertEquals(blendBytes(1, 2, 3).toList(), first.blendFile.readBytes().toList())
            assertEquals(blendBytes(4, 5, 6).toList(), second.blendFile.readBytes().toList())
        }
    }

    @Test
    fun acceptsGzipCompressedBlenderProjectsWithoutChangingStoredBytes() {
        withStore { store ->
            val original = blendBytes(8, 6, 4, 2)
            val compressedOutput = ByteArrayOutputStream()
            GZIPOutputStream(compressedOutput).use { it.write(original) }
            val compressed = compressedOutput.toByteArray()

            val imported = store.importBlend("compressed.blend", ByteArrayInputStream(compressed))
            assertEquals(compressed.toList(), imported.blendFile.readBytes().toList())
            assertEquals(imported.id, store.find(imported.id)?.id)
        }
    }

    @Test
    fun restoresProjectFromOpaqueId() {
        withStore { store ->
            val imported = store.importBlend("My Scene.blend", ByteArrayInputStream(blendBytes(7)))
            val restored = store.find(imported.id)

            assertEquals(imported.id, restored?.id)
            assertEquals(imported.displayName, restored?.displayName)
            assertTrue(restored?.blendFile?.isFile == true)
        }
    }

    @Test
    fun rejectsNonBlendAndEmptyDocuments() {
        withStore { store ->
            try {
                store.importBlend("notes.txt", ByteArrayInputStream(blendBytes(1)))
                throw AssertionError("Expected non-blend document to be rejected")
            } catch (_: java.io.IOException) {
                // Expected.
            }
            try {
                store.importBlend("empty.blend", ByteArrayInputStream(byteArrayOf()))
                throw AssertionError("Expected empty document to be rejected")
            } catch (_: java.io.IOException) {
                // Expected.
            }
            try {
                store.importBlend("renamed-image.blend", ByteArrayInputStream("not a blend".toByteArray()))
                throw AssertionError("Expected invalid Blender header to be rejected")
            } catch (_: java.io.IOException) {
                // Expected.
            }
            assertTrue(storeRoot.listFiles().orEmpty().isEmpty())
        }
    }

    @Test
    fun rejectsInvalidOrMissingProjectIds() {
        withStore { store ->
            assertNull(store.find("../escape"))
            assertNull(store.find("00000000-0000-0000-0000-000000000000"))
        }
    }


    @Test
    fun stripsPathComponentsFromImportedDisplayName() {
        withStore { store ->
            val imported = store.importBlend(
                "../../outside.blend",
                ByteArrayInputStream(blendBytes(9, 8))
            )
            assertEquals("outside.blend", imported.displayName)
            assertTrue(imported.blendFile.canonicalPath.startsWith(storeRoot.canonicalPath))
        }
    }

    @Test
    fun recoversLastKnownGoodProjectAfterInterruptedReplacement() {
        withStore { store ->
            val imported = store.importBlend("scene.blend", ByteArrayInputStream(blendBytes(2, 4, 6)))
            val backup = File(imported.blendFile.parentFile, "project.blend.previous")
            assertTrue(imported.blendFile.renameTo(backup))

            val recovered = store.find(imported.id)
            assertEquals(imported.id, recovered?.id)
            assertEquals(blendBytes(2, 4, 6).toList(), recovered?.blendFile?.readBytes()?.toList())
            assertTrue(!backup.exists())
        }
    }

    @Test
    fun refusesToRestoreProjectWhenWorkingCopyHeaderIsCorrupted() {
        withStore { store ->
            val imported = store.importBlend("scene.blend", ByteArrayInputStream(blendBytes(1, 3, 5)))
            imported.blendFile.writeText("not a Blender file")
            assertNull(store.find(imported.id))
        }
    }

    @Test
    fun rejectsProjectWhenMetadataIdentityDoesNotMatchDirectory() {
        withStore { store ->
            val imported = store.importBlend("scene.blend", ByteArrayInputStream(blendBytes(1)))
            val metadata = File(imported.blendFile.parentFile, "project.properties")
            metadata.writeText("id=00000000-0000-0000-0000-000000000000\ndisplayName=scene.blend\n")
            assertNull(store.find(imported.id))
        }
    }


    @Test
    fun replacesProjectContentsWithoutChangingProjectIdentity() {
        withStore { store ->
            val imported = store.importBlend("scene.blend", ByteArrayInputStream(blendBytes(1, 2)))
            val saved = store.replaceProjectContents(
                imported.id,
                ByteArrayInputStream(blendBytes(7, 8, 9))
            )

            assertEquals(imported.id, saved.id)
            assertEquals(imported.displayName, saved.displayName)
            assertEquals(blendBytes(7, 8, 9).toList(), saved.blendFile.readBytes().toList())
            assertNull(File(saved.blendFile.parentFile, "project.blend.previous").takeIf { it.exists() })
        }
    }

    @Test
    fun refusesInvalidReplacementAndPreservesLastKnownGoodProject() {
        withStore { store ->
            val imported = store.importBlend("scene.blend", ByteArrayInputStream(blendBytes(3, 4, 5)))
            try {
                store.replaceProjectContents(imported.id, ByteArrayInputStream("not a blend".toByteArray()))
                throw AssertionError("Expected invalid replacement header to be rejected")
            } catch (_: java.io.IOException) {
                // Expected.
            }
            assertEquals(blendBytes(3, 4, 5).toList(), imported.blendFile.readBytes().toList())
            assertTrue(store.find(imported.id) != null)
        }
    }

    @Test
    fun refusesEmptyReplacementAndPreservesLastKnownGoodProject() {
        withStore { store ->
            val imported = store.importBlend("scene.blend", ByteArrayInputStream(blendBytes(3, 4, 5)))
            try {
                store.replaceProjectContents(imported.id, ByteArrayInputStream(byteArrayOf()))
                throw AssertionError("Expected empty replacement to be rejected")
            } catch (_: java.io.IOException) {
                // Expected.
            }

            assertEquals(blendBytes(3, 4, 5).toList(), imported.blendFile.readBytes().toList())
            assertTrue(store.find(imported.id) != null)
        }
    }

    private fun blendBytes(vararg payload: Int): ByteArray =
        "BLENDER-v400".toByteArray(Charsets.US_ASCII) + payload.map { it.toByte() }.toByteArray()

    private lateinit var storeRoot: File

    private fun withStore(block: (ProjectWorkspaceStore) -> Unit) {
        val directory = Files.createTempDirectory("forge-project-test").toFile()
        storeRoot = File(directory, "projects")
        try {
            block(ProjectWorkspaceStore(storeRoot))
        } finally {
            directory.deleteRecursively()
        }
    }
}
