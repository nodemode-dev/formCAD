#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use tauri::{Emitter, Manager, RunEvent, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;

#[cfg(target_os = "linux")]
mod desktop_entry;
mod engine_start;
#[cfg(target_os = "linux")]
mod open_with;
mod packaged;
mod reveal;
#[cfg(target_os = "linux")]
mod system_wayland;
mod text_edit;
mod titlebar;
mod traffic_lights;
mod ui_scale;
mod updates;
#[cfg(windows)]
mod win_job;
mod window_state;
mod window_store;

struct Backend(Mutex<Option<CommandChild>>);

#[derive(Default)]
struct Opens {
    ready: bool,
    paths: Vec<String>,
}

struct OpenQueue(Mutex<Opens>);

struct ExitGate(AtomicBool);

struct QuitAsked(Mutex<Option<Instant>>);

const QUIT: &str = "app-quit";
const ANSWER_LIMIT: Duration = Duration::from_secs(8);
const FALLBACK_SIZE: (f64, f64) = (1323.0, 860.0);
const MIN_SIZE: (f64, f64) = (980.0, 640.0);
const SCREEN_FRACTION: f64 = 0.9;

#[cfg(target_os = "linux")]
const DESKTOP: desktop_entry::Spec = desktop_entry::Spec {
    id: "ai.nodemode.formcad",
    name: "FormCAD",
    comment: "FormCAD is the CAD studio of the Form family: 2D drafting, parametric parts, NURBS surfaces and automation on an OpenCascade engine, with no account. Agents drive it over MCP.",
    categories: "Graphics;Engineering;",
};

#[cfg(target_os = "linux")]
#[tauri::command]
fn desktop_entry_status(app: tauri::AppHandle, state: tauri::State<'_, desktop_entry::DesktopEntry>) -> desktop_entry::Status {
    desktop_entry::status(&app, &state, &DESKTOP)
}

#[cfg(target_os = "linux")]
#[tauri::command]
fn desktop_entry_set(app: tauri::AppHandle, state: tauri::State<'_, desktop_entry::DesktopEntry>, on: bool) -> Result<desktop_entry::Status, String> {
    desktop_entry::set_enabled(&app, &DESKTOP, on)?;
    open_with::follow(on);
    Ok(desktop_entry::status(&app, &state, &DESKTOP))
}

#[cfg(not(target_os = "linux"))]
#[tauri::command]
fn desktop_entry_status() -> serde_json::Value {
    serde_json::json!({ "outcome": "none", "appimage": false, "enabled": false, "path": "" })
}

#[cfg(not(target_os = "linux"))]
#[tauri::command]
fn desktop_entry_set(on: bool) -> serde_json::Value {
    let _ = on;
    desktop_entry_status()
}

fn kill_backend(handle: &tauri::AppHandle) {
    let state = handle.state::<Backend>();
    let child = state.0.lock().ok().and_then(|mut slot| slot.take());
    if let Some(child) = child {
        #[cfg(unix)]
        {
            let pid = child.pid().to_string();
            let signal = |sig: &str| {
                std::process::Command::new("kill")
                    .args([sig, pid.as_str()])
                    .stdout(std::process::Stdio::null())
                    .stderr(std::process::Stdio::null())
                    .status()
                    .is_ok_and(|s| s.success())
            };
            if signal("-TERM") {
                for _ in 0..30 {
                    std::thread::sleep(std::time::Duration::from_millis(50));
                    if !signal("-0") {
                        return;
                    }
                }
            }
        }
        #[cfg(windows)]
        win_job::end();
        let _ = child.kill();
    }
}

fn renderer_choice(handle: &tauri::AppHandle, choice: window_state::Choice) {
    open_exit_gate(handle);
    match choice {
        window_state::Choice::Restart => {
            kill_backend(handle);
            handle.restart();
        }
        window_state::Choice::Quit => handle.exit(0),
    }
}

fn stays_home(target: &tauri::Url, home: &str) -> bool {
    match target.scheme() {
        "data" | "about" => true,
        _ => target.origin().ascii_serialization() == home,
    }
}

