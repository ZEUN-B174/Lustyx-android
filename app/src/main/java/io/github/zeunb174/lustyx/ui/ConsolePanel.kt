package io.github.zeunb174.lustyx.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.ClearAll
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import io.github.zeunb174.lustyx.ui.theme.JetBrainsMonoFamily
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.zeunb174.lustyx.runtime.OutputEntry
import io.github.zeunb174.lustyx.runtime.OutputKind
import io.github.zeunb174.lustyx.runtime.RunResult
import io.github.zeunb174.lustyx.ui.theme.VelvetAccent
import io.github.zeunb174.lustyx.ui.theme.VelvetAccentInk
import io.github.zeunb174.lustyx.ui.theme.VelvetAccentTint
import io.github.zeunb174.lustyx.ui.theme.VelvetError
import io.github.zeunb174.lustyx.ui.theme.VelvetHairline
import io.github.zeunb174.lustyx.ui.theme.VelvetMuted
import io.github.zeunb174.lustyx.ui.theme.VelvetSecondary
import io.github.zeunb174.lustyx.ui.theme.VelvetSuccess
import io.github.zeunb174.lustyx.ui.theme.VelvetSurface
import io.github.zeunb174.lustyx.ui.theme.VelvetText
import io.github.zeunb174.lustyx.ui.theme.VelvetVoid
import io.github.zeunb174.lustyx.ui.theme.VelvetWarn

@Composable
fun ConsoleScreen(
    entryFile: String,
    outputs: List<OutputEntry>,
    isRunning: Boolean,
    lastResult: RunResult?,
    pendingSwallowPrompt: String?,
    onSubmitSwallow: (String) -> Unit,
    onCancelSwallow: () -> Unit,
    onClear: () -> Unit,
    onCopy: () -> Unit,
    onJumpToLine: (Int) -> Unit,
    modifier: Modifier = Modifier,
) {
    val listState = rememberLazyListState()

    LaunchedEffect(outputs.size, pendingSwallowPrompt) {
        if (outputs.isNotEmpty()) {
            listState.animateScrollToItem(outputs.lastIndex)
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .background(VelvetVoid),
    ) {
        // Slim 38dp status strip
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(38.dp)
                .background(VelvetSurface)
                .padding(start = 14.dp, end = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            val dotColor = when {
                pendingSwallowPrompt != null -> VelvetAccent
                isRunning -> VelvetWarn
                lastResult == null -> VelvetMuted
                lastResult.ok -> VelvetSuccess
                else -> VelvetError
            }
            Box(
                modifier = Modifier
                    .size(7.dp)
                    .clip(CircleShape)
                    .background(dotColor),
            )
            Spacer(modifier = Modifier.width(8.dp))

            val summaryText = when {
                pendingSwallowPrompt != null -> "입력 대기 중..."
                isRunning -> "$entryFile · 실행 중..."
                lastResult == null -> if (outputs.isEmpty()) "$entryFile · 대기" else "$entryFile · ${outputs.size}줄"
                lastResult.ok -> "$entryFile · exit ${lastResult.exitCode} · ${lastResult.elapsedMs} ms"
                else -> "$entryFile · exit ${lastResult.exitCode} · ${lastResult.errorType ?: "Error"}"
            }
            Text(
                text = summaryText,
                fontSize = 11.sp,
                fontFamily = JetBrainsMonoFamily,
                color = dotColor,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )

            val errorLine = lastResult?.errorLine
            if (errorLine != null && errorLine > 0) {
                Box(
                    modifier = Modifier
                        .padding(end = 6.dp)
                        .clip(RoundedCornerShape(5.dp))
                        .background(VelvetError.copy(alpha = 0.14f))
                        .clickable { onJumpToLine(errorLine) }
                        .padding(horizontal = 7.dp, vertical = 4.dp),
                ) {
                    Text(
                        text = "Line ${errorLine}로 이동",
                        color = VelvetError,
                        fontSize = 10.sp,
                        fontFamily = JetBrainsMonoFamily,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }

            IconButton(
                enabled = outputs.isNotEmpty(),
                onClick = onCopy,
                modifier = Modifier.size(30.dp),
            ) {
                Icon(
                    imageVector = Icons.Default.ContentCopy,
                    contentDescription = "복사",
                    tint = if (outputs.isNotEmpty()) VelvetMuted else VelvetMuted.copy(alpha = 0.35f),
                    modifier = Modifier.size(15.dp),
                )
            }

            IconButton(
                enabled = !isRunning && (outputs.isNotEmpty() || lastResult != null),
                onClick = onClear,
                modifier = Modifier.size(30.dp),
            ) {
                Icon(
                    imageVector = Icons.Default.ClearAll,
                    contentDescription = "지우기",
                    tint = if (!isRunning && (outputs.isNotEmpty() || lastResult != null)) {
                        VelvetMuted
                    } else {
                        VelvetMuted.copy(alpha = 0.35f)
                    },
                    modifier = Modifier.size(17.dp),
                )
            }
        }

        HorizontalDivider(color = VelvetHairline, thickness = 0.5.dp)

        // Full-height terminal output area
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f)
                .padding(horizontal = 14.dp, vertical = 12.dp),
        ) {
            if (outputs.isEmpty()) {
                Text(
                    text = if (isRunning) "실행 중..." else "▶ 실행을 눌러 $entryFile 을 실행하세요",
                    fontSize = 12.5.sp,
                    fontFamily = JetBrainsMonoFamily,
                    color = VelvetMuted.copy(alpha = 0.65f),
                    modifier = Modifier.align(Alignment.Center),
                )
            } else {
                LazyColumn(
                    state = listState,
                    modifier = Modifier.fillMaxSize(),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    items(outputs) { entry ->
                        ConsoleOutputRow(entry)
                    }
                }
            }
        }

        // Inline terminal swallow() input bar
        if (pendingSwallowPrompt != null) {
            InlineSwallowInput(
                prompt = pendingSwallowPrompt,
                onSubmit = onSubmitSwallow,
                onCancel = onCancelSwallow,
            )
        }
    }
}

@Composable
private fun InlineSwallowInput(
    prompt: String,
    onSubmit: (String) -> Unit,
    onCancel: () -> Unit,
) {
    var inputText by remember(prompt) { mutableStateOf("") }
    val focusRequester = remember { FocusRequester() }

    LaunchedEffect(prompt) {
        try {
            focusRequester.requestFocus()
        } catch (_: Exception) {
            // Focus may be deferred by platform layout timing
        }
    }

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(VelvetSurface),
    ) {
        HorizontalDivider(
            color = VelvetAccent.copy(alpha = 0.45f),
            thickness = 1.dp,
        )
        if (prompt.isNotBlank()) {
            Text(
                text = prompt,
                fontSize = 11.5.sp,
                fontFamily = JetBrainsMonoFamily,
                color = VelvetSecondary,
                maxLines = 3,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(start = 14.dp, end = 14.dp, top = 8.dp),
            )
        }
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 12.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = "›",
                fontSize = 18.sp,
                fontFamily = JetBrainsMonoFamily,
                fontWeight = FontWeight.Bold,
                color = VelvetAccent,
                modifier = Modifier.padding(start = 2.dp, end = 8.dp),
            )
            Box(
                modifier = Modifier
                    .weight(1f)
                    .clip(RoundedCornerShape(8.dp))
                    .background(VelvetVoid)
                    .padding(horizontal = 12.dp, vertical = 9.dp),
                contentAlignment = Alignment.CenterStart,
            ) {
                if (inputText.isEmpty()) {
                    Text(
                        text = "입력 후 전송...",
                        fontSize = 13.sp,
                        fontFamily = JetBrainsMonoFamily,
                        color = VelvetMuted.copy(alpha = 0.55f),
                    )
                }
                BasicTextField(
                    value = inputText,
                    onValueChange = { inputText = it },
                    singleLine = true,
                    cursorBrush = SolidColor(VelvetAccent),
                    textStyle = TextStyle(
                        fontSize = 13.sp,
                        fontFamily = JetBrainsMonoFamily,
                        color = VelvetText,
                    ),
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                    keyboardActions = KeyboardActions(
                        onSend = {
                            val value = inputText
                            inputText = ""
                            onSubmit(value)
                        },
                    ),
                    modifier = Modifier
                        .fillMaxWidth()
                        .focusRequester(focusRequester),
                )
            }
            Spacer(modifier = Modifier.width(8.dp))
            Box(
                modifier = Modifier
                    .size(34.dp)
                    .clip(CircleShape)
                    .background(VelvetAccent)
                    .clickable {
                        val value = inputText
                        inputText = ""
                        onSubmit(value)
                    },
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    imageVector = Icons.AutoMirrored.Filled.Send,
                    contentDescription = "전송",
                    tint = VelvetAccentInk,
                    modifier = Modifier.size(16.dp),
                )
            }
            Spacer(modifier = Modifier.width(2.dp))
            IconButton(
                onClick = onCancel,
                modifier = Modifier.size(30.dp),
            ) {
                Icon(
                    imageVector = Icons.Default.Close,
                    contentDescription = "입력 취소",
                    tint = VelvetMuted,
                    modifier = Modifier.size(17.dp),
                )
            }
        }
    }
}

