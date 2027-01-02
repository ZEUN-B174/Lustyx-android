package io.github.zeunb174.lustyx.runtime

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File

enum class OutputKind {
    MOAN,
    WHIMPER,
    WHISPER,
    WARNING,
    ERROR,
    SYSTEM,
}

data class OutputEntry(
    val kind: OutputKind,
    val text: String,
)

data class RuntimeInfo(
    val lustyxVersion: String,
    val pythonVersion: String,
    val platform: String,
)

enum class DiagnosticSeverity {
    ERROR,
    WARNING,
}

data class DiagnosticQuickFix(
    val title: String,
    val replaceStart: Int,
    val replaceEnd: Int,
    val replaceText: String,
)

data class DiagnosticItem(
    val severity: DiagnosticSeverity,
    val code: String,
    val errorType: String,
    val line: Int,
    val column: Int,
    val endLine: Int,
    val endColumn: Int,
    val startOffset: Int,
    val endOffset: Int,
    val message: String,
    val quickFix: DiagnosticQuickFix? = null,
)

data class CheckResult(
    val ok: Boolean,
    val errorType: String? = null,
    val errorLine: Int? = null,
    val errorMessage: String? = null,
    val diagnostics: List<DiagnosticItem> = emptyList(),
) {
    val errorCount: Int get() = diagnostics.count { it.severity == DiagnosticSeverity.ERROR }
    val warningCount: Int get() = diagnostics.count { it.severity == DiagnosticSeverity.WARNING }
}

data class RunResult(
    val ok: Boolean,
    val exitCode: Int,
    val elapsedMs: Double,
    val errorType: String? = null,
    val errorLine: Int? = null,
    val errorMessage: String? = null,
)

interface EventCallback {
    fun onEvent(kind: String, text: String)
}

interface SwallowCallback {
    fun onSwallow(prompt: String): String?
}

object LustyxRuntime {
    private val startLock = Any()

