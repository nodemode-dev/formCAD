//! Linux AppImage: "Open with" for the file types FormCAD reads. The applications menu entry (desktop_entry.rs) names no
//! types, so a second entry that menus do not show names them, with a list of the types the system may not know. Neither
//! makes FormCAD a default: no mimeapps.list is written. The deb and rpm bring both with them.

use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

const ID: &str = "ai.nodemode.formcad.files";
const TYPES_FILE: &str = "ai.nodemode.formcad.xml";
const TYPES: &str = include_str!("../linux/formcad-mime.xml");
const KNOWN: [&str; 5] = ["model/obj", "model/3mf", "model/gltf-binary", "model/gltf+json", "image/svg+xml"];

fn data_home() -> Option<PathBuf> {
    std::env::var_os("XDG_DATA_HOME")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
        .or_else(|| std::env::var_os("HOME").map(|home| PathBuf::from(home).join(".local").join("share")))
}

pub fn types() -> Vec<String> {
    let named = TYPES.split("<mime-type type=\"").skip(1).filter_map(|part| part.split('"').next()).map(str::to_string);
    named.chain(KNOWN.iter().map(|t| t.to_string())).collect()
}

fn quoted(path: &Path) -> String {
    let text = path.to_string_lossy();
    format!("\"{}\"", text.replace('\\', "\\\\").replace('"', "\\\"").replace('`', "\\`").replace('$', "\\$"))
}

fn entry(image: &Path) -> String {
    format!(
        "[Desktop Entry]\nType=Application\nName=FormCAD\nExec={} %F\nTryExec={}\nIcon=ai.nodemode.formcad\nNoDisplay=true\nTerminal=false\nMimeType={};\n",
        quoted(image),
        image.to_string_lossy(),
        types().join(";")
    )
}

fn refresh(program: &str, folder: &Path) {
    let _ = Command::new(program).arg(folder).stdout(Stdio::null()).stderr(Stdio::null()).spawn();
}

fn write_if_new(file: &Path, text: &str) -> bool {
    if std::fs::read_to_string(file).is_ok_and(|had| had == text) {
        return false;
    }
    file.parent().is_some_and(|dir| std::fs::create_dir_all(dir).is_ok()) && std::fs::write(file, text).is_ok()
}

/// Follows the applications menu entry: written while that one is there, removed when the person turned it off.
pub fn follow(on: bool) {
    let Some(data) = data_home() else { return };
    let (apps, mime) = (data.join("applications"), data.join("mime"));
    let (file, list) = (apps.join(format!("{ID}.desktop")), mime.join("packages").join(TYPES_FILE));
    let image = std::env::var_os("APPIMAGE").map(PathBuf::from).filter(|p| p.is_absolute() && p.is_file());
    let (new_list, new_file) = match (on, image) {
        (true, Some(image)) => (write_if_new(&list, TYPES), write_if_new(&file, &entry(&image))),
        (true, None) => return,
        (false, _) => (std::fs::remove_file(&list).is_ok(), std::fs::remove_file(&file).is_ok()),
    };
    if new_list {
        refresh("update-mime-database", &mime);
    }
    if new_file {
        refresh("update-desktop-database", &apps);
    }
}
