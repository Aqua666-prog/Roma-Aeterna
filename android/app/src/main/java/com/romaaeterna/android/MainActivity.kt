package com.romaaeterna.android

import android.app.Application
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import com.chaquo.python.Python
import com.chaquo.python.PyObject
import com.chaquo.python.android.AndroidPlatform
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONObject
import org.json.JSONArray
import java.io.File
import java.security.MessageDigest
import java.util.zip.ZipInputStream

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme(colorScheme = darkColorScheme(
                primary = Color(0xFFE5C47E), onPrimary = Color(0xFF322000),
                secondary = Color(0xFFC7A56D), background = Color(0xFF171411),
                surface = Color(0xFF211C17), surfaceVariant = Color(0xFF372D24),
                onSurface = Color(0xFFF0E4CC)
            )) { RomaScreen() }
        }
    }
}

private data class Entry(val key: String, val title: String, val hint: String)
private data class Section(val title: String, val items: List<Entry>)
private data class Prompt(val id: Int, val label: String, val kind: String, val options: List<String>)
private data class Snapshot(
    val phase: String = "loading",
    val output: String = "",
    val error: String? = null,
    val hasSave: Boolean = false,
    val stats: Map<String, String> = emptyMap(),
    val sections: List<Section> = emptyList(),
    val prompt: Prompt? = null,
    val atlas: String? = null,
    val mapError: String? = null
) {
    companion object {
        fun parse(raw: String): Snapshot {
            val obj = JSONObject(raw)
            val player = obj.optJSONObject("player")
            val stats = player?.let { p ->
                p.keys().asSequence().associateWith { p.optString(it, "—") }
            }.orEmpty()
            val sections = obj.optJSONArray("sections").objects().map { section ->
                Section(section.optString("title"), section.optJSONArray("items").objects().map {
                    Entry(it.getString("key"), it.optString("title"), it.optString("hint"))
                })
            }
            val prompt = obj.optJSONObject("prompt")?.let {
                val choices = it.optJSONArray("options") ?: JSONArray()
                Prompt(it.getInt("id"), it.optString("label"), it.optString("kind"),
                    (0 until choices.length()).map(choices::getString))
            }
            return Snapshot(obj.optString("phase"), obj.optString("output"),
                if (obj.isNull("error")) null else obj.optString("error"),
                obj.optBoolean("hasSave"), stats, sections, prompt,
                obj.optJSONObject("atlas")?.toString(),
                if (obj.isNull("mapError")) null else obj.optString("mapError"))
        }
    }
}

private fun JSONArray?.objects(): List<JSONObject> =
    if (this == null) emptyList() else (0 until length()).mapNotNull { optJSONObject(it) }

private object EngineRuntime {
    @Synchronized fun prepare(app: Application): PyObject {
        // The archive contains the unchanged desktop engine and its data.
        // Store it separately from durable campaign data, with a content hash.
        val root = File(app.filesDir, "engine")
        val digest = MessageDigest.getInstance("SHA-256")
        app.assets.open("roma-engine.zip").use { stream ->
            val bytes = ByteArray(128 * 1024)
            while (true) {
                val n = stream.read(bytes)
                if (n < 0) break
                digest.update(bytes, 0, n)
            }
        }
        val version = digest.digest().joinToString("") { "%02x".format(it.toInt() and 255) }
        val runtime = File(root, version)
        if (!File(runtime, ".complete").isFile) {
            val staging = File(root, "$version.tmp")
            staging.deleteRecursively()
            check(staging.mkdirs()) { "Cannot create engine directory" }
            val base = staging.canonicalPath + File.separator
            try {
                ZipInputStream(app.assets.open("roma-engine.zip")).use { zip ->
                    while (true) {
                        val entry = zip.nextEntry ?: break
                        val file = File(staging, entry.name)
                        require(file.canonicalPath.startsWith(base)) { "Invalid engine archive path" }
                        if (entry.isDirectory) file.mkdirs()
                        else {
                            file.parentFile?.mkdirs()
                            file.outputStream().use { zip.copyTo(it) }
                        }
                        zip.closeEntry()
                    }
                }
                check(File(staging, "roma_aeterna.py").isFile) { "Engine is missing" }
                File(staging, ".complete").writeText(version)
                runtime.deleteRecursively()
                check(staging.renameTo(runtime)) { "Cannot install engine" }
            } finally { staging.deleteRecursively() }
        }
        // Old engine installations are disposable; campaign files are not.
        root.listFiles()?.filter { it != runtime }?.forEach { it.deleteRecursively() }
        if (!Python.isStarted()) Python.start(AndroidPlatform(app))
        val module = Python.getInstance().getModule("roma_android_bridge")
        module.callAttr("start", runtime.absolutePath, File(app.filesDir, "campaigns").absolutePath)
        return module
    }
}

