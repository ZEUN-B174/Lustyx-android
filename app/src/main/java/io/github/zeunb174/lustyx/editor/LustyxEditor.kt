package io.github.zeunb174.lustyx.editor

import android.content.Context
import android.graphics.Typeface
import android.text.InputType
import android.view.View
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.res.ResourcesCompat
import io.github.zeunb174.lustyx.R
import io.github.rosemoe.sora.event.ContentChangeEvent
import io.github.rosemoe.sora.lang.diagnostic.DiagnosticDetail
import io.github.rosemoe.sora.lang.diagnostic.DiagnosticProvider
import io.github.rosemoe.sora.lang.diagnostic.DiagnosticRegion
import io.github.rosemoe.sora.lang.diagnostic.Quickfix
import io.github.rosemoe.sora.langs.textmate.TextMateColorScheme
import io.github.rosemoe.sora.langs.textmate.TextMateLanguage
import io.github.rosemoe.sora.langs.textmate.registry.FileProviderRegistry
import io.github.rosemoe.sora.langs.textmate.registry.GrammarRegistry
import io.github.rosemoe.sora.langs.textmate.registry.ThemeRegistry
import io.github.rosemoe.sora.langs.textmate.registry.model.ThemeModel
import io.github.rosemoe.sora.langs.textmate.registry.provider.AssetsFileResolver
import io.github.rosemoe.sora.widget.CodeEditor
import io.github.rosemoe.sora.widget.component.EditorAutoCompletion
import io.github.rosemoe.sora.widget.schemes.EditorColorScheme
import io.github.zeunb174.lustyx.runtime.DiagnosticItem
import io.github.zeunb174.lustyx.runtime.DiagnosticQuickFix
import io.github.zeunb174.lustyx.runtime.DiagnosticSeverity
import org.eclipse.tm4e.core.registry.IThemeSource

object LustyxTextMateRegistry {
    private const val THEME_NAME = "alili-dark"
    private const val THEME_ASSET_PATH = "textmate/themes/alili-dark.json"
    private const val LANGUAGES_ASSET_PATH = "textmate/languages.json"

    @Volatile
    private var initialized = false
    private val lock = Any()

    fun ensureInitialized(context: Context) {
        if (initialized) return
        synchronized(lock) {
            if (initialized) return
            val assets = context.applicationContext.assets
            FileProviderRegistry.getInstance().addFileProvider(AssetsFileResolver(assets))

            val themeRegistry = ThemeRegistry.getInstance()
            assets.open(THEME_ASSET_PATH).use { stream ->
                val model = ThemeModel(
                    IThemeSource.fromInputStream(stream, THEME_ASSET_PATH, null),
                    THEME_NAME,
                ).apply {
                    isDark = true
                }
                themeRegistry.loadTheme(model)
            }
            themeRegistry.setTheme(THEME_NAME)

            GrammarRegistry.getInstance().loadGrammars(LANGUAGES_ASSET_PATH)
            initialized = true
        }
    }
}