    fun ensureStarted(context: Context) {
        synchronized(startLock) {
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(context.applicationContext))
            }
        }
    }

    suspend fun getRuntimeInfo(context: Context): RuntimeInfo = withContext(Dispatchers.IO) {
        ensureStarted(context)
        val raw = Python.getInstance()
            .getModule("android_runner")
            .callAttr("get_runtime_info")
            .toString()
        val json = JSONObject(raw)
        RuntimeInfo(
            lustyxVersion = json.optString("version", "?"),
            pythonVersion = json.optString("pythonVersion", "?"),
            platform = json.optString("platform", "android"),
        )
    }

    suspend fun checkCode(
        context: Context,
        source: String,
        filename: String = "main.lx",
        lang: String = "ko",
        workspaceFiles: Map<String, String>? = null,
    ): CheckResult = withContext(Dispatchers.IO) {
        ensureStarted(context)
        val filesJson = if (!workspaceFiles.isNullOrEmpty()) {
            JSONObject().apply {
                for ((name, content) in workspaceFiles) {
                    put(name, content)
                }
            }.toString()
        } else {
            ""
        }
        val raw = Python.getInstance()
            .getModule("android_runner")
            .callAttr("check_code", source, filename, lang, filesJson)
            .toString()
        val json = JSONObject(raw)
        val diagArr = json.optJSONArray("diagnostics")
        val diagnostics = buildList {
            if (diagArr != null) {
                for (i in 0 until diagArr.length()) {
                    val obj = diagArr.optJSONObject(i) ?: continue
                    val sev = if (obj.optString("severity") == "warning") {
                        DiagnosticSeverity.WARNING
                    } else {
                        DiagnosticSeverity.ERROR
                    }
                    val qfObj = obj.optJSONObject("quickFix")
                    val qf = if (qfObj != null) {
                        DiagnosticQuickFix(
                            title = qfObj.optString("title"),
                            replaceStart = qfObj.optInt("replaceStart"),
                            replaceEnd = qfObj.optInt("replaceEnd"),
                            replaceText = qfObj.optString("replaceText"),
                        )
                    } else {
                        null
                    }
                    add(
                        DiagnosticItem(
                            severity = sev,
                            code = obj.optString("code", "syntax-error"),
                            errorType = obj.optString("errorType", "LustSyntaxError"),
                            line = obj.optInt("line", 1),
                            column = obj.optInt("column", 0),
                            endLine = obj.optInt("endLine", obj.optInt("line", 1)),
                            endColumn = obj.optInt("endColumn", obj.optInt("column", 0)),
                            startOffset = obj.optInt("startOffset", 0),
                            endOffset = obj.optInt("endOffset", 0),
                            message = obj.optString("message", ""),
                            quickFix = qf,
                        ),
                    )
                }
            }
        }
        CheckResult(
            ok = json.optBoolean("ok", false),
            errorType = if (json.isNull("errorType")) null else json.optString("errorType"),
            errorLine = if (json.isNull("line")) null else json.optInt("line"),
            errorMessage = if (json.isNull("message")) null else json.optString("message"),
            diagnostics = diagnostics,
        )
    }

    suspend fun runCode(
        context: Context,
        source: String,
        entryFilename: String = "main.lx",
        debug: Boolean = true,
        lang: String = "ko",
        onEvent: (OutputEntry) -> Unit,
        onSwallow: (String) -> String?,
    ): RunResult = withContext(Dispatchers.IO) {
        ensureStarted(context)
        val workspaceDir = File(context.applicationContext.filesDir, "workspace").apply {
            mkdirs()
        }

        val eventBridge = object : EventCallback {
            override fun onEvent(kind: String, text: String) {
                val mapped = when (kind) {
                    "moan" -> OutputKind.MOAN
                    "whimper" -> OutputKind.WHIMPER
                    "whisper" -> OutputKind.WHISPER
                    "warning" -> OutputKind.WARNING
                    "error" -> OutputKind.ERROR
                    else -> OutputKind.SYSTEM
                }
                onEvent(OutputEntry(mapped, text))
            }
        }

        val swallowBridge = object : SwallowCallback {
            override fun onSwallow(prompt: String): String? = onSwallow(prompt)
        }

        val raw = Python.getInstance()
            .getModule("android_runner")
            .callAttr(
                "run_code",
                source,
                workspaceDir.absolutePath,
                entryFilename,
                debug,
                lang,
                eventBridge,
                swallowBridge,
            )
            .toString()

        val json = JSONObject(raw)
        RunResult(
            ok = json.optBoolean("ok", false),
            exitCode = json.optInt("exitCode", 1),
            elapsedMs = json.optDouble("elapsedMs", 0.0),
            errorType = if (json.isNull("errorType")) null else json.optString("errorType"),
            errorLine = if (json.isNull("line")) null else json.optInt("line"),
            errorMessage = if (json.isNull("message")) null else json.optString("message"),
        )
    }

    suspend fun runSandboxFiles(
        context: Context,
        files: Map<String, String>,
        entryFilename: String,
        debug: Boolean = true,
        lang: String = "ko",
        onEvent: (OutputEntry) -> Unit,
        onSwallow: (String) -> String?,
    ): RunResult = withContext(Dispatchers.IO) {
        ensureStarted(context)
        val sandboxDir = File(context.applicationContext.cacheDir, "run_sandbox")

        val filesJson = JSONObject().apply {
            for ((name, content) in files) {
                put(name, content)
            }
        }.toString()

        val eventBridge = object : EventCallback {
            override fun onEvent(kind: String, text: String) {
                val mapped = when (kind) {
                    "moan" -> OutputKind.MOAN
                    "whimper" -> OutputKind.WHIMPER
                    "whisper" -> OutputKind.WHISPER
                    "warning" -> OutputKind.WARNING
                    "error" -> OutputKind.ERROR
                    else -> OutputKind.SYSTEM
                }
                onEvent(OutputEntry(mapped, text))
            }
        }

        val swallowBridge = object : SwallowCallback {
            override fun onSwallow(prompt: String): String? = onSwallow(prompt)
        }

        val raw = Python.getInstance()
            .getModule("android_runner")
            .callAttr(
                "run_workspace_code",
                filesJson,
                sandboxDir.absolutePath,
                entryFilename,
                debug,
                lang,
                eventBridge,
                swallowBridge,
            )
            .toString()

        val json = JSONObject(raw)
        RunResult(
            ok = json.optBoolean("ok", false),
            exitCode = json.optInt("exitCode", 1),
            elapsedMs = json.optDouble("elapsedMs", 0.0),
            errorType = if (json.isNull("errorType")) null else json.optString("errorType"),
            errorLine = if (json.isNull("line")) null else json.optInt("line"),
            errorMessage = if (json.isNull("message")) null else json.optString("message"),
        )
    }
}
