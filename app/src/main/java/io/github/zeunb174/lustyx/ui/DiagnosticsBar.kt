package io.github.zeunb174.lustyx.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.zeunb174.lustyx.runtime.DiagnosticItem
import io.github.zeunb174.lustyx.runtime.DiagnosticQuickFix
import io.github.zeunb174.lustyx.runtime.DiagnosticSeverity
import io.github.zeunb174.lustyx.ui.theme.JetBrainsMonoFamily
import io.github.zeunb174.lustyx.ui.theme.VelvetAccent
import io.github.zeunb174.lustyx.ui.theme.VelvetAccentTint
import io.github.zeunb174.lustyx.ui.theme.VelvetError
import io.github.zeunb174.lustyx.ui.theme.VelvetHairline
import io.github.zeunb174.lustyx.ui.theme.VelvetMuted
import io.github.zeunb174.lustyx.ui.theme.VelvetSurface
import io.github.zeunb174.lustyx.ui.theme.VelvetSurfaceVariant
import io.github.zeunb174.lustyx.ui.theme.VelvetText
import io.github.zeunb174.lustyx.ui.theme.VelvetVoid
import io.github.zeunb174.lustyx.ui.theme.VelvetWarn

@Composable
fun DiagnosticsBar(
    diagnostics: List<DiagnosticItem>,
    expanded: Boolean,
    onToggleExpand: () -> Unit,
    onJumpToDiagnostic: (DiagnosticItem) -> Unit,
    onApplyQuickFix: (DiagnosticQuickFix) -> Unit,
    modifier: Modifier = Modifier,
) {
    if (diagnostics.isEmpty()) return

    val errorCount = diagnostics.count { it.severity == DiagnosticSeverity.ERROR }
    val warningCount = diagnostics.size - errorCount
    val accentColor = if (errorCount > 0) VelvetError else VelvetWarn
    val summaryText = when {
        errorCount > 0 && warningCount > 0 -> "오류 $errorCount · 경고 $warningCount"
        errorCount > 0 -> "오류 $errorCount"
        else -> "경고 $warningCount"
    }
    val firstItem = diagnostics.first()

    Column(
        modifier = modifier
            .fillMaxWidth()
            .background(VelvetSurface),
    ) {
        HorizontalDivider(color = VelvetHairline, thickness = 0.5.dp)

        // Compact summary strip (always visible above QuickInputBar / IME when issues exist)
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(32.dp)
                .clickable(onClick = onToggleExpand)
                .padding(horizontal = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                modifier = Modifier
                    .size(7.dp)
                    .clip(CircleShape)
                    .background(accentColor),
            )
            Spacer(modifier = Modifier.width(7.dp))
            Text(
                text = summaryText,
                fontSize = 11.sp,
                fontFamily = JetBrainsMonoFamily,
                fontWeight = FontWeight.SemiBold,
                color = accentColor,
                maxLines = 1,
            )
            if (!expanded) {
                Spacer(modifier = Modifier.width(8.dp))
                Text(
                    text = "L${firstItem.line} ${firstItem.message}",
                    fontSize = 11.sp,
                    color = VelvetMuted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
            } else {
                Spacer(modifier = Modifier.weight(1f))
            }
            Spacer(modifier = Modifier.width(4.dp))
            Icon(
                imageVector = if (expanded) Icons.Default.ExpandMore else Icons.Default.ExpandLess,
                contentDescription = if (expanded) "문제 목록 접기" else "문제 목록 펼치기",
                tint = VelvetMuted,
                modifier = Modifier.size(18.dp),
            )
        }

        if (expanded) {
            HorizontalDivider(color = VelvetHairline, thickness = 0.5.dp)
            LazyColumn(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(max = 148.dp)
                    .background(VelvetVoid),
            ) {
                itemsIndexed(
                    items = diagnostics,
                    key = { idx, item -> "${item.code}:${item.startOffset}:${item.endOffset}:$idx" },
                ) { idx, item ->
                    val itemColor = if (item.severity == DiagnosticSeverity.ERROR) VelvetError else VelvetWarn
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { onJumpToDiagnostic(item) }
                            .padding(horizontal = 12.dp, vertical = 7.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Box(
                            modifier = Modifier
                                .size(6.dp)
                                .clip(CircleShape)
                                .background(itemColor),
                        )
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(4.dp))
                                .background(VelvetSurfaceVariant)
                                .padding(horizontal = 5.dp, vertical = 2.dp),
                        ) {
                            Text(
                                text = "L${item.line}",
                                fontSize = 10.sp,
                                fontFamily = JetBrainsMonoFamily,
                                fontWeight = FontWeight.Medium,
                                color = itemColor,
                                maxLines = 1,
                            )
                        }
                        Text(
                            text = item.message,
                            fontSize = 11.5.sp,
                            lineHeight = 15.sp,
                            color = VelvetText,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f),
                        )
                        val qf = item.quickFix
                        if (qf != null) {
                            Box(
                                modifier = Modifier
                                    .clip(RoundedCornerShape(5.dp))
                                    .background(VelvetAccentTint)
                                    .clickable { onApplyQuickFix(qf) }
                                    .padding(horizontal = 7.dp, vertical = 3.dp),
                            ) {
                                Text(
                                    text = "수정",
                                    fontSize = 10.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    color = VelvetAccent,
                                    maxLines = 1,
                                )
                            }
                        }
                    }
                    if (idx < diagnostics.lastIndex) {
                        HorizontalDivider(color = VelvetHairline, thickness = 0.5.dp)
                    }
                }
            }
        }
    }
}
