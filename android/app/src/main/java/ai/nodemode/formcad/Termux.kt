package ai.nodemode.formcad

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.os.Handler
import android.os.Looper
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.atomic.AtomicInteger

object Termux {
    const val PACKAGE = "com.termux"
    const val PERMISSION = "com.termux.permission.RUN_COMMAND"
    private const val SERVICE = "com.termux.app.RunCommandService"
    private const val ACTION = "com.termux.RUN_COMMAND"
    private const val EXTRA_PATH = "com.termux.RUN_COMMAND_PATH"
    private const val EXTRA_ARGUMENTS = "com.termux.RUN_COMMAND_ARGUMENTS"
    private const val EXTRA_WORKDIR = "com.termux.RUN_COMMAND_WORKDIR"
    private const val EXTRA_BACKGROUND = "com.termux.RUN_COMMAND_BACKGROUND"
    private const val EXTRA_PENDING = "com.termux.RUN_COMMAND_PENDING_INTENT"
    private const val RESULT = "result"
    private const val SHELL = "/data/data/com.termux/files/usr/bin/sh"
    private const val HOME = "/data/data/com.termux/files/home"
    private const val PROBE_MS = 8000L

    data class Agent(val id: String, val program: String, val label: String)

    val AGENTS = listOf(
        Agent("claude-code", "claude", "Claude Code"),
        Agent("codex", "codex", "Codex"),
        Agent("opencode", "opencode", "OpenCode"),
        Agent("grok-build", "grok", "Grok Build"),
    )

    val STEPS = listOf(
        "Allow this app to run commands in Termux (Android settings, Apps, this app, Permissions, Additional permissions, Run commands in Termux environment).",
        "In Termux, add the line allow-external-apps=true to ~/.termux/termux.properties, then run termux-reload-settings.",
    )

    data class State(val installed: Boolean, val permitted: Boolean, val answered: Boolean, val found: List<Agent>, val note: String) {
        fun ready(): Boolean = installed && permitted && answered

        fun json(): String = JSONObject()
            .put("installed", installed)
            .put("permitted", permitted)
            .put("answered", answered)
            .put("agents", JSONArray(found.map { JSONObject().put("id", it.id).put("program", it.program).put("label", it.label) }))
            .put("steps", JSONArray(if (installed && permitted && answered) emptyList() else STEPS))
            .put("note", note)
            .toString()
    }

    private val serial = AtomicInteger(0)

    fun installed(context: Context): Boolean = runCatching { context.packageManager.getPackageInfo(PACKAGE, 0) }.isSuccess

    fun permitted(context: Context): Boolean = context.checkSelfPermission(PERMISSION) == PackageManager.PERMISSION_GRANTED

    private fun command(context: Context, script: String, background: Boolean): Intent = Intent(ACTION)
        .setClassName(PACKAGE, SERVICE)
        .putExtra(EXTRA_PATH, SHELL)
        .putExtra(EXTRA_ARGUMENTS, arrayOf("-lc", script))
        .putExtra(EXTRA_WORKDIR, HOME)
        .putExtra(EXTRA_BACKGROUND, background)

    fun probe(context: Context, done: (State) -> Unit) {
        val main = Handler(Looper.getMainLooper())
        if (!installed(context)) return done(State(false, false, false, emptyList(), "Termux is not installed."))
        if (!permitted(context)) return done(State(true, false, false, emptyList(), "This app may not run commands in Termux yet."))
        val action = "${context.packageName}.TERMUX_RESULT.${serial.incrementAndGet()}"
        var finished = false
        lateinit var receiver: BroadcastReceiver
        fun finish(state: State) {
            if (finished) return
            finished = true
            runCatching { context.unregisterReceiver(receiver) }
            main.post { done(state) }
        }
        receiver = object : BroadcastReceiver() {
            override fun onReceive(ctx: Context, intent: Intent) {
                val result = intent.getBundleExtra(RESULT)
                val err = result?.getInt("err", 0) ?: 0
                val out = result?.getString("stdout").orEmpty()
                if (result == null || err != -1 && err != 0) {
                    finish(State(true, true, false, emptyList(), result?.getString("errmsg") ?: "Termux did not run the command."))
                    return
                }
                val names = out.lines().map { it.trim() }.filter { it.isNotEmpty() }.toSet()
                finish(State(true, true, true, AGENTS.filter { it.program in names }, ""))
            }
        }
        context.registerReceiver(receiver, IntentFilter(action), Context.RECEIVER_NOT_EXPORTED)
        val reply = PendingIntent.getBroadcast(context, serial.get(), Intent(action).setPackage(context.packageName), PendingIntent.FLAG_MUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val script = AGENTS.joinToString("; ") { "command -v ${it.program} >/dev/null 2>&1 && echo ${it.program}" } + "; true"
        val sent = runCatching { context.startService(command(context, script, true).putExtra(EXTRA_PENDING, reply)) }
        if (sent.isFailure || sent.getOrNull() == null) {
            finish(State(true, true, false, emptyList(), "Termux refused the command: allow-external-apps is not set."))
            return
        }
        main.postDelayed({ finish(State(true, true, false, emptyList(), "Termux did not answer: allow-external-apps may not be set.")) }, PROBE_MS)
    }

    fun start(context: Context, id: String, environment: Map<String, String> = emptyMap()): Boolean {
        val agent = AGENTS.firstOrNull { it.id == id } ?: return false
        if (!installed(context) || !permitted(context)) return false
        val exports = environment.entries.joinToString("") { (k, v) -> "export $k=${JSONObject.quote(v)}; " }
        return runCatching { context.startService(command(context, "${exports}exec ${agent.program}", false)) }.getOrNull() != null
    }
}
