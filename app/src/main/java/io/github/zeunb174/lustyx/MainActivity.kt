package io.github.zeunb174.lustyx

import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CheckCircleOutline
import androidx.compose.material.icons.filled.Code
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Save
import androidx.compose.material.icons.filled.Terminal
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.zeunb174.lustyx.editor.LustyxCodeEditor
import io.github.zeunb174.lustyx.editor.LustyxEditorController
import io.github.zeunb174.lustyx.runtime.DiagnosticItem
import io.github.zeunb174.lustyx.runtime.DiagnosticSeverity
import io.github.zeunb174.lustyx.runtime.LustyxRuntime
import io.github.zeunb174.lustyx.runtime.OutputEntry
import io.github.zeunb174.lustyx.runtime.OutputKind
import io.github.zeunb174.lustyx.runtime.RunResult
import io.github.zeunb174.lustyx.runtime.RuntimeInfo
import io.github.zeunb174.lustyx.ui.ConsoleScreen
import io.github.zeunb174.lustyx.ui.DiagnosticsBar
import io.github.zeunb174.lustyx.ui.QuickInputBar
import io.github.zeunb174.lustyx.ui.WorkspaceDrawer
import io.github.zeunb174.lustyx.ui.theme.JetBrainsMonoFamily
import io.github.zeunb174.lustyx.ui.theme.LustyxTheme
import io.github.zeunb174.lustyx.ui.theme.VelvetAccent
import io.github.zeunb174.lustyx.ui.theme.VelvetAccentInk
import io.github.zeunb174.lustyx.ui.theme.VelvetBg
import io.github.zeunb174.lustyx.ui.theme.VelvetBorder
import io.github.zeunb174.lustyx.ui.theme.VelvetChrome
import io.github.zeunb174.lustyx.ui.theme.VelvetError
import io.github.zeunb174.lustyx.ui.theme.VelvetHairline
import io.github.zeunb174.lustyx.ui.theme.VelvetMuted
import io.github.zeunb174.lustyx.ui.theme.VelvetSecondary
import io.github.zeunb174.lustyx.ui.theme.VelvetSuccess
import io.github.zeunb174.lustyx.ui.theme.VelvetSurface
import io.github.zeunb174.lustyx.ui.theme.VelvetSurfaceVariant
import io.github.zeunb174.lustyx.ui.theme.VelvetText
import io.github.zeunb174.lustyx.ui.theme.VelvetWarn
import io.github.zeunb174.lustyx.workspace.ExampleSpec
import io.github.zeunb174.lustyx.workspace.WorkspaceManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.concurrent.CountDownLatch
import java.util.concurrent.atomic.AtomicReference

private enum class IdeTab {
    CODE,
    CONSOLE,
}

private enum class SessionKind {
    SAVED,
    DRAFT,
    EXAMPLE,
}

private class PendingSwallow(val prompt: String) {
    val latch = CountDownLatch(1)
    val value = AtomicReference<String?>(null)

    fun submit(input: String?) {
        value.set(input)
        latch.countDown()
    }
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            LustyxTheme {
                LustyxIdeScreen()
            }
        }
    }
}

