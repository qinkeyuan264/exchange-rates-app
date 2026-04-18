package com.exchangerates.trial.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val Purple = Color(0xFF4F46E5)
private val Bg = Color(0xFFF5F3FF)
private val Amber = Color(0xFFD97706)

private val LightColors = lightColorScheme(
    primary = Purple,
    onPrimary = Color.White,
    primaryContainer = Color(0xFFE0E7FF),
    secondary = Amber,
    surface = Color.White,
    background = Bg,
)

@Composable
fun ExchangeRatesTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = LightColors, content = content)
}
