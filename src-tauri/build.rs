const APP_COMMANDS: &[&str] = &[
    "app_ready",
    "set_window_title",
    "text_edit",
    "take_pending_opens",
    "confirm_exit",
    "desktop_entry_status",
    "desktop_entry_set",
    "ui_scale_get",
    "ui_scale_set",
    "titlebar_set",
    "window_store_set",
    "update_way",
    "update_download",
    "update_install",
];

fn main() {
    tauri_build::try_build(
        tauri_build::Attributes::new().app_manifest(tauri_build::AppManifest::new().commands(APP_COMMANDS)),
    )
    .expect("failed to run the Tauri build step");
}