val LUSTYX_COMPLETION_WORDS: Array<String> = arrayOf(
    // Keywords (46)
    "foreplay", "aftercare", "from", "invite", "probe", "deny", "fantasy", "scene",
    "thrust", "caress", "in", "edging", "till", "pace", "deeper", "safeword",
    "climax", "beg", "punish", "soothe", "spank", "as", "touch", "chastity",
    "pose", "role", "contract", "dom", "sub", "binds", "obey", "freeuse",
    "exposed", "intimate", "locked", "and", "or", "not", "fits", "harder",
    "gentler", "hard", "soft", "dry", "self", "master",
    // Decorators & Builtins (11)
    "@gag", "@blindfold", "moan", "whimper", "whisper", "swallow", "refractory", "taste",
    "harem", "swear", "cuffs", "partner", "orgy",
    // Types (17)
    "Dry", "Bool", "Number", "String", "List", "Dict", "Harem", "Pose",
    "Role", "Contract", "Scar", "Module", "Cuffs", "Partner", "Orgy", "Type",
    "ErrorType",
    // Exception Types (27)
    "LustError", "LustSyntaxError", "LustRuntimeError", "LustNameError",
    "LustTypeError", "TabooKeyError", "TooDeepError", "OverstimulatedError",
    "RangeLimitError", "DryCollectionError", "DryPullOutError", "HardLimitError",
    "ChastityViolationError", "CollarViolationError", "PrematureClimaxError", "IgnoredSafewordError",
    "TangledBondageError", "SpankError", "BoundaryViolationError", "ContractBreachError",
    "DisobedienceError", "ModuleInviteError", "CircularInviteError", "BlindfoldedError",
    "PillowtalkError", "SmutError", "SwearError",
    // Standard library modules
    "std/pleasure", "std/afterglow", "std/pillowtalk", "std/smut", "std/session",
    // Common Lustyx methods & magic hooks
    "slidein", "slipin", "pullout", "banish", "cleanse", "tame", "flip", "dressup",
    "seduce", "melt", "stroke", "holds", "spot", "lace", "peel", "holdback",
    "depth", "collar", "uncollar", "iscollared", "mirror", "unfasten", "kinks", "desires",
    "pairs", "peek", "entangle", "absorb", "claim", "release", "lineup", "overlap",
    "exclude", "clash", "submits", "dominates", "scream", "purr", "undress", "tear",
    "swap", "leadswith", "trailswith", "muffle", "pant", "isactive", "ispleased", "isruined",
    "tieup", "untie", "dispatch", "finish", "init", "voice",
    // Common stdlib helpers
    "safewords", "limit", "edition", "platform", "ishost", "retreat", "args", "env",
)

private class LustyxAutoCompletion(
    private val codeEditor: CodeEditor,
) : EditorAutoCompletion(codeEditor) {
    override fun updateCompletionWindowPosition(shift: Boolean) {
        super.updateCompletionWindowPosition(shift)
        val dp = codeEditor.dpUnit
        val minPreferred = (120f * dp).toInt()
        if (maxHeight < minPreferred) {
            val cursor = codeEditor.cursor
            val rowHeight = codeEditor.rowHeight
            val layoutOffset = codeEditor.layout.getCharLayoutOffset(cursor.rightLine, cursor.rightColumn)
            val cursorTopInView = layoutOffset[0] - codeEditor.offsetY - (rowHeight / 2f)
            val availableAbove = (cursorTopInView - 6f * dp).coerceAtLeast(0f)
            if (availableAbove > maxHeight) {
                val targetMax = availableAbove.coerceAtMost(200f * dp).toInt()
                setMaxHeight(targetMax)
                val desiredHeight = if (height > 0) height.coerceAtMost(targetMax) else targetMax
                val x = (codeEditor.updateCursorAnchor() + 20f * dp).toInt() + codeEditor.offsetX
                val y = (cursorTopInView - desiredHeight - 4f * dp).toInt().coerceAtLeast(0) + codeEditor.offsetY
                setLocation(x, y)
                setSize(width, desiredHeight)
            }
        }
    }
}

class LustyxEditorController {
    internal var editor: CodeEditor? = null
    internal var suppressNextChange: Boolean = false

    @Volatile
    internal var diagnosticRegions: List<DiagnosticRegion> = emptyList()

    fun getText(): String = editor?.text?.toString().orEmpty()

    fun setText(text: String) {
        val ed = editor ?: return
        suppressNextChange = true
        try {
            ed.setText(text)
        } finally {
            suppressNextChange = false
        }
    }

    fun insertSnippet(text: String, cursorOffset: Int = text.length) {
        val ed = editor ?: return
        val clamped = cursorOffset.coerceIn(0, text.length)
        ed.insertText(text, clamped)
        ed.requestFocus()
    }

    fun undo() {
        editor?.undo()
    }

    fun redo() {
        editor?.redo()
    }

    fun setVisible(visible: Boolean) {
        val ed = editor ?: return
        ed.visibility = if (visible) View.VISIBLE else View.GONE
        if (!visible) {
            ed.clearFocus()
        }
    }

