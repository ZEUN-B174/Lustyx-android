package io.github.zeunb174.lustyx.workspace

import android.content.Context
import org.json.JSONArray
import java.io.File

data class ExampleSpec(
    val id: String,
    val title: String,
    val subtitle: String,
    val entry: String,
    val files: Map<String, String>,
)

object WorkspaceManager {
    const val DEFAULT_STARTER_CODE = """invite "std/session"

foreplay {
    moan(m"Lustyx v{session.edition()} on {session.platform()}!")
    whisper("멀티스레드 partner 테스트 시작")

    touch worker = partner("Alili", () -> {
        touch total = 0
        caress i in 1 till 100 {
            total += i
        }
        climax total
    })

    touch result = worker.finish()
    moan(m"1..100 합계 = {result}")
} aftercare
"""

    const val NEW_FILE_TEMPLATE = """foreplay {
    moan("Hello, Lustyx!")
} aftercare
"""

    fun workspaceDir(context: Context): File {
        return File(context.applicationContext.filesDir, "workspace").apply {
            mkdirs()
        }
    }

    fun loadExamples(context: Context): List<ExampleSpec> {
        return try {
            val raw = context.applicationContext.assets.open("examples.json")
                .bufferedReader(Charsets.UTF_8)
                .use { it.readText() }
            val arr = JSONArray(raw)
            buildList {
                for (i in 0 until arr.length()) {
                    val obj = arr.getJSONObject(i)
                    val filesObj = obj.getJSONObject("files")
                    val filesMap = linkedMapOf<String, String>()
                    val keys = filesObj.keys()
                    while (keys.hasNext()) {
                        val key = keys.next()
                        filesMap[key] = filesObj.getString(key)
                    }
                    add(
                        ExampleSpec(
                            id = obj.getString("id"),
                            title = obj.getString("title"),
                            subtitle = obj.optString("subtitle", ""),
                            entry = obj.getString("entry"),
                            files = filesMap,
                        ),
                    )
                }
            }
        } catch (_: Exception) {
            emptyList()
        }
    }

    fun sanitizeFileName(raw: String, autoAddExtension: Boolean = true): String? {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) return null
        if (trimmed.contains('/') || trimmed.contains('\\') || trimmed.contains('\u0000')) return null
        if (trimmed == "." || trimmed.contains("..")) return null
        if (trimmed.startsWith('.')) return null
        return if (autoAddExtension && !trimmed.contains('.')) {
            "$trimmed.lx"
        } else {
            trimmed
        }
    }

    fun listFiles(context: Context): List<String> {
        val dir = workspaceDir(context)
        val entries = dir.listFiles()?.mapNotNull { if (it.isFile) it.name else null }.orEmpty()
        return entries.sortedWith(
            compareBy<String> { !it.endsWith(".lx", ignoreCase = true) }
                .thenBy { it.lowercase() },
        )
    }

    fun findInitialSavedFile(context: Context): String? {
        val lxFiles = listFiles(context).filter { it.endsWith(".lx", ignoreCase = true) }
        if (lxFiles.isEmpty()) return null
        return if ("main.lx" in lxFiles) "main.lx" else lxFiles.first()
    }

    fun readFile(context: Context, name: String): String {
        val target = File(workspaceDir(context), name)
        return if (target.isFile) target.readText(Charsets.UTF_8) else ""
    }

    fun readAllFiles(context: Context): Map<String, String> {
        val map = linkedMapOf<String, String>()
        for (name in listFiles(context)) {
            map[name] = readFile(context, name)
        }
        return map
    }

    fun nextUntitledName(existingFiles: List<String>): String {
        if ("untitled.lx" !in existingFiles) return "untitled.lx"
        var index = 2
        while ("untitled_$index.lx" in existingFiles) {
            index++
        }
        return "untitled_$index.lx"
    }

    fun writeFile(context: Context, name: String, content: String) {
        val dir = workspaceDir(context)
        val target = File(dir, name)
        target.parentFile?.mkdirs()
        target.writeText(content, Charsets.UTF_8)
    }

    fun deleteFile(context: Context, name: String): Boolean {
        val target = File(workspaceDir(context), name)
        return target.isFile && target.delete()
    }

    fun renameFile(context: Context, oldName: String, newName: String): Boolean {
        val safeNew = sanitizeFileName(newName) ?: return false
        if (safeNew == oldName) return true
        val dir = workspaceDir(context)
        val src = File(dir, oldName)
        val dst = File(dir, safeNew)
        return src.isFile && !dst.exists() && src.renameTo(dst)
    }
}
