package ai.nodemode.formcad

import android.app.Application

class FormcadApp : Application() {
    val engine: Engine by lazy { Engine(this) }
}
