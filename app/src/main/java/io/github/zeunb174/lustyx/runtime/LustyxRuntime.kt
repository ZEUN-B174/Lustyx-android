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

data class CheckResult(
    val ok: Boolean,
    val errorType: String? = null,
    val errorLine: Int? = null,
    val errorMessage: String? = null,
)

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
    ): CheckResult = withContext(Dispatchers.IO) {
        ensureStarted(context)
        val raw = Python.getInstance()
            .getModule("android_runner")
            .callAttr("check_code", source, filename, lang)
            .toString()
        val json = JSONObject(raw)
        CheckResult(
            ok = json.optBoolean("ok", false),
            errorType = if (json.isNull("errorType")) null else json.optString("errorType"),
            errorLine = if (json.isNull("line")) null else json.optInt("line"),
            errorMessage = if (json.isNull("message")) null else json.optString("message"),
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
