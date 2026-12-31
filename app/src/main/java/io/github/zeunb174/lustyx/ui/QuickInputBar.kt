package io.github.zeunb174.lustyx.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Redo
import androidx.compose.material.icons.automirrored.filled.Undo
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import io.github.zeunb174.lustyx.ui.theme.JetBrainsMonoFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.zeunb174.lustyx.ui.theme.VelvetChrome
import io.github.zeunb174.lustyx.ui.theme.VelvetHairline
import io.github.zeunb174.lustyx.ui.theme.VelvetKeywordPill
import io.github.zeunb174.lustyx.ui.theme.VelvetMuted
import io.github.zeunb174.lustyx.ui.theme.VelvetSecondary
import io.github.zeunb174.lustyx.ui.theme.VelvetSurfaceVariant
import io.github.zeunb174.lustyx.ui.theme.VelvetText

private data class QuickChip(
    val label: String,
    val insertText: String,
    val cursorOffset: Int = insertText.length,
    val isKeyword: Boolean = false,
)

private val QUICK_CHIPS: List<QuickChip> = listOf(
    QuickChip("{}", "{}", 1),
    QuickChip("()", "()", 1),
    QuickChip("[]", "[]", 1),
    QuickChip("\"\"", "\"\"", 1),
    QuickChip("m\"\"", "m\"\"", 2),
    QuickChip("->", "-> "),
    QuickChip("~/", "~/ "),
    QuickChip("=", "= "),
    QuickChip(":", ": "),
    QuickChip(",", ", "),
    QuickChip(".", "."),
    QuickChip("//", "// "),
    QuickChip("foreplay", "foreplay", isKeyword = true),
    QuickChip("aftercare", "aftercare", isKeyword = true),
    QuickChip("touch", "touch ", isKeyword = true),
    QuickChip("chastity", "chastity ", isKeyword = true),
    QuickChip("pose", "pose ", isKeyword = true),
    QuickChip("moan()", "moan()", 5, isKeyword = true),
    QuickChip("climax", "climax ", isKeyword = true),
    QuickChip("caress", "caress ", isKeyword = true),
    QuickChip("probe", "probe ", isKeyword = true),
    QuickChip("deny", "deny ", isKeyword = true),
    QuickChip("partner()", "partner()", 8, isKeyword = true),
    QuickChip("swallow()", "swallow()", 8, isKeyword = true),
)

@Composable
fun QuickInputBar(
    onInsert: (text: String, cursorOffset: Int) -> Unit,
    onUndo: () -> Unit,
    onRedo: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        color = VelvetChrome,
    ) {
        Box {
            HorizontalDivider(
                modifier = Modifier.align(Alignment.TopCenter),
                color = VelvetHairline,
                thickness = 0.5.dp,
            )
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(40.dp)
                    .padding(horizontal = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(
                    modifier = Modifier
                        .padding(start = 4.dp, end = 2.dp)
                        .clip(RoundedCornerShape(6.dp))
                        .background(VelvetSurfaceVariant)
                        .clickable { onInsert("    ", 4) }
                        .padding(horizontal = 8.dp, vertical = 5.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        text = "Tab",
                        color = VelvetText,
                        fontSize = 11.sp,
                        fontFamily = JetBrainsMonoFamily,
                        fontWeight = FontWeight.Medium,
                    )
                }

                IconButton(
                    onClick = onUndo,
                    modifier = Modifier.size(30.dp),
                ) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Filled.Undo,
                        contentDescription = "실행 취소",
                        tint = VelvetMuted,
                        modifier = Modifier.size(16.dp),
                    )
                }

                IconButton(
                    onClick = onRedo,
                    modifier = Modifier.size(30.dp),
                ) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Filled.Redo,
                        contentDescription = "다시 실행",
                        tint = VelvetMuted,
                        modifier = Modifier.size(16.dp),
                    )
                }

                VerticalDivider(
                    modifier = Modifier
                        .height(18.dp)
                        .padding(horizontal = 4.dp),
                    color = VelvetHairline,
                    thickness = 0.5.dp,
                )

                LazyRow(
                    modifier = Modifier.weight(1f),
                    contentPadding = PaddingValues(horizontal = 4.dp),
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    items(QUICK_CHIPS) { chip ->
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(6.dp))
                                .background(if (chip.isKeyword) VelvetKeywordPill else VelvetSurfaceVariant)
                                .clickable { onInsert(chip.insertText, chip.cursorOffset) }
                                .padding(horizontal = 8.dp, vertical = 5.dp),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(
                                text = chip.label,
                                color = if (chip.isKeyword) VelvetSecondary else VelvetText,
                                fontSize = 11.5.sp,
                                fontFamily = JetBrainsMonoFamily,
                                fontWeight = if (chip.isKeyword) FontWeight.Medium else FontWeight.Normal,
                            )
                        }
                    }
                }
            }
        }
    }
}
