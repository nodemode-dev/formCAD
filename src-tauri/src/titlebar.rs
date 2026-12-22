use std::path::PathBuf;

use tauri::{AppHandle, Manager, Runtime};

const FILE: &str = "titlebar.json";

fn file<R: Runtime>(app: &AppHandle<R>) -> Option<PathBuf> {
    app.path().app_config_dir().ok().map(|dir| dir.join(FILE))
}

fn choice<R: Runtime>(app: &AppHandle<R>) -> Option<bool> {
    let text = std::fs::read_to_string(file(app)?).ok()?;
    serde_json::from_str::<serde_json::Value>(&text).ok()?.get("desktop")?.as_bool()
}

pub fn desktop_titlebar<R: Runtime>(app: &AppHandle<R>) -> bool {
    cfg!(target_os = "linux") && choice(app).unwrap_or(false)
}

pub fn decorated<R: Runtime>(app: &AppHandle<R>) -> bool {
    cfg!(target_os = "macos") || desktop_titlebar(app)
}

pub fn script<R: Runtime>(app: &AppHandle<R>) -> String {
    let said = match (decorated(app), choice(app)) {
        (true, _) => "desktop",
        (false, None) => "unset",
        (false, Some(_)) => "own",
    };
    format!("window.__FORMCAD_TITLEBAR = {said:?};")
}

#[tauri::command]
pub fn titlebar_set<R: Runtime>(app: AppHandle<R>, desktop: bool) -> Result<bool, String> {
    if !cfg!(target_os = "linux") {
        return Ok(decorated(&app));
    }
    let path = file(&app).ok_or_else(|| "FormCAD cannot tell where its config folder is.".to_string())?;
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    }
    std::fs::write(&path, format!("{{\"desktop\":{desktop}}}\n")).map_err(|e| e.to_string())?;
    if let Some(window) = app.get_webview_window("main") {
        window.set_decorations(desktop).map_err(|e| e.to_string())?;
    }
    Ok(desktop)
}
