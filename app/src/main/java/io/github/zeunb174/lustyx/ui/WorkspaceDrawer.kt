package io.github.zeunb174.lustyx.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.InsertDriveFile
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Code
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.DriveFileRenameOutline
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import io.github.zeunb174.lustyx.ui.theme.JetBrainsMonoFamily
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.zeunb174.lustyx.R
import io.github.zeunb174.lustyx.runtime.RuntimeInfo
import io.github.zeunb174.lustyx.ui.theme.VelvetAccent
import io.github.zeunb174.lustyx.ui.theme.VelvetAccentTint
import io.github.zeunb174.lustyx.ui.theme.VelvetDrawerBg
import io.github.zeunb174.lustyx.ui.theme.VelvetError
import io.github.zeunb174.lustyx.ui.theme.VelvetHairline
import io.github.zeunb174.lustyx.ui.theme.VelvetMuted
import io.github.zeunb174.lustyx.ui.theme.VelvetSecondary
import io.github.zeunb174.lustyx.ui.theme.VelvetSurface
import io.github.zeunb174.lustyx.ui.theme.VelvetSurfaceVariant
import io.github.zeunb174.lustyx.ui.theme.VelvetText
import io.github.zeunb174.lustyx.workspace.ExampleSpec

@Composable
fun WorkspaceDrawer(
    runtimeInfo: RuntimeInfo?,
    runtimeError: String?,
    files: List<String>,
    activeSavedFile: String?,
    activeExampleId: String?,
    examples: List<ExampleSpec>,
    onSelectFile: (String) -> Unit,
    onCreateDraft: () -> Unit,
    onRenameFile: (String) -> Unit,
    onDeleteFile: (String) -> Unit,
    onSelectExample: (ExampleSpec) -> Unit,
) {
    ModalDrawerSheet(
        modifier = Modifier.width(292.dp),
        drawerContainerColor = VelvetDrawerBg,
        drawerContentColor = VelvetText,
    ) {
        Column(
            modifier = Modifier
                .fillMaxHeight()
                .padding(vertical = 14.dp),
        ) {
            // Editorial brand header with Alili avatar
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Image(
                    painter = painterResource(id = R.drawable.alili_avatar),
                    contentDescription = "Erxe Alili",
                    contentScale = ContentScale.Crop,
                    modifier = Modifier
                        .size(40.dp)
                        .clip(CircleShape)
                        .border(1.dp, VelvetAccent.copy(alpha = 0.55f), CircleShape),
                )
                Spacer(modifier = Modifier.width(12.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "Lustyx",
                        fontSize = 18.sp,
                        fontWeight = FontWeight.Bold,
                        color = VelvetText,
                    )
                    val badge = when {
                        runtimeInfo != null ->
                            "v${runtimeInfo.lustyxVersion} · Python ${runtimeInfo.pythonVersion}"
                        runtimeError != null -> "초기화 오류: $runtimeError"
                        else -> "런타임 초기화 중..."
                    }
                    Text(
                        text = badge,
                        fontSize = 11.sp,
                        fontFamily = JetBrainsMonoFamily,
                        color = if (runtimeError != null) VelvetError else VelvetSecondary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }

            Spacer(modifier = Modifier.height(12.dp))
            HorizontalDivider(color = VelvetHairline, thickness = 0.5.dp)

            LazyColumn(
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f)
                    .padding(horizontal = 10.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                item {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(top = 10.dp, bottom = 2.dp, start = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "내 파일",
                            fontSize = 11.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = VelvetMuted,
                            modifier = Modifier.weight(1f),
                        )
                        TextButton(onClick = onCreateDraft) {
                            Icon(
                                imageVector = Icons.Default.Add,
                                contentDescription = null,
                                tint = VelvetAccent,
                                modifier = Modifier.size(15.dp),
                            )
                            Spacer(modifier = Modifier.width(2.dp))
                            Text(
                                text = "새 파일",
                                color = VelvetAccent,
                                fontSize = 11.5.sp,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                    }
                }

                if (files.isEmpty()) {
                    item {
                        Text(
                            text = "저장된 파일 없음",
                            fontSize = 11.5.sp,
                            color = VelvetMuted.copy(alpha = 0.7f),
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 10.dp),
                        )
                    }
                } else {
                    items(files, key = { "file:$it" }) { fileName ->
                        val isActive = fileName == activeSavedFile
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clip(RoundedCornerShape(7.dp))
                                .background(if (isActive) VelvetAccentTint else VelvetSurface.copy(alpha = 0.4f))
                                .clickable { onSelectFile(fileName) }
                                .padding(end = 2.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Box(
                                modifier = Modifier
                                    .width(3.dp)
                                    .height(36.dp)
                                    .background(if (isActive) VelvetAccent else VelvetDrawerBg.copy(alpha = 0f)),
                            )
                            Spacer(modifier = Modifier.width(8.dp))
                            Icon(
                                imageVector = if (fileName.endsWith(".lx", ignoreCase = true)) {
                                    Icons.Default.Code
                                } else {
                                    Icons.AutoMirrored.Filled.InsertDriveFile
                                },
                                contentDescription = null,
                                tint = if (isActive) VelvetAccent else VelvetSecondary.copy(alpha = 0.75f),
                                modifier = Modifier.size(15.dp),
                            )
                            Spacer(modifier = Modifier.width(8.dp))
                            Text(
                                text = fileName,
                                color = if (isActive) VelvetText else VelvetText.copy(alpha = 0.8f),
                                fontFamily = JetBrainsMonoFamily,
                                fontSize = 12.sp,
                                fontWeight = if (isActive) FontWeight.SemiBold else FontWeight.Normal,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                modifier = Modifier.weight(1f),
                            )
                            IconButton(
                                onClick = { onRenameFile(fileName) },
                                modifier = Modifier.size(28.dp),
                            ) {
                                Icon(
                                    imageVector = Icons.Default.DriveFileRenameOutline,
                                    contentDescription = "이름 변경",
                                    tint = VelvetMuted,
                                    modifier = Modifier.size(14.dp),
                                )
                            }
                            IconButton(
                                onClick = { onDeleteFile(fileName) },
                                modifier = Modifier.size(28.dp),
                            ) {
                                Icon(
                                    imageVector = Icons.Default.Delete,
                                    contentDescription = "삭제",
                                    tint = VelvetMuted,
                                    modifier = Modifier.size(14.dp),
                                )
                            }
                        }
                    }
                }

                item {
                    Spacer(modifier = Modifier.height(10.dp))
                    HorizontalDivider(color = VelvetHairline, thickness = 0.5.dp)
                    Text(
                        text = "공식 예제",
                        fontSize = 11.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = VelvetMuted,
                        modifier = Modifier.padding(top = 12.dp, bottom = 6.dp, start = 6.dp),
                    )
                }

                items(examples, key = { "ex:${it.id}" }) { example ->
                    val isExActive = example.id == activeExampleId
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(7.dp))
                            .background(if (isExActive) VelvetAccentTint else VelvetSurface.copy(alpha = 0.65f))
                            .clickable { onSelectExample(example) }
                            .padding(horizontal = 11.dp, vertical = 9.dp),
                        verticalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = example.title,
                                color = VelvetText,
                                fontSize = 12.5.sp,
                                fontWeight = FontWeight.SemiBold,
                                modifier = Modifier.weight(1f),
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            if (example.files.size > 1) {
                                Box(
                                    modifier = Modifier
                                        .clip(RoundedCornerShape(4.dp))
                                        .background(VelvetSurfaceVariant)
                                        .padding(horizontal = 5.dp, vertical = 2.dp),
                                ) {
                                    Text(
                                        text = "${example.files.size}개",
                                        color = VelvetSecondary,
                                        fontSize = 9.5.sp,
                                        fontWeight = FontWeight.Medium,
                                    )
                                }
                            }
                        }
                        Text(
                            text = example.subtitle,
                            color = VelvetMuted,
                            fontSize = 11.sp,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }

                item {
                    Spacer(modifier = Modifier.height(12.dp))
                }
            }
        }
    }
}