    fun setDiagnostics(
        items: List<DiagnosticItem>,
        onQuickFixApplied: (() -> Unit)? = null,
    ) {
        val ed = editor ?: run {
            diagnosticRegions = emptyList()
            return
        }
        val content = ed.text
        val len = content.length
        val docVersion = content.documentVersion
        val regions = items.mapIndexed { idx, item ->
            val rawStart = item.startOffset.coerceIn(0, len)
            val rawEnd = item.endOffset.coerceIn(rawStart, len)
            val startIdx: Int
            val endIdx: Int
            if (len == 0) {
                startIdx = 0
                endIdx = 0
            } else if (rawEnd > rawStart) {
                startIdx = rawStart
                endIdx = rawEnd
            } else if (rawStart < len) {
                startIdx = rawStart
                endIdx = rawStart + 1
            } else {
                startIdx = (len - 1).coerceAtLeast(0)
                endIdx = len
            }
            val severity = if (item.severity == DiagnosticSeverity.WARNING) {
                DiagnosticRegion.SEVERITY_WARNING
            } else {
                DiagnosticRegion.SEVERITY_ERROR
            }
            val quickfixes = item.quickFix?.let { qf ->
                listOf(
                    Quickfix(qf.title, docVersion) {
                        val currentEd = editor ?: return@Quickfix
                        if (currentEd.text.documentVersion != docVersion) return@Quickfix
                        if (applyQuickFix(qf)) {
                            onQuickFixApplied?.invoke()
                        }
                    },
                )
            }
            val detailHeader = "${item.errorType} [line ${item.line}]"
            val detail = DiagnosticDetail(
                briefMessage = item.message,
                detailedMessage = detailHeader,
                quickfixes = quickfixes,
            )
            DiagnosticRegion(startIdx, endIdx, severity, idx.toLong(), detail)
        }
        diagnosticRegions = regions
        ed.invalidateDiagnostics()
    }

    fun clearDiagnostics() {
        diagnosticRegions = emptyList()
        editor?.invalidateDiagnostics()
    }

    fun applyQuickFix(qf: DiagnosticQuickFix): Boolean {
        val ed = editor ?: return false
        val content = ed.text
        val len = content.length
        val safeStart = qf.replaceStart.coerceIn(0, len)
        val safeEnd = qf.replaceEnd.coerceIn(safeStart, len)
        content.replace(safeStart, safeEnd, qf.replaceText)
        val newOffset = (safeStart + qf.replaceText.length).coerceIn(0, content.length)
        val targetPos = content.indexer.getCharPosition(newOffset)
        ed.setSelection(targetPos.line, targetPos.column)
        ed.ensurePositionVisible(targetPos.line, targetPos.column)
        return true
    }

    fun jumpToLine(
        line1Based: Int,
        column0Based: Int = 0,
        requestFocus: Boolean = true,
    ) {
        val ed = editor ?: return
        val maxIdx = (ed.lineCount - 1).coerceAtLeast(0)
        val targetLine = (line1Based - 1).coerceIn(0, maxIdx)
        val maxCol = ed.text.getColumnCount(targetLine).coerceAtLeast(0)
        val targetCol = column0Based.coerceIn(0, maxCol)
        ed.setSelection(targetLine, targetCol)
        ed.ensurePositionVisible(targetLine, targetCol)
        if (requestFocus) {
            ed.requestFocus()
        }
    }
}