@Composable
private fun ConsoleOutputRow(entry: OutputEntry) {
    val (prefix, color) = when (entry.kind) {
        OutputKind.MOAN -> "" to VelvetText
        OutputKind.WHIMPER -> "[whimper] " to VelvetWarn
        OutputKind.WHISPER -> "[whisper] " to VelvetSecondary
        OutputKind.WARNING -> "[warn] " to VelvetWarn
        OutputKind.ERROR -> "[error] " to VelvetError
        OutputKind.SYSTEM -> "" to VelvetAccent
    }
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .then(
                if (entry.kind == OutputKind.SYSTEM) {
                    Modifier
                        .clip(RoundedCornerShape(5.dp))
                        .background(VelvetAccentTint)
                        .padding(horizontal = 8.dp, vertical = 3.dp)
                } else {
                    Modifier
                },
            ),
    ) {
        if (prefix.isNotEmpty()) {
            Text(
                text = prefix,
                style = MaterialTheme.typography.bodySmall.copy(
                    fontFamily = JetBrainsMonoFamily,
                    fontSize = 12.5.sp,
                    color = color,
                    fontWeight = FontWeight.SemiBold,
                ),
            )
            Spacer(modifier = Modifier.width(2.dp))
        }
        Text(
            text = entry.text,
            style = MaterialTheme.typography.bodySmall.copy(
                fontFamily = JetBrainsMonoFamily,
                fontSize = 12.5.sp,
                lineHeight = 18.sp,
                color = color,
            ),
        )
    }
}