class RomaViewModel(app: Application) : AndroidViewModel(app) {
    private val _raw = MutableStateFlow("""{"phase":"loading"}""")
    val raw = _raw.asStateFlow()
    private var module: PyObject? = null

    init {
        viewModelScope.launch {
            try {
                module = withContext(Dispatchers.IO) { EngineRuntime.prepare(app) }
                while (isActive) {
                    _raw.value = withContext(Dispatchers.IO) {
                        requireNotNull(module).callAttr("poll").toString()
                    }
                    delay(200)
                }
            } catch (e: kotlinx.coroutines.CancellationException) { throw e }
            catch (e: Exception) { showError(e) }
        }
    }

    private fun showError(e: Exception) {
        _raw.value = JSONObject().put("phase", "fatal")
            .put("error", e.stackTraceToString()).toString()
    }

    fun submit(key: String) = send("submit", key)
    fun answer(id: Int, value: String) = send("reply", id, value)

    private fun send(name: String, vararg args: Any) {
        viewModelScope.launch {
            try {
                withContext(Dispatchers.IO) {
                    val m = requireNotNull(module)
                    m.callAttr(name, *args)
                    _raw.value = m.callAttr("poll").toString()
                }
            } catch (e: kotlinx.coroutines.CancellationException) { throw e }
            catch (e: Exception) { showError(e) }
        }
    }
}

