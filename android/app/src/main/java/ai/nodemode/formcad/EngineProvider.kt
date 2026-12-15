package ai.nodemode.formcad

import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.content.pm.PackageManager
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri

class EngineProvider : ContentProvider() {
    data class Engine(val pkg: String, val address: String, val key: String, val mcp: String)

    companion object {
        const val PERMISSION = "ai.nodemode.form.permission.ENGINE"
        const val PATH = "engine"
        private val COLUMNS = arrayOf("address", "key", "mcp")

        @Volatile
        private var current: Array<String>? = null

        fun publish(address: String, key: String, mcp: String = "") {
            current = arrayOf(address, key, mcp)
        }

        fun withdraw() {
            current = null
        }

        fun authority(pkg: String): String = "$pkg.engine"

        fun query(context: Context, pkg: String): Engine? = runCatching {
            context.contentResolver.query(Uri.parse("content://${authority(pkg)}/$PATH"), COLUMNS, null, null, null)?.use { rows ->
                if (!rows.moveToFirst()) return@use null
                Engine(pkg, rows.getString(0).orEmpty(), rows.getString(1).orEmpty(), rows.getString(2).orEmpty())
            }
        }.getOrNull()

        fun installed(context: Context, pkg: String): Boolean = runCatching { context.packageManager.getPackageInfo(pkg, 0) }.isSuccess

        fun holders(context: Context): List<String> = runCatching {
            context.packageManager.getPackagesHoldingPermissions(arrayOf(PERMISSION), PackageManager.GET_PERMISSIONS).map { it.packageName }
        }.getOrDefault(emptyList())
    }

    override fun onCreate(): Boolean = true

    override fun query(uri: Uri, projection: Array<out String>?, selection: String?, selectionArgs: Array<out String>?, sortOrder: String?): Cursor {
        val rows = MatrixCursor(COLUMNS)
        val row = current
        if (uri.pathSegments == listOf(PATH) && row != null) rows.addRow(row)
        return rows
    }

    override fun getType(uri: Uri): String? = null

    override fun insert(uri: Uri, values: ContentValues?): Uri? = null

    override fun delete(uri: Uri, selection: String?, selectionArgs: Array<out String>?): Int = 0

    override fun update(uri: Uri, values: ContentValues?, selection: String?, selectionArgs: Array<out String>?): Int = 0
}
