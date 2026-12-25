use std::collections::VecDeque;
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use std::time::Duration;

pub const APP: &str = "FormCAD";
pub const LOST: &str = "FormCAD's engine stopped, so this window cannot go on. Start FormCAD again: it then offers the drawings that have unsaved work.";
pub const ADDRESS_WAIT: Duration = Duration::from_secs(90);
pub const KEY_WAIT: Duration = Duration::from_secs(10);
pub const EXIT_WAIT: Duration = Duration::from_secs(1);
pub const BUSY_CODE: i32 = 2;
const LOG_NAME: &str = "formcad-engine.log";
const SECRET_MARKS: [&str; 2] = ["window-key", "session-token"];
const TAIL_LINES: usize = 12;
const LINE_CHARS: usize = 300;
const LOG_READ_MAX: u64 = 65_536;

static LOG: OnceLock<(PathBuf, u64)> = OnceLock::new();

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Wait {
    Address,
    Key,
}

impl Wait {
    pub fn limit(self) -> Duration {
        match self {
            Wait::Address => ADDRESS_WAIT,
            Wait::Key => KEY_WAIT,
        }
    }

    pub fn what(self) -> &'static str {
        match self {
            Wait::Address => "its engine to say which address it serves on",
            Wait::Key => "its engine to hand over the key for the window",
        }
    }
}

#[derive(Debug, PartialEq)]
pub enum Failure {
    Missing,
    NotStarted(String),
    Stopped(Option<i32>),
    TimedOut(Wait),
    Window,
}

#[derive(Default)]
pub struct Tail(VecDeque<String>);

impl Tail {
    pub fn push(&mut self, line: &str) {
        if SECRET_MARKS.iter().any(|mark| line.contains(mark)) {
            return;
        }
        let clean: String = line.chars().filter(|c| !c.is_control()).take(LINE_CHARS).collect();
        if clean.trim().is_empty() {
            return;
        }
        if self.0.len() == TAIL_LINES {
            self.0.pop_front();
        }
        self.0.push_back(clean);
    }

    pub fn lines(&self) -> Vec<String> {
        self.0.iter().cloned().collect()
    }
}

fn sentence(failure: &Failure) -> String {
    match failure {
        Failure::Missing => format!("{APP} could not start: its engine program is missing from the install. Installing {APP} again puts it back."),
        Failure::NotStarted(reason) => format!("{APP} could not start its engine: {reason}"),
        Failure::Stopped(Some(BUSY_CODE)) => {
            format!("{APP} could not start: another copy of its engine holds its data folder. Close the other {APP} window, or end the engine process named below, then open {APP} again.")
        }
        Failure::Stopped(Some(code)) => format!("{APP} could not start: its engine stopped with code {code} before the window could open."),
        Failure::Stopped(None) => format!("{APP} could not start: its engine stopped before the window could open."),
        Failure::TimedOut(wait) => format!("{APP} could not start: it waited {} seconds for {} and that did not happen.", wait.limit().as_secs(), wait.what()),
        Failure::Window => format!("{APP} could not open its window."),
    }
}

pub fn message(failure: &Failure, tail: &[String]) -> String {
    let mut text = sentence(failure);
    if !tail.is_empty() {
        text.push_str("\n\nThe engine's last lines:\n");
        text.push_str(&tail.join("\n"));
    } else if matches!(failure, Failure::Stopped(_) | Failure::TimedOut(_)) {
        let logged = LOG.get().map(|(path, mark)| lines_since(path, *mark)).unwrap_or_default();
        if !logged.is_empty() {
            text.push_str("\n\nThe engine started, then wrote nothing more to the app. The last lines of its log from this start:\n");
            text.push_str(&logged.join("\n"));
        } else if matches!(failure, Failure::TimedOut(_)) {
            text.push_str(
                "\n\nThe engine never started running: it wrote nothing, not even the first line of its log. Security software that checks or holds a program as it starts can do this; allowing FormCAD's folder there, or starting FormCAD again once the check has finished, may let it start.",
            );
        } else {
            text.push_str("\n\nThe engine wrote nothing before that.");
        }
    }
    if let Some((path, _)) = LOG.get() {
        text.push_str("\n\nThe engine's log: ");
        text.push_str(&path.to_string_lossy());
    }
    text
}

fn lines_since(path: &Path, mark: u64) -> Vec<String> {
    let Ok(mut file) = std::fs::File::open(path) else {
        return Vec::new();
    };
    let length = file.metadata().map(|m| m.len()).unwrap_or(0);
    let from = if length < mark { 0 } else { mark };
    let from = from.max(length.saturating_sub(LOG_READ_MAX));
    if file.seek(SeekFrom::Start(from)).is_err() {
        return Vec::new();
    }
    let mut bytes = Vec::new();
    if file.take(LOG_READ_MAX).read_to_end(&mut bytes).is_err() {
        return Vec::new();
    }
    let mut tail = Tail::default();
    for line in String::from_utf8_lossy(&bytes).lines() {
        tail.push(line);
    }
    tail.lines()
}

pub fn mark_log(data: &Path) {
    let path = data.join("Logs").join(LOG_NAME);
    let length = std::fs::metadata(&path).map(|m| m.len()).unwrap_or(0);
    let _ = LOG.set((path, length));
}
