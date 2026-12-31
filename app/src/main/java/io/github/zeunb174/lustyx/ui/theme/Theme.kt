package io.github.zeunb174.lustyx.ui.theme

import android.os.Build
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.LocalContext

private val VelvetDarkColorScheme = darkColorScheme(
    primary = VelvetAccent,
    onPrimary = VelvetText,
    secondary = VelvetSecondary,
    onSecondary = VelvetBg,
    tertiary = VelvetWarn,
    background = VelvetBg,
    onBackground = VelvetText,
    surface = VelvetSurface,
    onSurface = VelvetText,
    surfaceVariant = VelvetSurfaceVariant,
    onSurfaceVariant = VelvetMuted,
    outline = VelvetBorder,
    error = VelvetError,
    onError = VelvetBg,
)

private val VelvetLightColorScheme = lightColorScheme(
    primary = VelvetAccent,
    secondary = VelvetSecondary,
    tertiary = VelvetWarn,
    error = VelvetError,
)

@Composable
fun LustyxTheme(
    darkTheme: Boolean = true,
    dynamicColor: Boolean = false,
    content: @Composable () -> Unit,
) {
    val colorScheme = when {
        dynamicColor && (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) -> {
            val context = LocalContext.current
            if (darkTheme) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context)
        }
        darkTheme -> VelvetDarkColorScheme
        else -> VelvetLightColorScheme
    }

    MaterialTheme(
        colorScheme = colorScheme,
        typography = Typography,
        content = content,
    )
}