type EngineStep = Result<CommandEvent, Option<engine_start::Wait>>;

fn start_limit(late: &tauri::async_runtime::Sender<EngineStep>, limit: std::time::Duration, wait: Option<engine_start::Wait>) {
    let late = late.clone();
    std::thread::spawn(move || {
        std::thread::sleep(limit);
        let _ = late.blocking_send(Err(wait));
    });
}

fn engine_failed(handle: &tauri::AppHandle, failure: engine_start::Failure, tail: &engine_start::Tail) {
    let text = engine_start::message(&failure, &tail.lines());
    eprintln!("formcad: {text}");
    if let Some(splash) = handle.get_webview_window("splash") {
        let _ = splash.hide();
    }
    let _ = handle
        .dialog()
        .message(text)
        .title(engine_start::APP)
        .kind(tauri_plugin_dialog::MessageDialogKind::Error)
        .blocking_show();
    open_exit_gate(handle);
    kill_backend(handle);
    handle.exit(1);
}

/// The engine ended while the window was open. An engine that the app ended itself has left its slot before.
fn engine_lost(handle: &tauri::AppHandle) {
    let held = handle.state::<Backend>().0.lock().is_ok_and(|mut slot| slot.take().is_some());
    if !held || handle.state::<ExitGate>().0.load(Ordering::SeqCst) {
        return;
    }
    eprintln!("formcad: the engine stopped while the window was open");
    let again = handle
        .dialog()
        .message(engine_start::LOST)
        .title(engine_start::APP)
        .kind(tauri_plugin_dialog::MessageDialogKind::Error)
        .buttons(tauri_plugin_dialog::MessageDialogButtons::OkCancelCustom("Start again".into(), "Quit".into()))
        .blocking_show();
    open_exit_gate(handle);
    if again {
        handle.restart();
    }
    handle.exit(1);
}

fn open_exit_gate(handle: &tauri::AppHandle) {
    handle.state::<ExitGate>().0.store(true, Ordering::SeqCst);
}

/// On Windows the engine is ended before the installer runs, so a refusal is said here and the old version starts again.
#[cfg(windows)]
fn update_failed(handle: &tauri::AppHandle, why: &str) {
    eprintln!("formcad: the update was not installed: {why}");
    let _ = handle
        .dialog()
        .message(format!("The new version could not be installed: {why}\n\nFormCAD starts again with the version you have."))
        .title(engine_start::APP)
        .kind(tauri_plugin_dialog::MessageDialogKind::Error)
        .blocking_show();
}

fn ask_page_to_quit(handle: &tauri::AppHandle) -> bool {
    if handle.state::<ExitGate>().0.load(Ordering::SeqCst) || window_state::loop_page_shown() {
        return false;
    }
    let ready = handle.state::<OpenQueue>().0.lock().map(|opens| opens.ready).unwrap_or(false);
    if !ready || handle.get_webview_window("main").is_none() {
        return false;
    }
    handle.emit("formcad://exit-requested", ()).is_ok()
}

fn quit(handle: &tauri::AppHandle) {
    let unanswered = handle.state::<QuitAsked>().0.lock().is_ok_and(|mut asked| asked.get_or_insert_with(Instant::now).elapsed() > ANSWER_LIMIT);
    if unanswered {
        open_exit_gate(handle);
    }
    handle.exit(0);
}

