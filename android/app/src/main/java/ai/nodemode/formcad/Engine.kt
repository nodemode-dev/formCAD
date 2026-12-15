package ai.nodemode.formcad

import android.content.Context
import android.os.Handler
import android.os.Looper
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.util.concurrent.Executors

class Engine(private val context: Context) {
    data class Address(val origin: String, val key: String, val token: String)

    private val worker = Executors.newSingleThreadExecutor { task -> Thread(task, "formcad-python").apply { isDaemon = true } }
    private val main = Handler(Looper.getMainLooper())
    private val waiting = mutableListOf<(Result<Address>) -> Unit>()
    private var outcome: Result<Address>? = null
    private var starting = false

    fun whenReady(done: (Result<Address>) -> Unit) {
        outcome?.let { done(it); return }
        waiting.add(done)
        if (starting) return
        starting = true
        worker.execute {
            val result = runCatching {
                if (!Python.isStarted()) Python.start(AndroidPlatform(context))
                val said = Python.getInstance().getModule("formcad_android")
                    .callAttr("start", context.filesDir.absolutePath, "", "", context.applicationInfo.nativeLibraryDir).toString()
                val parts = said.split("\n", limit = 3)
                require(parts.size == 3 && parts[0].startsWith("http://127.0.0.1:")) { "the engine gave no address" }
                Address(parts[0], parts[1], parts[2])
            }
            result.onSuccess { EngineProvider.publish(it.origin, it.key, "/mcp") }.onFailure { EngineProvider.clear() }
            main.post {
                outcome = result
                starting = false
                val calls = waiting.toList()
                waiting.clear()
                calls.forEach { it(result) }
            }
        }
    }
}