@Composable
private fun RomaScreen(vm: RomaViewModel = viewModel()) {
    val raw by vm.raw.collectAsState()
    val state = remember(raw) { Snapshot.parse(raw) }
    var answer by remember(state.prompt?.id) { mutableStateOf("") }
    var confirmNew by remember { mutableStateOf(false) }
    var confirmTurn by remember { mutableStateOf(false) }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background
    ) { padding ->
        LazyColumn(
            modifier = Modifier.fillMaxSize().padding(padding)
                .windowInsetsPadding(WindowInsets.safeDrawing).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
            contentPadding = PaddingValues(vertical = 18.dp)
        ) {
            item {
                Text("S · P · Q · R", color = MaterialTheme.colorScheme.primary,
                    style = MaterialTheme.typography.labelLarge)
                Text("ROMA AETERNA", style = MaterialTheme.typography.headlineMedium,
                    fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
                Text("IMPERIVM ANDROID · ALPHA", style = MaterialTheme.typography.labelMedium)
            }
            if (state.stats.isNotEmpty()) item { Dashboard(state.stats) }
            when (state.phase) {
                "loading", "busy" -> item {
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                    Text(if (state.phase == "loading") "Подготовка игрового движка…" else "Исполняется приказ…")
                }
                "home" -> item {
                    Button(onClick = { if (state.hasSave) confirmNew = true else vm.submit("new") },
                        modifier = Modifier.fillMaxWidth()) { Text("Новая кампания") }
                    OutlinedButton(onClick = { vm.submit("continue") }, enabled = state.hasSave,
                        modifier = Modifier.fillMaxWidth()) { Text("Продолжить кампанию") }
                }
                "ready" -> {
                    state.atlas?.let { map -> item { StrategicAtlas(map) { vm.submit("1") } } }
                    state.mapError?.let { error -> item { Text("Карта недоступна: $error") } }
                    item {
                        Button(onClick = { confirmTurn = true }, modifier = Modifier.fillMaxWidth()) {
                            Text("Завершить ход")
                        }
                    }
                    state.sections.forEach { section ->
                        item { Text(section.title, style = MaterialTheme.typography.titleLarge,
                            color = MaterialTheme.colorScheme.primary) }
                        items(section.items.filter { it.key != "4" }, key = { it.key }) { entry ->
                            OutlinedCard(onClick = { vm.submit(entry.key) }, modifier = Modifier.fillMaxWidth()) {
                                Column(Modifier.padding(14.dp)) {
                                    Text(entry.title, style = MaterialTheme.typography.titleMedium)
                                    Text(entry.hint, style = MaterialTheme.typography.bodySmall)
                                }
                            }
                        }
                    }
                }
                "finished" -> item { Text("Кампания завершена. Закройте приложение.") }
                "fatal" -> item {
                    Text("Ошибка игрового движка", color = MaterialTheme.colorScheme.error)
                    Text("Перезапустите приложение. Последнее завершённое сохранение доступно.")
                    SelectionContainer { Text(state.error.orEmpty()) }
                }
            }
            if (state.output.isNotBlank()) item {
                ElevatedCard(Modifier.fillMaxWidth()) {
                    SelectionContainer {
                        Text(state.output, Modifier.padding(12.dp),
                            style = MaterialTheme.typography.bodyMedium)
                    }
                }
            }
            state.prompt?.let { p ->
                item {
                    ElevatedCard(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (p.label.isNotBlank()) Text(p.label, style = MaterialTheme.typography.titleMedium)
                            when (p.kind) {
                                "choice" -> p.options.chunked(3).forEach { row ->
                                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                        row.forEach { option ->
                                            OutlinedButton(onClick = { vm.answer(p.id, option) },
                                                modifier = Modifier.weight(1f)) { Text(option) }
                                        }
                                    }
                                }
                                "continue" -> Button(onClick = { vm.answer(p.id, "") },
                                    modifier = Modifier.fillMaxWidth()) { Text("Продолжить") }
                                else -> {
                                    OutlinedTextField(value = answer, onValueChange = { answer = it },
                                        label = { Text("Ваш ответ") }, singleLine = true,
                                        modifier = Modifier.fillMaxWidth())
                                    Button(onClick = { vm.answer(p.id, answer) },
                                        modifier = Modifier.fillMaxWidth()) { Text("Подтвердить") }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    if (confirmNew) AlertDialog(
        onDismissRequest = { confirmNew = false },
        title = { Text("Новая кампания?") },
        text = { Text("После завершения создания персонажа прежняя кампания будет заменена.") },
        confirmButton = { TextButton(onClick = { confirmNew = false; vm.submit("new") }) { Text("Начать") } },
        dismissButton = { TextButton(onClick = { confirmNew = false }) { Text("Отмена") } }
    )
    if (confirmTurn) AlertDialog(
        onDismissRequest = { confirmTurn = false },
        title = { Text("Завершить ход?") },
        text = { Text("Начнётся следующий цикл экономики, дипломатии и военных кампаний.") },
        confirmButton = { TextButton(onClick = { confirmTurn = false; vm.submit("4") }) { Text("Продолжить") } },
        dismissButton = { TextButton(onClick = { confirmTurn = false }) { Text("Отмена") } }
    )
}

@Composable
private fun Dashboard(stats: Map<String, String>) {
    ElevatedCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stats["name"].orEmpty(), style = MaterialTheme.typography.titleLarge)
            Text("AUC " + stats["year"] + " · Ход " + stats["turn"])
            listOf(
                listOf("Казна" to "gold", "Зерно" to "grain", "Слава" to "glory"),
                listOf("Сенат" to "senate_rep", "Народ" to "people_rep", "Мораль" to "morale")
            ).forEach { group ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    group.forEach { (label, key) ->
                        Column(Modifier.weight(1f)) {
                            Text(label, style = MaterialTheme.typography.labelMedium)
                            Text(stats[key] ?: "—", color = MaterialTheme.colorScheme.primary,
                                style = MaterialTheme.typography.titleLarge)
                        }
                    }
                }
            }
        }
    }
}