@Composable
fun LustyxCodeEditor(
    controller: LustyxEditorController,
    initialText: String,
    onContentModified: () -> Unit,
    modifier: Modifier = Modifier,
    visible: Boolean = true,
) {
    DisposableEffect(controller) {
        onDispose {
            controller.editor?.release()
            controller.editor = null
        }
    }

    AndroidView(
        modifier = modifier,
        factory = { ctx ->
            LustyxTextMateRegistry.ensureInitialized(ctx)
            CodeEditor(ctx).apply {
                val scheme = TextMateColorScheme.create(ThemeRegistry.getInstance())
                colorScheme = scheme
                val lang = TextMateLanguage.create("source.lustyx", true).apply {
                    setCompleterKeywords(LUSTYX_COMPLETION_WORDS)
                }
                setEditorLanguage(lang)

                // Re-apply subtle Alili Dark editor/indent overrides after attaching theme + language
                scheme.setColor(EditorColorScheme.WHOLE_BACKGROUND, 0xFF151118.toInt())
                scheme.setColor(EditorColorScheme.LINE_NUMBER_BACKGROUND, 0xFF151118.toInt())
                scheme.setColor(EditorColorScheme.LINE_NUMBER, 0xFF6B5D7C.toInt())
                scheme.setColor(EditorColorScheme.LINE_NUMBER_CURRENT, 0xFFFF4D8D.toInt())
                scheme.setColor(EditorColorScheme.LINE_DIVIDER, 0xFF211A28.toInt())
                scheme.setColor(EditorColorScheme.BLOCK_LINE, 0xFF261E2E.toInt())
                scheme.setColor(EditorColorScheme.SIDE_BLOCK_LINE, 0xFF261E2E.toInt())
                scheme.setColor(EditorColorScheme.BLOCK_LINE_CURRENT, 0xFF6B3858.toInt())
                scheme.setColor(EditorColorScheme.CURRENT_LINE, 0xFF1E1725.toInt())
                scheme.setColor(EditorColorScheme.SELECTION_INSERT, 0xFFFF4D8D.toInt())
                scheme.setColor(EditorColorScheme.SELECTION_HANDLE, 0xFFFF4D8D.toInt())
                scheme.setColor(EditorColorScheme.PROBLEM_ERROR, 0xFFFF5C8A.toInt())
                scheme.setColor(EditorColorScheme.PROBLEM_WARNING, 0xFFF2B880.toInt())
                scheme.setColor(EditorColorScheme.PROBLEM_TYPO, 0xFFD7A1F9.toInt())
                scheme.setColor(EditorColorScheme.DIAGNOSTIC_TOOLTIP_BACKGROUND, 0xFF19151D.toInt())
                scheme.setColor(EditorColorScheme.DIAGNOSTIC_TOOLTIP_BRIEF_MSG, 0xFFEAE1EE.toInt())
                scheme.setColor(EditorColorScheme.DIAGNOSTIC_TOOLTIP_DETAILED_MSG, 0xFF9080A0.toInt())
                scheme.setColor(EditorColorScheme.DIAGNOSTIC_TOOLTIP_ACTION, 0xFFFF4D8D.toInt())

                registerDiagnosticProvider(
                    DiagnosticProvider { container ->
                        val regions = controller.diagnosticRegions
                        if (regions.isNotEmpty()) {
                            container.addDiagnostics(regions)
                        }
                    },
                )

                val monoTypeface = ResourcesCompat.getFont(ctx, R.font.jetbrains_mono_regular) ?: Typeface.MONOSPACE
                val density = ctx.resources.displayMetrics.density
                typefaceText = monoTypeface
                typefaceLineNumber = monoTypeface
                setTextSize(13.5f)
                tabWidth = 4
                isLineNumberEnabled = true
                setPinLineNumber(true)
                isWordwrap = false
                setCursorAnimationEnabled(false)
                setInputType(
                    InputType.TYPE_CLASS_TEXT or
                        InputType.TYPE_TEXT_FLAG_MULTI_LINE or
                        InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS,
                )
                props.symbolPairAutoCompletion = true
                props.deleteEmptyLineFast = true
                props.deleteMultiSpaces = 4
                props.overScrollEnabled = true
                props.selectCompletionItemOnEnterForSoftKbd = false
                replaceComponent(EditorAutoCompletion::class.java, LustyxAutoCompletion(this))
                setLineNumberMarginLeft(12f * density)
                setDividerMargin(10f * density, 12f * density)
                setDividerWidth(0.75f * density)
                setBlockLineWidth(0.75f * density)
                setLineSpacing(2f * density, 1.28f)

                controller.editor = this
                visibility = if (visible) View.VISIBLE else View.GONE
                controller.suppressNextChange = true
                try {
                    setText(initialText)
                } finally {
                    controller.suppressNextChange = false
                }

                subscribeEvent(ContentChangeEvent::class.java) { _, _ ->
                    if (!controller.suppressNextChange) {
                        onContentModified()
                    }
                }
            }
        },
        update = { view ->
            val targetVis = if (visible) View.VISIBLE else View.GONE
            if (view.visibility != targetVis) {
                view.visibility = targetVis
                if (!visible) view.clearFocus()
            }
        },
    )
}