@Composable
private fun LustyxIdeScreen() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val drawerState = rememberDrawerState(DrawerValue.Closed)
    val snackbarHostState = remember { SnackbarHostState() }
    val editorController = remember { LustyxEditorController() }

    val examples = remember { WorkspaceManager.loadExamples(context) }
    val initialSavedFile = remember { WorkspaceManager.findInitialSavedFile(context) }
    val initialText = remember {
        if (initialSavedFile != null) {
            WorkspaceManager.readFile(context, initialSavedFile)
        } else {
            WorkspaceManager.DEFAULT_STARTER_CODE
        }
    }

    var files by remember { mutableStateOf(WorkspaceManager.listFiles(context)) }
    var activeFile by remember { mutableStateOf(initialSavedFile ?: "untitled.lx") }
    var sessionKind by remember {
        mutableStateOf(if (initialSavedFile != null) SessionKind.SAVED else SessionKind.DRAFT)
    }
    var activeExampleId by remember { mutableStateOf<String?>(null) }
    var activeExampleTitle by remember { mutableStateOf<String?>(null) }
    var exampleBuffers by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
    var isModified by remember { mutableStateOf(false) }
    var activeTab by remember { mutableStateOf(IdeTab.CODE) }

    var runtimeInfo by remember { mutableStateOf<RuntimeInfo?>(null) }
    var runtimeError by remember { mutableStateOf<String?>(null) }
    var isRunning by remember { mutableStateOf(false) }
    var isChecking by remember { mutableStateOf(false) }
    var lastResult by remember { mutableStateOf<RunResult?>(null) }
    val outputs = remember { mutableStateListOf<OutputEntry>() }

    var diagnostics by remember { mutableStateOf<List<DiagnosticItem>>(emptyList()) }
    var showDiagnosticsPanel by remember { mutableStateOf(false) }
    var hasCheckedCurrent by remember { mutableStateOf(false) }
    var contentVersion by remember { mutableIntStateOf(0) }

    var pendingSwallow by remember { mutableStateOf<PendingSwallow?>(null) }

    // Explicit save / navigation confirmation dialogs
    var pendingNavAction by remember { mutableStateOf<(() -> Unit)?>(null) }
    var postSaveAction by remember { mutableStateOf<(() -> Unit)?>(null) }
    var showSaveAsDialog by remember { mutableStateOf(false) }
    var saveAsName by remember { mutableStateOf("") }
    var showSaveExampleDialog by remember { mutableStateOf(false) }
    var renameTarget by remember { mutableStateOf<String?>(null) }
    var renameInput by remember { mutableStateOf("") }
    var deleteTarget by remember { mutableStateOf<String?>(null) }
    var showExitWarningDialog by remember { mutableStateOf(false) }

    BackHandler(enabled = activeTab == IdeTab.CONSOLE) {
        activeTab = IdeTab.CODE
    }

    BackHandler(enabled = (activeTab == IdeTab.CODE) && isModified) {
        showExitWarningDialog = true
    }

    fun showMessage(text: String) {
        scope.launch {
            snackbarHostState.currentSnackbarData?.dismiss()
            snackbarHostState.showSnackbar(text)
        }
    }

    fun buildWorkspaceSnapshot(codeSnapshot: String, targetFile: String = activeFile): Map<String, String> {
        return if (sessionKind == SessionKind.EXAMPLE) {
            LinkedHashMap(exampleBuffers).apply {
                this[targetFile] = codeSnapshot
            }
        } else {
            LinkedHashMap(WorkspaceManager.readAllFiles(context)).apply {
                this[targetFile] = codeSnapshot
            }
        }
    }

    fun applyDiagnosticsResult(items: List<DiagnosticItem>) {
        diagnostics = items
        hasCheckedCurrent = true
        if (items.isEmpty()) {
            showDiagnosticsPanel = false
        }
        editorController.setDiagnostics(items) {
            isModified = true
            contentVersion++
        }
    }

    fun clearDiagnosticsState() {
        diagnostics = emptyList()
        hasCheckedCurrent = false
        showDiagnosticsPanel = false
        editorController.clearDiagnostics()
    }

    fun refreshFiles() {
        files = WorkspaceManager.listFiles(context)
    }

    fun syncCurrentExampleBuffer(): Map<String, String> {
        if (sessionKind != SessionKind.EXAMPLE) return exampleBuffers
        val updated = LinkedHashMap(exampleBuffers)
        updated[activeFile] = editorController.getText()
        exampleBuffers = updated
        return updated
    }

    fun saveSavedFileDirect(): String {
        val content = editorController.getText()
        WorkspaceManager.writeFile(context, activeFile, content)
        refreshFiles()
        isModified = false
        showMessage("$activeFile 저장됨")
        return content
    }

    fun saveAllExampleBuffers() {
        val synced = syncCurrentExampleBuffer()
        for ((name, content) in synced) {
            WorkspaceManager.writeFile(context, name, content)
        }
        refreshFiles()
        val count = synced.size
        sessionKind = SessionKind.SAVED
        activeExampleId = null
        activeExampleTitle = null
        exampleBuffers = emptyMap()
        isModified = false
        showMessage("${count}개 파일 저장됨")
    }

    fun requestExplicitSave(afterSave: (() -> Unit)? = null) {
        when {
            sessionKind == SessionKind.SAVED -> {
                saveSavedFileDirect()
                afterSave?.invoke()
            }
            sessionKind == SessionKind.EXAMPLE && exampleBuffers.size > 1 -> {
                postSaveAction = afterSave
                showSaveExampleDialog = true
            }
            else -> {
                postSaveAction = afterSave
                saveAsName = activeFile
                showSaveAsDialog = true
            }
        }
    }

    fun runWithUnsavedGuard(action: () -> Unit) {
        if (isModified) {
            pendingNavAction = action
        } else {
            action()
        }
    }

    fun openSavedFile(targetName: String) {
        if (sessionKind == SessionKind.SAVED && targetName == activeFile) {
            activeTab = IdeTab.CODE
            return
        }
        runWithUnsavedGuard {
            val content = WorkspaceManager.readFile(context, targetName)
            sessionKind = SessionKind.SAVED
            activeExampleId = null
            activeExampleTitle = null
            exampleBuffers = emptyMap()
            activeFile = targetName
            clearDiagnosticsState()
            editorController.setText(content)
            isModified = false
            contentVersion++
            activeTab = IdeTab.CODE
        }
    }

    fun openDraft() {
        runWithUnsavedGuard {
            val draftName = WorkspaceManager.nextUntitledName(files)
            sessionKind = SessionKind.DRAFT
            activeExampleId = null
            activeExampleTitle = null
            exampleBuffers = emptyMap()
            activeFile = draftName
            clearDiagnosticsState()
            editorController.setText(WorkspaceManager.NEW_FILE_TEMPLATE)
            isModified = false
            contentVersion++
            activeTab = IdeTab.CODE
            scope.launch { drawerState.close() }
        }
    }

    fun openExample(example: ExampleSpec) {
        runWithUnsavedGuard {
            val buffers = LinkedHashMap(example.files)
            val entry = example.entry
            sessionKind = SessionKind.EXAMPLE
            activeExampleId = example.id
            activeExampleTitle = example.title
            exampleBuffers = buffers
            activeFile = entry
            clearDiagnosticsState()
            editorController.setText(buffers[entry].orEmpty())
            isModified = false
            contentVersion++
            lastResult = null
            outputs.clear()
            activeTab = IdeTab.CODE
            scope.launch { drawerState.close() }
            showMessage("예제 불러옴 (미저장): ${example.title}")
        }
    }

    fun switchExampleTab(tabName: String) {
        if (tabName == activeFile || sessionKind != SessionKind.EXAMPLE) return
        val synced = syncCurrentExampleBuffer()
        activeFile = tabName
        clearDiagnosticsState()
        editorController.setText(synced[tabName].orEmpty())
        contentVersion++
        activeTab = IdeTab.CODE
    }

    fun copyConsoleOutput() {
        if (outputs.isEmpty()) return
        val combined = outputs.joinToString("\n") { entry ->
            when (entry.kind) {
                OutputKind.MOAN -> entry.text
                OutputKind.WHIMPER -> "[whimper] ${entry.text}"
                OutputKind.WHISPER -> "[whisper] ${entry.text}"
                OutputKind.WARNING -> "[warn] ${entry.text}"
                OutputKind.ERROR -> "[error] ${entry.text}"
                OutputKind.SYSTEM -> entry.text
            }
        }
        val clipboard = context.getSystemService(ClipboardManager::class.java)
        clipboard?.setPrimaryClip(ClipData.newPlainText("Lustyx Console", combined))
        showMessage("콘솔 출력 복사됨")
    }

    fun jumpToEditorLine(line: Int) {
        activeTab = IdeTab.CODE
        editorController.setVisible(true)
        editorController.jumpToLine(line)
    }

    LaunchedEffect(Unit) {
        try {
            runtimeInfo = LustyxRuntime.getRuntimeInfo(context)
        } catch (t: Throwable) {
            runtimeError = t.message ?: t::class.java.simpleName
        }
    }

    LaunchedEffect(contentVersion, activeFile, sessionKind, runtimeInfo, isRunning) {
        if (runtimeInfo == null || isRunning) return@LaunchedEffect
        delay(350)
        val fileSnapshot = activeFile
        val codeSnapshot = editorController.getText()
        val wsSnapshot = buildWorkspaceSnapshot(codeSnapshot, fileSnapshot)
        try {
            val res = LustyxRuntime.checkCode(
                context = context,
                source = codeSnapshot,
                filename = fileSnapshot,
                workspaceFiles = wsSnapshot,
            )
            if (activeFile == fileSnapshot && editorController.getText() == codeSnapshot) {
                applyDiagnosticsResult(res.diagnostics)
            }
        } catch (_: Throwable) {
            // Silent on background live check; explicit check button surfaces errors
        }
    }

    // Exit unsaved warning dialog
    if (showExitWarningDialog) {
        AlertDialog(
            onDismissRequest = { showExitWarningDialog = false },
            containerColor = VelvetSurface,
            titleContentColor = VelvetText,
            textContentColor = VelvetText,
            title = { Text("저장하지 않고 나갈까요?") },
            text = {
                Text(
                    text = "'$activeFile'에 저장되지 않은 변경사항이 있습니다.",
                    color = VelvetText,
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        showExitWarningDialog = false
                        requestExplicitSave { (context as? Activity)?.finish() }
                    },
                    colors = ButtonDefaults.buttonColors(
                        containerColor = VelvetAccent,
                        contentColor = VelvetAccentInk,
                    ),
                ) {
                    Text("저장 후 종료", fontWeight = FontWeight.SemiBold)
                }
            },
            dismissButton = {
                Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    TextButton(
                        onClick = {
                            showExitWarningDialog = false
                            (context as? Activity)?.finish()
                        },
                    ) {
                        Text("종료", color = VelvetError)
                    }
                    TextButton(onClick = { showExitWarningDialog = false }) {
                        Text("취소", color = VelvetMuted)
                    }
                }
            },
        )
    }

    // Unsaved changes confirmation dialog (3 buttons: 저장 후 이동 / 버리고 이동 / 취소)
    pendingNavAction?.let { action ->
        AlertDialog(
            onDismissRequest = { pendingNavAction = null },
            containerColor = VelvetSurface,
            titleContentColor = VelvetText,
            textContentColor = VelvetText,
            title = { Text("저장되지 않은 변경사항") },
            text = {
                Text(
                    text = "'$activeFile'에 저장되지 않은 내용이 있습니다. 어떻게 할까요?",
                    color = VelvetText,
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        pendingNavAction = null
                        requestExplicitSave(afterSave = action)
                    },
                    colors = ButtonDefaults.buttonColors(
                        containerColor = VelvetAccent,
                        contentColor = VelvetAccentInk,
                    ),
                ) {
                    Text("저장 후 이동", fontWeight = FontWeight.SemiBold)
                }
            },
            dismissButton = {
                Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    TextButton(
                        onClick = {
                            pendingNavAction = null
                            action()
                        },
                    ) {
                        Text("버리고 이동", color = VelvetError)
                    }
                    TextButton(onClick = { pendingNavAction = null }) {
                        Text("취소", color = VelvetMuted)
                    }
                }
            },
        )
    }

    // Save As dialog (for DRAFT or single-file EXAMPLE)
    if (showSaveAsDialog) {
        val candidateSafe = WorkspaceManager.sanitizeFileName(saveAsName)
        val willOverwrite = candidateSafe != null && candidateSafe in files
        AlertDialog(
            onDismissRequest = {
                showSaveAsDialog = false
                postSaveAction = null
            },
            containerColor = VelvetSurface,
            titleContentColor = VelvetText,
            textContentColor = VelvetText,
            title = { Text("파일 저장") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = saveAsName,
                        onValueChange = { saveAsName = it },
                        singleLine = true,
                        label = { Text("저장할 파일 이름 (예: my_app.lx)", color = VelvetMuted) },
                        modifier = Modifier.fillMaxWidth(),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = VelvetAccent,
                            unfocusedBorderColor = VelvetBorder,
                            focusedTextColor = VelvetText,
                            unfocusedTextColor = VelvetText,
                            cursorColor = VelvetAccent,
                        ),
                    )
                    if (willOverwrite) {
                        Text(
                            text = "같은 이름의 파일('$candidateSafe')이 있어 덮어씁니다.",
                            color = VelvetWarn,
                            fontSize = 11.5.sp,
                        )
                    }
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        val safe = WorkspaceManager.sanitizeFileName(saveAsName)
                        if (safe == null) {
                            showMessage("올바른 파일 이름을 입력하세요.")
                            return@Button
                        }
                        val content = editorController.getText()
                        WorkspaceManager.writeFile(context, safe, content)
                        refreshFiles()
                        sessionKind = SessionKind.SAVED
                        activeExampleId = null
                        activeExampleTitle = null
                        exampleBuffers = emptyMap()
                        activeFile = safe
                        isModified = false
                        val next = postSaveAction
                        postSaveAction = null
                        showSaveAsDialog = false
                        showMessage("$safe 저장됨")
                        next?.invoke()
                    },
                    colors = ButtonDefaults.buttonColors(
                        containerColor = VelvetAccent,
                        contentColor = VelvetAccentInk,
                    ),
                ) {
                    Text(if (willOverwrite) "덮어쓰기" else "저장", fontWeight = FontWeight.SemiBold)
                }
            },
            dismissButton = {
                TextButton(
                    onClick = {
                        showSaveAsDialog = false
                        postSaveAction = null
                    },
                ) {
                    Text("취소", color = VelvetMuted)
                }
            },
        )
    }

    // Save Multi-File Example dialog
    if (showSaveExampleDialog) {
        val exNames = exampleBuffers.keys.toList()
        val overlapping = exNames.filter { it in files }
        AlertDialog(
            onDismissRequest = {
                showSaveExampleDialog = false
                postSaveAction = null
            },
            containerColor = VelvetSurface,
            titleContentColor = VelvetText,
            textContentColor = VelvetText,
            title = { Text("예제 파일 저장") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        text = "${activeExampleTitle ?: "예제"}의 파일 ${exNames.size}개를 '내 파일'에 저장할까요?",
                        color = VelvetText,
                    )
                    Text(
                        text = exNames.joinToString(", "),
                        fontFamily = JetBrainsMonoFamily,
                        fontSize = 12.sp,
                        color = VelvetSecondary,
                    )
                    if (overlapping.isNotEmpty()) {
                        Text(
                            text = "기존 파일 덮어씀: ${overlapping.joinToString(", ")}",
                            color = VelvetWarn,
                            fontSize = 11.5.sp,
                        )
                    }
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        saveAllExampleBuffers()
                        val next = postSaveAction
                        postSaveAction = null
                        showSaveExampleDialog = false
                        next?.invoke()
                    },
                    colors = ButtonDefaults.buttonColors(
                        containerColor = VelvetAccent,
                        contentColor = VelvetAccentInk,
                    ),
                ) {
                    Text("모두 저장", fontWeight = FontWeight.SemiBold)
                }
            },
            dismissButton = {
                TextButton(
                    onClick = {
                        showSaveExampleDialog = false
                        postSaveAction = null
                    },
                ) {
                    Text("취소", color = VelvetMuted)
                }
            },
        )
    }

    // Rename File dialog
    renameTarget?.let { target ->
        AlertDialog(
            onDismissRequest = { renameTarget = null },
            containerColor = VelvetSurface,
            titleContentColor = VelvetText,
            textContentColor = VelvetText,
            title = { Text("파일 이름 변경") },
            text = {
                OutlinedTextField(
                    value = renameInput,
                    onValueChange = { renameInput = it },
                    singleLine = true,
                    label = { Text("새 파일 이름", color = VelvetMuted) },
                    modifier = Modifier.fillMaxWidth(),
                    colors = OutlinedTextFieldDefaults.colors(
                        focusedBorderColor = VelvetAccent,
                        unfocusedBorderColor = VelvetBorder,
                        focusedTextColor = VelvetText,
                        unfocusedTextColor = VelvetText,
                        cursorColor = VelvetAccent,
                    ),
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        val safe = WorkspaceManager.sanitizeFileName(renameInput)
                        if (safe == null) {
                            showMessage("올바른 파일 이름을 입력하세요.")
                            return@Button
                        }
                        if (sessionKind == SessionKind.SAVED && target == activeFile && isModified) {
                            WorkspaceManager.writeFile(context, target, editorController.getText())
                            isModified = false
                        }
                        val ok = WorkspaceManager.renameFile(context, target, safe)
                        if (!ok) {
                            showMessage("이름 변경 실패 (중복되거나 잘못된 이름)")
                            return@Button
                        }
                        if (sessionKind == SessionKind.SAVED && target == activeFile) {
                            activeFile = safe
                        }
                        refreshFiles()
                        renameTarget = null
                        showMessage("$target → $safe")
                    },
                    colors = ButtonDefaults.buttonColors(
                        containerColor = VelvetAccent,
                        contentColor = VelvetAccentInk,
                    ),
                ) {
                    Text("변경", fontWeight = FontWeight.SemiBold)
                }
            },
            dismissButton = {
                TextButton(onClick = { renameTarget = null }) {
                    Text("취소", color = VelvetMuted)
                }
            },
        )
    }

    // Delete File confirmation dialog
    deleteTarget?.let { target ->
        AlertDialog(
            onDismissRequest = { deleteTarget = null },
            containerColor = VelvetSurface,
            titleContentColor = VelvetText,
            textContentColor = VelvetText,
            title = { Text("파일 삭제") },
            text = { Text("'$target' 파일을 삭제할까요?", color = VelvetText) },
            confirmButton = {
                Button(
                    onClick = {
                        val deleted = WorkspaceManager.deleteFile(context, target)
                        deleteTarget = null
                        if (deleted) {
                            refreshFiles()
                            if (sessionKind == SessionKind.SAVED && target == activeFile) {
                                clearDiagnosticsState()
                                val next = WorkspaceManager.findInitialSavedFile(context)
                                if (next != null) {
                                    activeFile = next
                                    editorController.setText(WorkspaceManager.readFile(context, next))
                                    isModified = false
                                } else {
                                    sessionKind = SessionKind.DRAFT
                                    activeFile = "untitled.lx"
                                    editorController.setText(WorkspaceManager.NEW_FILE_TEMPLATE)
                                    isModified = false
                                }
                                contentVersion++
                                activeTab = IdeTab.CODE
                            }
                            showMessage("$target 삭제됨")
                        }
                    },
                    colors = ButtonDefaults.buttonColors(
                        containerColor = VelvetError,
                        contentColor = VelvetAccentInk,
                    ),
                ) {
                    Text("삭제", fontWeight = FontWeight.SemiBold)
                }
            },
            dismissButton = {
                TextButton(onClick = { deleteTarget = null }) {
                    Text("취소", color = VelvetMuted)
                }
            },
        )
    }

    val saveHighlighted = isModified || sessionKind != SessionKind.SAVED
    val openTabs = when (sessionKind) {
        SessionKind.EXAMPLE -> exampleBuffers.keys.toList()
        SessionKind.SAVED -> files
        SessionKind.DRAFT -> emptyList()
    }

    ModalNavigationDrawer(
        drawerState = drawerState,
        gesturesEnabled = drawerState.isOpen,
        drawerContent = {
            WorkspaceDrawer(
                runtimeInfo = runtimeInfo,
                runtimeError = runtimeError,
                files = files,
                activeSavedFile = if (sessionKind == SessionKind.SAVED) activeFile else null,
                activeExampleId = if (sessionKind == SessionKind.EXAMPLE) activeExampleId else null,
                examples = examples,
                onSelectFile = { fileName ->
                    openSavedFile(fileName)
                    scope.launch { drawerState.close() }
                },
                onCreateDraft = { openDraft() },
                onRenameFile = { fileName ->
                    renameTarget = fileName
                    renameInput = fileName
                },
                onDeleteFile = { fileName ->
                    deleteTarget = fileName
                },
                onSelectExample = { example -> openExample(example) },
            )
        },
    ) {
        Scaffold(
            modifier = Modifier
                .fillMaxSize()
                .background(VelvetBg),
            containerColor = VelvetBg,
            contentWindowInsets = WindowInsets(0, 0, 0, 0),
            snackbarHost = {
                SnackbarHost(
                    hostState = snackbarHostState,
                    modifier = Modifier
                        .navigationBarsPadding()
                        .imePadding(),
                )
            },
        ) { innerPadding ->
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding)
                    .navigationBarsPadding()
                    .imePadding(),
            ) {
                // Top Bar + [코드 | 콘솔] Tab Switcher
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(VelvetChrome)
                        .statusBarsPadding(),
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(50.dp)
                            .padding(horizontal = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        IconButton(
                            onClick = { scope.launch { drawerState.open() } },
                            modifier = Modifier.size(38.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Default.Menu,
                                contentDescription = "파일 및 예제",
                                tint = VelvetText,
                                modifier = Modifier.size(20.dp),
                            )
                        }

                        val showStar = isModified || sessionKind == SessionKind.DRAFT
                        Box(
                            modifier = Modifier
                                .weight(1f)
                                .padding(end = 6.dp),
                            contentAlignment = Alignment.CenterStart,
                        ) {
                            Row(
                                modifier = Modifier
                                    .clip(RoundedCornerShape(7.dp))
                                    .background(VelvetSurfaceVariant)
                                    .clickable { scope.launch { drawerState.open() } }
                                    .padding(horizontal = 10.dp, vertical = 6.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    text = if (showStar) "$activeFile*" else activeFile,
                                    fontFamily = JetBrainsMonoFamily,
                                    fontWeight = FontWeight.Medium,
                                    fontSize = 12.sp,
                                    color = VelvetText,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }

                        IconButton(
                            enabled = !isRunning,
                            onClick = { requestExplicitSave() },
                            modifier = Modifier.size(36.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Default.Save,
                                contentDescription = "저장",
                                tint = if (saveHighlighted) VelvetAccent else VelvetMuted,
                                modifier = Modifier.size(19.dp),
                            )
                        }

                        val checkErrorCount = diagnostics.count { it.severity == DiagnosticSeverity.ERROR }
                        val checkWarningCount = diagnostics.size - checkErrorCount
                        val checkTint = when {
                            checkErrorCount > 0 -> VelvetError
                            checkWarningCount > 0 -> VelvetWarn
                            hasCheckedCurrent -> VelvetSuccess
                            else -> VelvetText
                        }
                        IconButton(
                            enabled = !isRunning && !isChecking,
                            onClick = {
                                val fileSnapshot = activeFile
                                val codeSnapshot = editorController.getText()
                                val wsSnapshot = buildWorkspaceSnapshot(codeSnapshot, fileSnapshot)
                                isChecking = true
                                scope.launch {
                                    try {
                                        val res = LustyxRuntime.checkCode(
                                            context = context,
                                            source = codeSnapshot,
                                            filename = fileSnapshot,
                                            workspaceFiles = wsSnapshot,
                                        )
                                        if (activeFile == fileSnapshot && editorController.getText() == codeSnapshot) {
                                            applyDiagnosticsResult(res.diagnostics)
                                        }
                                        if (res.diagnostics.isEmpty()) {
                                            showDiagnosticsPanel = false
                                            showMessage("문법 검사 통과 ✓")
                                        } else {
                                            if (activeTab != IdeTab.CODE) {
                                                activeTab = IdeTab.CODE
                                                editorController.setVisible(true)
                                            }
                                            showDiagnosticsPanel = true
                                            val first = res.diagnostics.firstOrNull {
                                                it.severity == DiagnosticSeverity.ERROR
                                            } ?: res.diagnostics.first()
                                            editorController.jumpToLine(
                                                line1Based = first.line,
                                                column0Based = first.column,
                                                requestFocus = false,
                                            )
                                            val summary = when {
                                                res.errorCount > 0 && res.warningCount > 0 ->
                                                    "오류 ${res.errorCount} · 경고 ${res.warningCount}"
                                                res.errorCount > 0 ->
                                                    "오류 ${res.errorCount}건"
                                                else ->
                                                    "경고 ${res.warningCount}건"
                                            }
                                            showMessage(summary)
                                        }
                                    } catch (t: Throwable) {
                                        showMessage("검사 오류: ${t.message ?: t::class.java.simpleName}")
                                    } finally {
                                        isChecking = false
                                    }
                                }
                            },
                            modifier = Modifier.size(36.dp),
                        ) {
                            if (isChecking) {
                                CircularProgressIndicator(
                                    modifier = Modifier.size(16.dp),
                                    strokeWidth = 2.dp,
                                    color = VelvetAccent,
                                )
                            } else {
                                Box(contentAlignment = Alignment.Center) {
                                    Icon(
                                        imageVector = Icons.Default.CheckCircleOutline,
                                        contentDescription = "문법 검사",
                                        tint = checkTint,
                                        modifier = Modifier.size(19.dp),
                                    )
                                    if (diagnostics.isNotEmpty()) {
                                        Box(
                                            modifier = Modifier
                                                .align(Alignment.TopEnd)
                                                .size(6.dp)
                                                .clip(CircleShape)
                                                .background(
                                                    if (checkErrorCount > 0) VelvetError else VelvetWarn,
                                                ),
                                        )
                                    }
                                }
                            }
                        }

                        Spacer(modifier = Modifier.width(4.dp))

                        // Capsule Run button (never silently saves drafts/examples/unsaved edits)
                        Row(
                            modifier = Modifier
                                .height(32.dp)
                                .clip(RoundedCornerShape(50))
                                .background(
                                    if (isRunning) VelvetAccent.copy(alpha = 0.55f) else VelvetAccent,
                                )
                                .clickable(enabled = !isRunning) {
                                    val codeSnapshot = editorController.getText()
                                    val runKind = sessionKind
                                    val runEntry = activeFile
                                    val runModified = isModified
                                    val sandboxExample = if (runKind == SessionKind.EXAMPLE) {
                                        syncCurrentExampleBuffer()
                                    } else {
                                        emptyMap()
                                    }

                                    isRunning = true
                                    activeTab = IdeTab.CONSOLE
                                    outputs.clear()
                                    lastResult = null
                                    pendingSwallow?.submit(null)
                                    pendingSwallow = null

                                    scope.launch {
                                        try {
                                            val onEventCb: (OutputEntry) -> Unit = { entry ->
                                                scope.launch(Dispatchers.Main) {
                                                    outputs.add(entry)
                                                }
                                            }
                                            val onSwallowCb: (String) -> String? = { prompt ->
                                                val req = PendingSwallow(prompt)
                                                val posted = CountDownLatch(1)
                                                scope.launch(Dispatchers.Main) {
                                                    activeTab = IdeTab.CONSOLE
                                                    pendingSwallow = req
                                                    posted.countDown()
                                                }
                                                posted.await()
                                                req.latch.await()
                                                req.value.get()
                                            }

                                            val result = when {
                                                runKind == SessionKind.EXAMPLE -> {
                                                    LustyxRuntime.runSandboxFiles(
                                                        context = context,
                                                        files = sandboxExample,
                                                        entryFilename = runEntry,
                                                        onEvent = onEventCb,
                                                        onSwallow = onSwallowCb,
                                                    )
                                                }
                                                runKind == SessionKind.DRAFT || runModified -> {
                                                    val merged = LinkedHashMap(WorkspaceManager.readAllFiles(context))
                                                    merged[runEntry] = codeSnapshot
                                                    LustyxRuntime.runSandboxFiles(
                                                        context = context,
                                                        files = merged,
                                                        entryFilename = runEntry,
                                                        onEvent = onEventCb,
                                                        onSwallow = onSwallowCb,
                                                    )
                                                }
                                                else -> {
                                                    LustyxRuntime.runCode(
                                                        context = context,
                                                        source = codeSnapshot,
                                                        entryFilename = runEntry,
                                                        onEvent = onEventCb,
                                                        onSwallow = onSwallowCb,
                                                    )
                                                }
                                            }
                                            lastResult = result
                                        } catch (t: Throwable) {
                                            withContext(Dispatchers.Main) {
                                                outputs.add(
                                                    OutputEntry(
                                                        OutputKind.ERROR,
                                                        t.message ?: t::class.java.simpleName,
                                                    ),
                                                )
                                            }
                                        } finally {
                                            withContext(Dispatchers.Main) {
                                                pendingSwallow?.submit(null)
                                                pendingSwallow = null
                                                isRunning = false
                                            }
                                        }
                                    }
                                }
                                .padding(start = 9.dp, end = 12.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Icon(
                                imageVector = Icons.Default.PlayArrow,
                                contentDescription = null,
                                tint = VelvetAccentInk,
                                modifier = Modifier.size(16.dp),
                            )
                            Spacer(modifier = Modifier.width(2.dp))
                            Text(
                                text = if (isRunning) "실행중" else "실행",
                                fontSize = 12.5.sp,
                                fontWeight = FontWeight.Bold,
                                color = VelvetAccentInk,
                            )
                        }

                        Spacer(modifier = Modifier.width(6.dp))
                    }

                    HorizontalDivider(color = VelvetHairline, thickness = 0.5.dp)

                    // Segmented [코드 | 콘솔] tab bar
                    val consoleDotColor = when {
                        pendingSwallow != null -> VelvetAccent
                        isRunning -> VelvetWarn
                        lastResult != null && lastResult!!.ok -> VelvetSuccess
                        lastResult != null && !lastResult!!.ok -> VelvetError
                        else -> null
                    }
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(38.dp)
                            .background(VelvetChrome),
                    ) {
                        IdeTabButton(
                            label = "코드",
                            selected = activeTab == IdeTab.CODE,
                            onClick = { activeTab = IdeTab.CODE },
                            modifier = Modifier.weight(1f),
                            icon = {
                                Icon(
                                    imageVector = Icons.Default.Code,
                                    contentDescription = null,
                                    tint = if (activeTab == IdeTab.CODE) VelvetAccent else VelvetMuted,
                                    modifier = Modifier.size(16.dp),
                                )
                            },
                        )
                        IdeTabButton(
                            label = "콘솔",
                            selected = activeTab == IdeTab.CONSOLE,
                            onClick = { activeTab = IdeTab.CONSOLE },
                            modifier = Modifier.weight(1f),
                            badgeDotColor = consoleDotColor,
                            icon = {
                                Icon(
                                    imageVector = Icons.Default.Terminal,
                                    contentDescription = null,
                                    tint = if (activeTab == IdeTab.CONSOLE) VelvetAccent else VelvetMuted,
                                    modifier = Modifier.size(15.dp),
                                )
                            },
                        )
                    }

                    HorizontalDivider(color = VelvetHairline, thickness = 0.5.dp)
                }

                // Main content area: Code layer stays mounted to preserve undo/cursor/scroll state
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .weight(1f),
                ) {
                    Column(modifier = Modifier.fillMaxSize()) {
                        if (openTabs.size > 1 && activeTab == IdeTab.CODE) {
                            LazyRow(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(32.dp)
                                    .background(VelvetChrome),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                items(openTabs, key = { "tab:${sessionKind.name}:$it" }) { tabName ->
                                    val isActive = tabName == activeFile
                                    Box(
                                        modifier = Modifier
                                            .fillMaxHeight()
                                            .background(if (isActive) VelvetBg else VelvetChrome)
                                            .clickable {
                                                if (sessionKind == SessionKind.EXAMPLE) {
                                                    switchExampleTab(tabName)
                                                } else {
                                                    openSavedFile(tabName)
                                                }
                                            }
                                            .padding(horizontal = 14.dp),
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        Text(
                                            text = tabName,
                                            fontSize = 11.sp,
                                            fontFamily = JetBrainsMonoFamily,
                                            fontWeight = if (isActive) FontWeight.SemiBold else FontWeight.Normal,
                                            color = if (isActive) VelvetText else VelvetMuted,
                                            maxLines = 1,
                                        )
                                        if (isActive) {
                                            Box(
                                                modifier = Modifier
                                                    .align(Alignment.BottomCenter)
                                                    .width(38.dp)
                                                    .height(2.dp)
                                                    .background(VelvetAccent),
                                            )
                                        }
                                    }
                                }
                            }
                            HorizontalDivider(color = VelvetHairline, thickness = 0.5.dp)
                        }

                        LustyxCodeEditor(
                            controller = editorController,
                            initialText = initialText,
                            visible = activeTab == IdeTab.CODE,
                            onContentModified = {
                                isModified = true
                                contentVersion++
                            },
                            modifier = Modifier
                                .fillMaxWidth()
                                .weight(1f),
                        )

                        if (activeTab == IdeTab.CODE) {
                            DiagnosticsBar(
                                diagnostics = diagnostics,
                                expanded = showDiagnosticsPanel,
                                onToggleExpand = { showDiagnosticsPanel = !showDiagnosticsPanel },
                                onJumpToDiagnostic = { item ->
                                    editorController.jumpToLine(
                                        line1Based = item.line,
                                        column0Based = item.column,
                                        requestFocus = false,
                                    )
                                },
                                onApplyQuickFix = { qf ->
                                    if (editorController.applyQuickFix(qf)) {
                                        isModified = true
                                        contentVersion++
                                    }
                                },
                            )
                            QuickInputBar(
                                onInsert = { text, cursorOffset ->
                                    editorController.insertSnippet(text, cursorOffset)
                                },
                                onUndo = { editorController.undo() },
                                onRedo = { editorController.redo() },
                            )
                        }
                    }

                    if (activeTab == IdeTab.CONSOLE) {
                        ConsoleScreen(
                            entryFile = activeFile,
                            outputs = outputs,
                            isRunning = isRunning,
                            lastResult = lastResult,
                            pendingSwallowPrompt = pendingSwallow?.prompt,
                            onSubmitSwallow = { submitted ->
                                val req = pendingSwallow ?: return@ConsoleScreen
                                val label = req.prompt.ifBlank { "input" }
                                outputs.add(OutputEntry(OutputKind.SYSTEM, "› $label $submitted"))
                                pendingSwallow = null
                                req.submit(submitted)
                            },
                            onCancelSwallow = {
                                val req = pendingSwallow ?: return@ConsoleScreen
                                pendingSwallow = null
                                req.submit(null)
                            },
                            onClear = {
                                outputs.clear()
                                lastResult = null
                            },
                            onCopy = { copyConsoleOutput() },
                            onJumpToLine = { line -> jumpToEditorLine(line) },
                            modifier = Modifier.fillMaxSize(),
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun IdeTabButton(
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    badgeDotColor: androidx.compose.ui.graphics.Color? = null,
    icon: @Composable () -> Unit,
) {
    Box(
        modifier = modifier
            .fillMaxHeight()
            .background(if (selected) VelvetBg else VelvetChrome)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            icon()
            Spacer(modifier = Modifier.width(6.dp))
            Text(
                text = label,
                fontSize = 12.5.sp,
                fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                color = if (selected) VelvetText else VelvetMuted,
            )
            if (badgeDotColor != null) {
                Spacer(modifier = Modifier.width(6.dp))
                Box(
                    modifier = Modifier
                        .size(6.dp)
                        .clip(CircleShape)
                        .background(badgeDotColor),
                )
            }
        }
        if (selected) {
            Box(
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .fillMaxWidth(0.55f)
                    .height(2.dp)
                    .background(VelvetAccent),
            )
        }
    }
}
