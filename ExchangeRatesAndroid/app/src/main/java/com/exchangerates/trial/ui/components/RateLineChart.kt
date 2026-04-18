package com.exchangerates.trial.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.unit.dp
import com.exchangerates.trial.data.ChartPoint
import com.exchangerates.trial.domain.fmtNum
import kotlin.math.max

@Composable
fun RateLineChart(points: List<ChartPoint>, modifier: Modifier = Modifier) {
    val line = Color(0xFFC62828)
    val fill = Color(0x33FDE8EA)
    val border = Color(0xFFDCDCDC)
    val grid = Color(0xFFCFCFCF)
    val cross = Color(0xFF4F46E5)

    var selIdx by remember(points) { mutableIntStateOf(if (points.size >= 2) points.size - 1 else 0) }
    var selOn by remember { mutableStateOf(false) }

    Canvas(
        modifier
            .fillMaxWidth()
            .height(260.dp)
            .pointerInput(points) {
                detectTapGestures { off ->
                    if (points.size < 2) return@detectTapGestures
                    val padL = 58f
                    val padR = 16f
                    val w = size.width - padL - padR
                    val x = off.x.coerceIn(padL, padL + w)
                    val n = points.size
                    val idx = ((x - padL) / max(1f, w) * max(1, n - 1)).toInt().coerceIn(0, n - 1)
                    selIdx = idx
                    selOn = true
                }
            }
            .pointerInput(points) {
                detectDragGestures(
                    onDragStart = { selOn = true },
                    onDragEnd = { },
                    onDragCancel = { },
                    onDrag = { change, _ ->
                        if (points.size < 2) return@detectDragGestures
                        val padL = 58f
                        val padR = 16f
                        val w = size.width - padL - padR
                        val x = change.position.x.coerceIn(padL, padL + w)
                        val n = points.size
                        val idx = ((x - padL) / max(1f, w) * max(1, n - 1)).toInt().coerceIn(0, n - 1)
                        selIdx = idx
                        selOn = true
                    },
                )
            },
    ) {
        if (points.size < 2) return@Canvas
        val padL = 58f
        val padR = 16f
        val padT = 18f
        val padB = 38f
        val w = size.width - padL - padR
        val h = size.height - padT - padB
        val ys = points.map { it.value }
        var ymin = ys.minOrNull() ?: 0.0
        var ymax = ys.maxOrNull() ?: 1.0
        if (ymin == ymax) {
            ymin -= 1
            ymax += 1
        }
        val span = (ymax - ymin).coerceAtLeast(1e-12)
        val n = points.size
        fun xAt(i: Int) = padL + w * i / max(1, n - 1).toFloat()
        fun yAt(v: Double) = padT + h * (1.0 - (v - ymin) / span).toFloat()

        // Y grid + labels
        val yTicks = 5
        val yPaint = android.graphics.Paint().apply {
            isAntiAlias = true
            textSize = 26f
            color = android.graphics.Color.parseColor("#475569")
        }
        for (i in 0..yTicks) {
            val t = i / yTicks.toFloat()
            val y = padT + h * t
            drawLine(grid, Offset(padL, y), Offset(padL + w, y), 1f)
            val v = ymax - (ymax - ymin) * t
            drawContext.canvas.nativeCanvas.drawText(fmtNum(v), 6f, y + 9f, yPaint)
        }

        // X labels (4)
        val xPaint = android.graphics.Paint().apply {
            isAntiAlias = true
            textSize = 24f
            color = android.graphics.Color.parseColor("#64748b")
        }
        val xTicks = 4
        for (i in 0..xTicks) {
            val idx = (i * (n - 1) / xTicks.toFloat()).toInt().coerceIn(0, n - 1)
            val x = xAt(idx)
            val lbl = points[idx].label.take(10)
            val tw = xPaint.measureText(lbl)
            drawContext.canvas.nativeCanvas.drawText(lbl, x - tw / 2f, padT + h + 30f, xPaint)
        }

        drawLine(border, Offset(padL, padT), Offset(padL + w, padT), 1f)
        drawLine(border, Offset(padL, padT + h), Offset(padL + w, padT + h), 1f)
        drawLine(border, Offset(padL, padT), Offset(padL, padT + h), 1f)
        drawLine(border, Offset(padL + w, padT), Offset(padL + w, padT + h), 1f)
        val path = Path()
        path.moveTo(xAt(0), yAt(points[0].value))
        for (i in 1 until n) {
            path.lineTo(xAt(i), yAt(points[i].value))
        }
        val fp = Path()
        fp.moveTo(xAt(0), padT + h)
        for (i in 0 until n) {
            fp.lineTo(xAt(i), yAt(points[i].value))
        }
        fp.lineTo(xAt(n - 1), padT + h)
        fp.close()
        drawPath(fp, fill)
        drawPath(path, line, style = Stroke(width = 3f))

        // Touch crosshair + tooltip
        val idx = selIdx.coerceIn(0, n - 1)
        val cx = xAt(idx)
        val cy = yAt(points[idx].value)
        if (selOn) {
            drawLine(cross, Offset(cx, padT), Offset(cx, padT + h), 2f)
            drawCircle(cross, 6f, center = Offset(cx, cy))

            val tip = "${points[idx].label.take(10)}  ${fmtNum(points[idx].value)}"
            val tipText = android.graphics.Paint().apply {
                isAntiAlias = true
                textSize = 26f
                color = android.graphics.Color.WHITE
            }
            val tw = tipText.measureText(tip)
            val pad = 12f
            val bx = (cx - tw / 2f - pad).coerceIn(padL, padL + w - (tw + pad * 2))
            val by = (cy - 56f).coerceIn(padT, padT + h - 56f)
            drawRoundRect(
                color = Color(0xFF312E81),
                topLeft = Offset(bx, by),
                size = Size(tw + pad * 2, 44f),
                cornerRadius = androidx.compose.ui.geometry.CornerRadius(12f, 12f),
            )
            drawContext.canvas.nativeCanvas.drawText(tip, bx + pad, by + 30f, tipText)
        }
    }
}
