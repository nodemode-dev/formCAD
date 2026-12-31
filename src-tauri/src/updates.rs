use std::path::Path;
use std::sync::Mutex;

use tauri::Manager;
use tauri_plugin_updater::{Update, UpdaterExt};

/// The new version that was downloaded and verified, until the person lets it be installed.
#[derive(Default)]
pub struct Waiting(Mutex<Option<(Update, Vec<u8>)>>);

/// FormPortal keeps a record `<version>.files.json` beside the folder of each version it installs.
fn kept_by_portal(folder: &Path) -> bool {
    folder.ancestors().any(|dir| match (dir.parent(), dir.file_name()) {
        (Some(parent), Some(name)) => {
            let mut record = name.to_os_string();
            record.push(".files.json");
            parent.join(record).is_file()
        }
        _ => false,
    })
}

fn replaceable(app: &tauri::AppHandle, folder: &Path) -> bool {
    if cfg!(target_os = "macos") {
        let place = folder.to_string_lossy();
        folder.ends_with("Contents/MacOS") && !place.contains("/AppTranslocation/") && !place.starts_with("/Volumes/")
    } else if cfg!(windows) {
        folder.join("uninstall.exe").is_file()
    } else {
        #[cfg(target_os = "linux")]
        {
            app.env().appimage.is_some()
        }
        #[cfg(not(target_os = "linux"))]
        {
            let _ = app;
            false
        }
    }
}

fn can_verify(app: &tauri::AppHandle) -> bool {
    app.config().plugins.0.get("updater").and_then(|given| given.get("pubkey")).and_then(|key| key.as_str()).is_some_and(|key| !key.trim().is_empty())
}

/// How this copy comes to a new version: "portal" when FormPortal installed it, "self" when it can replace itself,
/// "page" when the person downloads it (a package of the system, a portable copy, a build without a key).
#[tauri::command]
pub fn update_way(app: tauri::AppHandle) -> &'static str {
    let Some(folder) = crate::program_folder() else { return "page" };
    if kept_by_portal(&folder) {
        "portal"
    } else if can_verify(&app) && crate::portable_data().is_none() && replaceable(&app, &folder) {
        "self"
    } else {
        "page"
    }
}

/// Downloads the newest version and checks its signature. Answers its number, or nothing when the feed has none for this system.
#[tauri::command]
pub async fn update_download(app: tauri::AppHandle) -> Result<Option<String>, String> {
    let found = app.updater().map_err(|err| err.to_string())?.check().await.map_err(|err| err.to_string())?;
    let Some(update) = found else { return Ok(None) };
    let version = update.version.clone();
    let bytes = update.download(|_, _| {}, || {}).await.map_err(|err| err.to_string())?;
    if let Ok(mut slot) = app.state::<Waiting>().0.lock() {
        *slot = Some((update, bytes));
    }
    Ok(Some(version))
}

/// Puts the downloaded version in place and starts it. The page has settled unsaved work before it asks.
#[tauri::command]
pub async fn update_install(app: tauri::AppHandle) -> Result<(), String> {
    let held = app.state::<Waiting>().0.lock().ok().and_then(|mut slot| slot.take());
    let Some((update, bytes)) = held else { return Err("no downloaded version is waiting".into()) };
    crate::window_state::flush(&app);
    #[cfg(windows)]
    {
        crate::open_exit_gate(&app);
        crate::kill_backend(&app);
        if let Err(err) = update.install(&bytes) {
            crate::update_failed(&app, &err.to_string());
        }
    }
    #[cfg(not(windows))]
    {
        if let Err(err) = update.install(&bytes) {
            let why = err.to_string();
            if let Ok(mut slot) = app.state::<Waiting>().0.lock() {
                *slot = Some((update, bytes));
            }
            return Err(why);
        }
        crate::open_exit_gate(&app);
        crate::kill_backend(&app);
    }
    app.restart()
}
