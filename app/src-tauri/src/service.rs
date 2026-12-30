//! Starts the local Python service and learns its port (app/API.md, "Start and stop").

use std::{
    collections::VecDeque,
    io::{BufRead, BufReader, Read},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::{mpsc, Arc, Mutex},
    thread,
    time::Duration,
};

use serde::{Deserialize, Serialize};

/// A slow disk and a virus scanner can make the first Python start take long.
pub const START_TIMEOUT: Duration = Duration::from_secs(60);
const KEPT_LOG_LINES: usize = 20;

/// What the page needs to talk to the service.
#[derive(Clone, Debug, Serialize)]
pub struct Address {
    pub port: u16,
    pub token: String,
}

/// `code` is one of the codes in app/src/lib/desktop.ts.
#[derive(Debug, Serialize)]
pub struct Failure {
    pub code: &'static str,
    pub detail: String,
}

/// The service ends when its stdin closes. `child` holds the only open end, and Windows closes
/// it when this process ends for any reason, so the service cannot outlive the app.
pub struct Service {
    child: Child,
    pub address: Address,
}

impl Service {
    pub fn is_running(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
    }
}

impl Drop for Service {
    fn drop(&mut self) {
        drop(self.child.stdin.take());
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

/// `CXR_HOME`, else the repository that this app lies in, else the one it was built in. A
/// downloaded app was built on another computer, so it only has to lie somewhere in a clone.
fn home() -> PathBuf {
    match std::env::var_os("CXR_HOME") {
        Some(home) if !home.is_empty() => home.into(),
        _ => std::env::current_exe()
            .ok()
            .and_then(|app| repository_around(&app))
            .unwrap_or_else(|| Path::new(env!("CARGO_MANIFEST_DIR")).join("../..")),
    }
}

fn repository_around(file: &Path) -> Option<PathBuf> {
    file.ancestors().skip(1).find(|folder| folder.join("src/cxr/api").is_dir()).map(Path::to_path_buf)
}

pub fn command() -> Command {
    let home = home();
    let python = if cfg!(windows) { ".venv/Scripts/python.exe" } else { ".venv/bin/python" };
    let mut command = Command::new(home.join(python));
    command.args(["-m", "cxr.api", "--port", "0"]).current_dir(home);
    command
}

pub fn start(mut command: Command, timeout: Duration) -> Result<Service, Failure> {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    let token = new_token()?;
    let mut child = command
        .env("CXR_TOKEN", &token)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| Failure {
            code: "no_python",
            detail: format!("{}: {error}", command.get_program().to_string_lossy()),
        })?;

    // Both pipes are read to the end: a full pipe would block the service.
    let log = Arc::new(Mutex::new(VecDeque::new()));
    let (stdout, stderr) = (child.stdout.take(), child.stderr.take());
    let (send, first_line) = mpsc::channel();
    let kept = log.clone();
    thread::spawn(move || for_each_line(stderr, |line| {
        let mut kept = kept.lock().unwrap();
        if kept.len() == KEPT_LOG_LINES {
            kept.pop_front();
        }
        kept.push_back(line);
    }));
    thread::spawn(move || for_each_line(stdout, |line| {
        let _ = send.send(line);
    }));

    let received = first_line.recv_timeout(timeout);
    // From here on, every early return drops `service`, which stops the process.
    let mut service = Service { child, address: Address { port: 0, token } };
    let code = match &received {
        Ok(line) => match serde_json::from_str::<Ready>(line) {
            Ok(Ready { port }) if port != 0 => {
                service.address.port = port;
                return Ok(service);
            }
            _ => "bad_line",
        },
        Err(mpsc::RecvTimeoutError::Timeout) => "timeout",
        Err(mpsc::RecvTimeoutError::Disconnected) => "exited",
    };
    drop(service);
    thread::sleep(Duration::from_millis(100)); // lets the last log lines arrive
    let mut detail = Vec::from(std::mem::take(&mut *log.lock().unwrap()));
    detail.extend(received.ok());
    Err(Failure { code, detail: detail.join("\n") })
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Ready {
    port: u16,
}

fn new_token() -> Result<String, Failure> {
    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes).map_err(|error| Failure { code: "exited", detail: error.to_string() })?;
    Ok(bytes.iter().map(|byte| format!("{byte:02x}")).collect())
}

fn for_each_line(pipe: Option<impl Read>, mut each: impl FnMut(String)) {
    let Some(pipe) = pipe else { return };
    let mut reader = BufReader::new(pipe);
    let mut line = Vec::new();
    while matches!(reader.read_until(b'\n', &mut line), Ok(count) if count > 0) {
        each(String::from_utf8_lossy(&line).trim_end().to_owned());
        line.clear();
    }
}

#[cfg(all(test, windows))]
mod tests {
    use super::*;
    use std::os::windows::process::CommandExt;
    use std::time::Instant;

    fn shell(script: &str) -> Command {
        let mut command = Command::new("cmd");
        command.raw_arg(format!("/D /C {script}"));
        command
    }

    fn code(script: &str, timeout_ms: u64) -> (&'static str, String) {
        let failure = start(shell(script), Duration::from_millis(timeout_ms)).err().expect("must fail");
        (failure.code, failure.detail)
    }

    #[test]
    fn reads_the_port_and_stops_with_the_app() {
        // `set /p` waits for stdin, as the service does.
        let mut service = start(shell(r#"echo {"port": 51234}& set /p x="#), START_TIMEOUT).unwrap();
        assert_eq!(service.address.port, 51234);
        assert_eq!(service.address.token.len(), 64);
        assert!(service.is_running());
        drop(service.child.stdin.take());
        let end = Instant::now() + Duration::from_secs(5);
        while service.is_running() {
            assert!(Instant::now() < end, "still running after stdin closed");
            thread::sleep(Duration::from_millis(20));
        }
    }

    #[test]
    fn finds_the_repository_it_lies_in() {
        let repository = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..").canonicalize().unwrap();
        for place in ["RadGround.exe", "release/RadGround.exe", "app/src-tauri/target/release/cxr-app.exe"] {
            assert_eq!(repository_around(&repository.join(place)).as_ref(), Some(&repository));
        }
        assert_eq!(repository_around(&repository.parent().unwrap().join("RadGround.exe")), None);
    }

    #[test]
    fn passes_a_new_token_each_time() {
        let token = |detail: String| detail.trim().trim_start_matches("t=").to_owned();
        let (_, first) = code("echo t=%CXR_TOKEN%", 20_000);
        let (_, second) = code("echo t=%CXR_TOKEN%", 20_000);
        assert_eq!(token(first.clone()).len(), 64);
        assert_ne!(first, second);
    }

    #[test]
    fn explains_every_failure() {
        assert_eq!(code("echo no such module 1>&2& exit 1", 20_000), ("exited", "no such module".into()));
        assert_eq!(code("echo hello& set /p x=", 20_000), ("bad_line", "hello".into()));
        assert_eq!(code(r#"echo {"port": 0}& set /p x="#, 20_000).0, "bad_line");
        assert_eq!(code("set /p x=", 300).0, "timeout");
        let missing = start(Command::new("no-such-python.exe"), START_TIMEOUT).err().unwrap();
        assert_eq!(missing.code, "no_python");
    }
}