fn show_main_window(handle: &tauri::AppHandle) {
    if let Some(window) = handle.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn open_paths(handle: &tauri::AppHandle, paths: Vec<String>) {
    if paths.is_empty() {
        return;
    }
    let send = match handle.state::<OpenQueue>().0.lock() {
        Ok(mut opens) => {
            if opens.ready {
                Some(paths)
            } else {
                opens.paths.extend(paths);
                None
            }
        }
        Err(_) => None,
    };
    if let Some(paths) = send {
        let _ = handle.emit("formcad://open-paths", paths);
        show_main_window(handle);
    }
}

fn paths_from_args(args: &[String], cwd: Option<&str>) -> Vec<String> {
    args.iter()
        .skip(1)
        .filter(|arg| !arg.starts_with('-'))
        .filter_map(|arg| {
            let path = std::path::PathBuf::from(arg);
            let full = match cwd {
                Some(dir) if path.is_relative() => std::path::Path::new(dir).join(path),
                _ => path,
            };
            let named = full.is_file() || (full.extension().is_some() && !full.exists());
            named.then(|| full.to_string_lossy().into_owned())
        })
        .collect()
}

fn launch_args() -> Vec<String> {
    std::env::args_os().map(|a| a.to_string_lossy().into_owned()).collect()
}

#[tauri::command]
fn take_pending_opens(queue: tauri::State<OpenQueue>) -> Vec<String> {
    match queue.0.lock() {
        Ok(mut opens) => {
            opens.ready = true;
            std::mem::take(&mut opens.paths)
        }
        Err(_) => Vec::new(),
    }
}

#[tauri::command]
fn confirm_exit(app: tauri::AppHandle, cancel: Option<bool>, ask: Option<bool>) {
    if let Ok(mut asked) = app.state::<QuitAsked>().0.lock() {
        *asked = None;
    }
    if ask == Some(true) {
        show_main_window(&app);
    }
    if cancel == Some(true) {
        return;
    }
    open_exit_gate(&app);
    app.exit(0);
}

fn program_folder() -> Option<std::path::PathBuf> {
    let running = std::env::current_exe().ok()?;
    let mounted = std::env::var_os("APPDIR").is_some_and(|dir| !dir.is_empty() && running.starts_with(dir));
    let image = std::env::var_os("APPIMAGE").filter(|_| mounted).map(std::path::PathBuf::from);
    let program = image.unwrap_or(running);
    program.parent().map(std::path::PathBuf::from)
}

fn portable_folder(args: &[String], asked: bool, beside: Option<std::path::PathBuf>) -> Option<std::path::PathBuf> {
    let beside = beside?;
    let marked = ["portable", "portable.txt"].iter().any(|name| beside.join(name).is_file());
    (asked || marked || args.iter().any(|a| a == "--portable")).then(|| beside.join("FormCADData"))
}

fn portable_data() -> Option<std::path::PathBuf> {
    portable_folder(&launch_args(), std::env::var("FORMCAD_PORTABLE").as_deref() == Ok("1"), program_folder())
}

#[cfg(windows)]
fn portable_web_view_data() {
    if let Some(folder) = portable_data() {
        std::env::set_var("WEBVIEW2_USER_DATA_FOLDER", folder.join("WebView2"));
    }
}

fn user_data_dir_arg(args: &[String]) -> Option<String> {
    args.iter()
        .enumerate()
        .find_map(|(i, a)| {
            a.strip_prefix("--user-data-dir=")
                .map(str::to_string)
                .or_else(|| (a == "--user-data-dir").then(|| args.get(i + 1).cloned()).flatten())
        })
        .filter(|dir| !dir.is_empty())
}

fn data_folder() -> std::path::PathBuf {
    use std::path::PathBuf;
    let args = launch_args();
    let var =|name: &str| std::env::var(name).ok().filter(|v| !v.is_empty());
    let home = || var(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).map(PathBuf::from).unwrap_or_default();
    let explicit = user_data_dir_arg(&args).or_else(|| var("FORMCAD_DATA_DIR"));
    let folder = if let Some(dir) = explicit {
        match dir.strip_prefix("~/") {
            Some(rest) => home().join(rest),
            None => PathBuf::from(dir),
        }
    } else if let Some(portable) = portable_data() {
        portable
    } else if cfg!(target_os = "macos") {
        home().join("Library").join("Application Support").join("FormCAD")
    } else if cfg!(windows) {
        var("APPDATA").map(PathBuf::from).unwrap_or_else(|| home().join("AppData").join("Roaming")).join("FormCAD")
    } else {
        match var("XDG_DATA_HOME").map(PathBuf::from).filter(|p| p.is_absolute()) {
            Some(base) => base.join("FormCAD"),
            None => home().join(".local").join("share").join("FormCAD"),
        }
    };
    let absolute = if folder.is_absolute() { folder } else { std::env::current_dir().unwrap_or_default().join(folder) };
    if cfg!(windows) {
        return absolute;
    }
    std::fs::canonicalize(&absolute).unwrap_or(absolute)
}

fn single_instance() -> tauri::plugin::TauriPlugin<tauri::Wry> {
    let plugin = tauri_plugin_single_instance::Builder::<tauri::Wry>::new().callback(|app, args, cwd| {
        let starting = app.get_webview_window("splash").is_some();
        if app.get_webview_window("main").is_none() && !starting {
            open_exit_gate(app);
            kill_backend(app);
            app.restart();
        }
        open_paths(app, paths_from_args(&args, Some(&cwd)));
        show_main_window(app);
    });
    #[cfg(target_os = "linux")]
    let plugin = {
        let hash = data_folder().to_string_lossy().bytes().fold(0xcbf29ce484222325u64, |h, b| (h ^ u64::from(b)).wrapping_mul(0x100000001b3));
        plugin.dbus_id(format!("ai.nodemode.formcad.d{hash:016x}"))
    };
    plugin.build()
}

fn main() {
    #[cfg(target_os = "linux")]
    system_wayland::use_system_wayland();
    reveal::mark_launch();
    #[cfg(windows)]
    portable_web_view_data();
    let builder = tauri::Builder::default();
    #[cfg(target_os = "macos")]
    let builder = builder.on_web_content_process_terminate(window_state::on_renderer_stopped);
    #[cfg(target_os = "linux")]
    let builder = builder.manage(desktop_entry::DesktopEntry::default());
    let app = builder
        .plugin(single_instance())
        .manage(OpenQueue(Mutex::new(Opens::default())))
        .manage(ExitGate(AtomicBool::new(false)))
        .manage(QuitAsked(Mutex::new(None)))
        .manage(window_state::Memory::default())
        .on_window_event(|window, event| {
            window_state::track(window, event);
            if window.label() == "main"
                && matches!(event, WindowEvent::Resized(_) | WindowEvent::Focused(_) | WindowEvent::ThemeChanged(_) | WindowEvent::ScaleFactorChanged { .. })
            {
                traffic_lights::place(window);
            }
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.label() == "main" && ask_page_to_quit(window.app_handle()) {
                    api.prevent_close();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            take_pending_opens,
            confirm_exit,
            traffic_lights::set_window_title,
            reveal::app_ready,
            text_edit::text_edit,
            desktop_entry_status,
            desktop_entry_set,
            ui_scale::ui_scale_get,
            ui_scale::ui_scale_set,
            titlebar::titlebar_set,
            window_store::window_store_set,
            updates::update_way,
            updates::update_download,
            updates::update_install
        ])
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(updates::Waiting::default())
        .manage(Backend(Mutex::new(None)))
        .setup(|app| {
            #[cfg(target_os = "linux")]
            open_with::follow(desktop_entry::sync(app.handle(), &DESKTOP) != desktop_entry::Outcome::Off);
            let handle = app.handle().clone();
            reveal::round_splash(&handle);
            let launch_args = launch_args();
            open_paths(&handle, paths_from_args(&launch_args, None));
            engine_start::mark_log(&data_folder());
            let engine = match (packaged::engine_folder(), packaged::dev_backend()) {
                (Some(program), _) => app.shell().command(program),
                (None, Some((python, script))) => app.shell().command(python).args([script]),
                (None, None) => {
                    std::thread::spawn(move || engine_failed(&handle, engine_start::Failure::Missing, &engine_start::Tail::default()));
                    return Ok(());
                }
            };
            let mut engine = engine
                .env("FORMCAD_PORT", "0")
                .env("FORMCAD_DESKTOP", "1")
                .env("FORMCAD_WINDOW_KEY_STDOUT", "1")
                .env("FORMCAD_SHELL_PID", std::process::id().to_string());
            if let Some(dir) = user_data_dir_arg(&launch_args) {
                engine = engine.env("FORMCAD_DATA_DIR", dir);
            } else if portable_data().is_some() {
                engine = engine.env("FORMCAD_DATA_DIR", data_folder());
            }
            let (mut rx, child) = match engine.spawn() {
                Ok(pair) => pair,
                Err(err) => {
                    let failure = engine_start::Failure::NotStarted(err.to_string());
                    std::thread::spawn(move || engine_failed(&handle, failure, &engine_start::Tail::default()));
                    return Ok(());
                }
            };
            #[cfg(windows)]
            win_job::hold(child.pid());
            *app.state::<Backend>().0.lock().unwrap() = Some(child);

            tauri::async_runtime::spawn(async move {
                let pattern = regex::Regex::new(r"http://127\.0\.0\.1:(\d+)").unwrap();
                let key_pattern = regex::Regex::new(r"formcad-window-key: ([A-Za-z0-9_-]{32,})").unwrap();
                let token_pattern = regex::Regex::new(r"formcad-session-token: ([A-Za-z0-9_-]{32,})").unwrap();
                let (tx, mut events) = tauri::async_runtime::channel::<EngineStep>(64);
                let late = tx.clone();
                tauri::async_runtime::spawn(async move {
                    while let Some(event) = rx.recv().await {
                        if tx.send(Ok(event)).await.is_err() {
                            break;
                        }
                    }
                    let _ = tx.send(Err(None)).await;
                });
                start_limit(&late, engine_start::Wait::Address.limit(), Some(engine_start::Wait::Address));
                let mut port: Option<u16> = None;
                let mut key: Option<String> = None;
                let mut session: Option<String> = None;
                let mut waiting = false;
                let mut stopped = false;
                let mut tail = engine_start::Tail::default();
                let mut failure = engine_start::Failure::Stopped(None);
                while let Some(step) = events.recv().await {
                    let text = match step {
                        Ok(CommandEvent::Stdout(bytes) | CommandEvent::Stderr(bytes)) => String::from_utf8_lossy(&bytes).into_owned(),
                        Ok(CommandEvent::Terminated(ended)) => {
                            failure = engine_start::Failure::Stopped(ended.code);
                            stopped = true;
                            start_limit(&late, engine_start::EXIT_WAIT, None);
                            continue;
                        }
                        Ok(_) => continue,
                        Err(None) => break,
                        Err(Some(_)) if stopped => break,
                        Err(Some(engine_start::Wait::Address)) if port.is_some() => continue,
                        Err(Some(wait)) => {
                            failure = engine_start::Failure::TimedOut(wait);
                            break;
                        }
                    };
                    for line in text.lines() {
                        tail.push(line);
                    }
                    if key.is_none() {
                        key = key_pattern.captures(&text).map(|c| c[1].to_string());
                    }
                    if session.is_none() {
                        session = token_pattern.captures(&text).map(|c| c[1].to_string());
                    }
                    if port.is_none() {
                        port = pattern.captures(&text).and_then(|c| c[1].parse::<u16>().ok());
                    }
                    if port.is_some() && key.is_some() && session.is_some() {
                        break;
                    }
                    if port.is_some() && !waiting {
                        waiting = true;
                        start_limit(&late, engine_start::Wait::Key.limit(), Some(engine_start::Wait::Key));
                    }
                }
                drop(late);
                match port.filter(|_| key.is_some() && session.is_some() && !stopped) {
                    Some(port) => {
                        let url = format!("http://127.0.0.1:{port}");
                        let place = window_state::load(&handle);
                        let (width, height) = if place.width > 0.0 {
                            (place.width, place.height)
                        } else {
                            handle
                                .primary_monitor()
                                .ok()
                                .flatten()
                                .map(|monitor| {
                                    let logical = monitor.size().to_logical::<f64>(monitor.scale_factor());
                                    (logical.width * SCREEN_FRACTION, logical.height * SCREEN_FRACTION)
                                })
                                .unwrap_or(FALLBACK_SIZE)
                        };
                        let builder = WebviewWindowBuilder::new(&handle, "main", WebviewUrl::External(url.parse().unwrap()))
                            .title("FormCAD")
                            .visible(reveal::BUILD_VISIBLE)
                            .background_color(reveal::BACKGROUND)
                            .inner_size(width, height)
                            .min_inner_size(MIN_SIZE.0, MIN_SIZE.1)
                            .disable_drag_drop_handler()
                            .initialization_script(window_store::script(&handle, &url))
                            .initialization_script(match (&session, &key) {
                                (Some(token), Some(value)) => format!("if (window.location.origin === {url:?}) {{ window.__FORMCAD_TOKEN = {token:?}; window.__FORMCAD_WINDOW_KEY = {value:?}; }}"),
                                (Some(token), None) => format!("if (window.location.origin === {url:?}) {{ window.__FORMCAD_TOKEN = {token:?}; }}"),
                                _ => String::new(),
                            })
                            .on_navigation({
                                let handle = handle.clone();
                                let home = url.clone();
                                move |target| match window_state::shell_choice(target) {
                                    Some(choice) => {
                                        renderer_choice(&handle, choice);
                                        false
                                    }
                                    None => stays_home(target, &home),
                                }
                            });
                        let builder = if place.width > 0.0 {
                            builder.position(place.x, place.y)
                        } else {
                            builder.center()
                        };
                        #[cfg(target_os = "macos")]
                        let builder = builder.title_bar_style(tauri::TitleBarStyle::Overlay).hidden_title(true);
                        #[cfg(not(target_os = "macos"))]
                        let builder = builder.decorations(titlebar::decorated(&handle)).initialization_script(titlebar::script(&handle));
                        let builder = builder.on_page_load(|window, payload| {
                            ui_scale::apply(window.as_ref());
                            if matches!(payload.event(), tauri::webview::PageLoadEvent::Finished) {
                                traffic_lights::place(&window.as_ref().window());
                            }
                        });
                        match builder.build() {
                            Ok(window) => {
                                reveal::conceal(&window);
                                traffic_lights::place(&window.as_ref().window());
                                window_state::restore(&window, &place);
                                while let Some(step) = events.recv().await {
                                    if matches!(step, Ok(CommandEvent::Terminated(_)) | Err(None)) {
                                        break;
                                    }
                                }
                                std::thread::spawn(move || engine_lost(&handle));
                            }
                            Err(_) => engine_failed(&handle, engine_start::Failure::Window, &engine_start::Tail::default()),
                        }
                    }
                    None => engine_failed(&handle, failure, &tail),
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building the FormCAD app");

    app.run(|handle, event| match event {
        RunEvent::Exit => {
            window_state::flush(handle);
            kill_backend(handle);
        }
        RunEvent::ExitRequested { api, .. } => {
            if ask_page_to_quit(handle) {
                api.prevent_exit();
            }
        }
        RunEvent::MenuEvent(event) if event.id() == QUIT => quit(handle),
        #[cfg(target_os = "macos")]
        RunEvent::Opened { urls } => {
            let paths = urls
                .iter()
                .filter_map(|url| url.to_file_path().ok())
                .map(|path| path.to_string_lossy().into_owned())
                .collect();
            open_paths(handle, paths);
            show_main_window(handle);
        }
        _ => {}
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn portable_data_lies_beside_the_program_when_it_is_asked_for() {
        let beside = std::env::temp_dir().join(format!("formcad-portable-{}", std::process::id()));
        std::fs::create_dir_all(&beside).unwrap();
        let folder = |args: &[&str], asked| portable_folder(&args.iter().map(|a| a.to_string()).collect::<Vec<_>>(), asked, Some(beside.clone()));
        let data = Some(beside.join("FormCADData"));
        assert_eq!(folder(&["plan.dxf"], false), None);
        assert_eq!(folder(&["--portable"], false), data);
        assert_eq!(folder(&[], true), data);
        std::fs::write(beside.join("portable.txt"), "").unwrap();
        assert_eq!(folder(&[], false), data);
        std::fs::remove_dir_all(&beside).unwrap();
    }
}
