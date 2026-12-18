package com.romaaeterna.android

import android.graphics.Bitmap
import android.graphics.Canvas as AndroidCanvas
import android.graphics.RectF
import android.graphics.Region
import androidx.core.graphics.PathParser
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.unit.dp
import com.caverock.androidsvg.SVG
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import org.json.JSONArray
import kotlin.math.min
import kotlin.math.roundToInt

private data class AtlasRegion(val name: String, val path: String, val x: Double, val y: Double,
                               val colors: JSONObject, val raw: JSONObject)
private fun JSONArray.rows() = (0 until length()).map { getJSONObject(it) }
private fun xml(value: String) = value.replace("&", "&amp;").replace("<", "&lt;")
    .replace(">", "&gt;").replace("\"", "&quot;")

@Composable
internal fun StrategicAtlas(raw: String, onManage: () -> Unit) {
    val atlas = remember(raw) { JSONObject(raw) }
    val width = atlas.getInt("width")
    val height = atlas.getInt("height")
    val modes = remember(raw) { atlas.getJSONArray("modes").rows() }
    val provinces = remember(raw) {
        atlas.getJSONArray("regions").rows().map {
            AtlasRegion(it.getString("name"), it.getString("path"), it.getDouble("x"),
                it.getDouble("y"), it.getJSONObject("colors"), it)
        }
    }
    val shapes = remember(provinces, width, height) {
        val clip = Region(0, 0, width, height)
        provinces.map { region ->
            Region().apply { setPath(requireNotNull(PathParser.createPathFromPathData(region.path)), clip) }
        }
    }
    var mode by remember { mutableStateOf("control") }
    var selected by remember { mutableStateOf<String?>(null) }
    var zoom by remember { mutableFloatStateOf(1f) }
    var pan by remember { mutableStateOf(Offset.Zero) }
    val svg = remember(raw, mode, selected) {
        buildString {
            append("<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"$width\" height=\"$height\" viewBox=\"0 0 $width $height\">")
            append("<rect width=\"100%\" height=\"100%\" fill=\"#0e1a24\"/>")
            provinces.forEach { p ->
                val color = p.colors.optString(mode, "#3a3f47")
                val border = if (p.name == selected) "#ffe2a1" else "#0b1017"
                val stroke = if (p.name == selected) 4 else 1.5
                append("<path d=\"${xml(p.path)}\" fill=\"$color\" stroke=\"$border\" stroke-width=\"$stroke\" stroke-linejoin=\"round\"/>")
            }
            provinces.forEach { p ->
                append("<text x=\"${p.x}\" y=\"${p.y}\" font-family=\"serif\" font-size=\"12\" text-anchor=\"middle\" fill=\"#f0e2c4\">${xml(p.name.uppercase())}</text>")
            }
            append("</svg>")
        }
    }
    // Render on a worker; using a bitmap avoids Picture hardware-canvas limitations.
    var bitmap by remember { mutableStateOf<Bitmap?>(null) }
    var renderError by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(svg, width, height) {
        renderError = null
        try {
            val rendered = withContext(Dispatchers.Default) {
                val result = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
                SVG.getFromString(svg).renderToCanvas(AndroidCanvas(result))
                result
            }
            bitmap = rendered
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            bitmap = null
            renderError = e.message ?: e.javaClass.simpleName
        }
    }
    ElevatedCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("TABVLA PROVINCIARVM", style = MaterialTheme.typography.titleLarge,
                color = MaterialTheme.colorScheme.primary)
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                modes.forEach { m ->
                    val key = m.getString("key")
                    FilterChip(selected = mode == key, onClick = { mode = key }, label = { Text(m.getString("title")) })
                }
            }
            Canvas(Modifier.fillMaxWidth().height(330.dp).clipToBounds()
                .pointerInput(width, height) {
                    detectTransformGestures { centroid, delta, scale, _ ->
                        val next = (zoom * scale).coerceIn(1f, 5f)
                        val center = Offset(size.width / 2f, size.height / 2f)
                        pan = if (next == 1f) Offset.Zero else
                            centroid - center - (centroid - center - pan) * (next / zoom) + delta
                        zoom = next
                    }
                }
                .pointerInput(shapes, provinces) {
                    detectTapGestures { tap ->
                        val scale = min(size.width.toFloat() / width, size.height.toFloat() / height) * zoom
                        val origin = Offset((size.width - width * scale) / 2f, (size.height - height * scale) / 2f) + pan
                        val world = (tap - origin) / scale
                        selected = shapes.indexOfLast { it.contains(world.x.roundToInt(), world.y.roundToInt()) }
                            .takeIf { it >= 0 }?.let { provinces[it].name }
                    }
                }) {
                drawRect(Color(0xFF0E1A24))
                val image = bitmap ?: return@Canvas
                val scale = min(size.width / width, size.height / height) * zoom
                val origin = Offset((size.width - width * scale) / 2f, (size.height - height * scale) / 2f) + pan
                drawIntoCanvas { canvas ->
                    canvas.nativeCanvas.drawBitmap(image, null, RectF(origin.x, origin.y,
                        origin.x + width * scale, origin.y + height * scale),
                        android.graphics.Paint(android.graphics.Paint.FILTER_BITMAP_FLAG))
                }
            }
            renderError?.let { Text("Ошибка отрисовки: $it", color = MaterialTheme.colorScheme.error) }
            TextButton(onClick = { zoom = 1f; pan = Offset.Zero; selected = null }) { Text("Сбросить вид") }
            val legend = modes.firstOrNull { it.optString("key") == mode }?.optJSONArray("legend")
            if (legend != null) {
                for (i in 0 until legend.length()) {
                    val pair = legend.getJSONArray(i)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Surface(color = Color(android.graphics.Color.parseColor(pair.getString(0))),
                            modifier = Modifier.size(14.dp)) {}
                        Text(pair.getString(1), style = MaterialTheme.typography.labelSmall)
                    }
                }
            }
            provinces.firstOrNull { it.name == selected }?.let { p ->
                val cities = p.raw.getJSONArray("cities")
                Text(p.name, style = MaterialTheme.typography.titleLarge)
                Text("Города под контролем Рима: ${p.raw.getInt("captured")} / ${cities.length()}")
                Text("Население: ${p.raw.getInt("population")} · Богатство: ${p.raw.getInt("wealth")} · Волнения: ${p.raw.getInt("unrest")}")
                Text("Религия: ${p.raw.optString("religion")}")
                Text((0 until cities.length()).joinToString(" · ") {
                    val city = cities.getJSONObject(it)
                    (if (city.optBoolean("captured")) "✓ " else "") + city.getString("name")
                }, style = MaterialTheme.typography.bodySmall)
            }
            OutlinedButton(onClick = onManage, modifier = Modifier.fillMaxWidth()) { Text("Управление провинциями") }
        }
    }
}
