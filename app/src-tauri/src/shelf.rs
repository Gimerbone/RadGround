//! The files of the home screen: what was opened lately, and what is in the chosen folder.
//! The page can read only files that came from here, so it never gets access to the disk itself.

use std::{
    collections::HashSet,
    fs::{self, File},
    io::Read,
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicBool, Ordering},
        Mutex, MutexGuard,
    },
    time::{SystemTime, UNIX_EPOCH},
};

use rfd::FileDialog;
use serde::{Deserialize, Serialize};
use tauri::{ipc::Response, AppHandle, Manager, State, WebviewWindow};

const MAX_RECENT: usize = 20;
/// A whole drive chosen by accident must not keep the app busy for minutes.
const MAX_FILES: usize = 20_000;
/// The service refuses more (app/API.md).
const MAX_BYTES: u64 = 200 * 1024 * 1024;

/// One of the codes in app/src/lib/disk.ts.
type Code = &'static str;

/// Kept on this computer between starts. File names can identify a patient: nothing else is stored.
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(default)]
struct Saved {
    folder: Option<PathBuf>,
    /// The latest first.
    recent: Vec<Opened>,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
struct Opened {
    path: PathBuf,
    /// Milliseconds since 1970, as in JavaScript.
    at: u64,
}

#[derive(Debug, Serialize)]
pub struct Entry {
    path: PathBuf,
    name: String,
    /// The folder: below the chosen one, or the whole path for a file opened lately.
    place: String,
    modified: Option<u64>,
}

#[derive(Debug, Serialize)]
pub struct Recent {
    #[serde(flatten)]
    entry: Entry,
    opened: u64,
    missing: bool,
}

#[derive(Debug, Default, Serialize)]
pub struct Listing {
    files: Vec<Entry>,
    /// Other files, which cannot be X-rays.
    skipped: usize,
    /// Folders that Windows does not let us read.
    unreadable: usize,
    /// There is more than `MAX_FILES`.
    truncated: bool,
}

#[derive(Debug, Serialize)]
pub struct Contents {
    folder: Option<PathBuf>,
    recent: Vec<Recent>,
}

#[derive(Default)]
pub struct Shelf {
    /// Where it is stored. None: nowhere, it lasts until the app closes.
    file: Option<PathBuf>,
    saved: Saved,
    /// What the page may read.
    known: HashSet<PathBuf>,
}

impl Shelf {
    pub fn stored_in(file: PathBuf) -> Self {
        // A broken file only costs the list of recent files.
        let saved: Saved = fs::read(&file).ok().and_then(|text| serde_json::from_slice(&text).ok()).unwrap_or_default();
        let known = saved.recent.iter().map(|opened| opened.path.clone()).collect();
        Self { file: Some(file), saved, known }
    }

    fn store(&self) {
        let Some(file) = &self.file else { return };
        // Written next to it first, so that a crash cannot leave half a file. When the disk is full
        // or read-only the list still works until the app closes.
        let draft = file.with_extension("tmp");
        let _ = file.parent().map(fs::create_dir_all);
        if fs::write(&draft, serde_json::to_vec(&self.saved).unwrap_or_default()).is_ok() {
            let _ = fs::rename(&draft, file);
        }
    }

    fn know(&mut self, listing: &Listing) {
        self.known.extend(listing.files.iter().map(|entry| entry.path.clone()));
    }

    fn remember(&mut self, path: PathBuf, at: u64) -> Result<(), Code> {
        if !self.known.contains(&path) {
            return Err("unknown");
        }
        self.saved.recent.retain(|opened| opened.path != path);
        self.saved.recent.insert(0, Opened { path, at });
        self.saved.recent.truncate(MAX_RECENT);
        self.store();
        Ok(())
    }

    /// None: all of them.
    fn forget(&mut self, path: Option<&Path>) {
        self.saved.recent.retain(|opened| path.is_some_and(|path| opened.path != path));
        self.store();
    }

    fn set_folder(&mut self, folder: Option<PathBuf>) {
        self.saved.folder = folder;
        self.store();
    }
}

fn millis(time: SystemTime) -> u64 {
    time.duration_since(UNIX_EPOCH).map_or(0, |passed| passed.as_millis() as u64)
}

fn entry(path: PathBuf, place: &Path) -> Entry {
    Entry {
        name: path.file_name().unwrap_or_default().to_string_lossy().into_owned(),
        place: place.to_string_lossy().into_owned(),
        modified: fs::metadata(&path).and_then(|about| about.modified()).ok().map(millis),
        path,
    }
}

/// The same rule as `mayBeXray` in app/src/lib/files.ts: a file that calls itself a picture always
/// counts, so that a broken one is seen. Any other counts if its content is one.
fn may_be_xray(path: &Path) -> bool {
    let name = path.file_name().unwrap_or_default().to_string_lossy().to_lowercase();
    if name == "dicomdir" || name.starts_with("._") {
        return false;
    }
    if [".dcm", ".dicom", ".png", ".jpg", ".jpeg"].iter().any(|end| name.ends_with(end)) {
        return true;
    }
    let mut head = Vec::with_capacity(132);
    match File::open(path).and_then(|file| file.take(132).read_to_end(&mut head)) {
        Ok(_) => head.get(128..132) == Some(b"DICM") || head.starts_with(b"\x89PNG") || head.starts_with(&[0xff, 0xd8, 0xff]),
        Err(_) => true, // cannot be read, so nobody knows. It must not disappear.
    }
}

/// Every possible X-ray in the folder and below it.
fn list(folder: &Path, max: usize) -> Result<Listing, Code> {
    let mut listing = Listing::default();
    let mut seen = 0;
    let mut open = vec![folder.to_path_buf()];
    while let Some(here) = open.pop() {
        let entries = match fs::read_dir(&here) {
            Ok(entries) => entries,
            Err(_) if here == folder => return Err("not_found"),
            Err(_) => {
                listing.unreadable += 1;
                continue;
            }
        };
        let place = here.strip_prefix(folder).unwrap_or(&here);
        for item in entries.flatten() {
            // Links are not followed: they could lead round in a circle.
            let Ok(kind) = item.file_type() else { continue };
            if kind.is_dir() {
                open.push(item.path());
            } else if kind.is_file() {
                if seen == max {
                    listing.truncated = true;
                    return Ok(listing);
                }
                seen += 1;
                let path = item.path();
                // A name that is not valid Unicode cannot be sent to the page.
                if path.to_str().is_some() && may_be_xray(&path) {
                    listing.files.push(entry(path, place));
                } else {
                    listing.skipped += 1;
                }
            }
        }
    }
    Ok(listing)
}

fn read(path: &Path) -> Result<Vec<u8>, Code> {
    let size = fs::metadata(path).map_err(|_| "not_found")?.len();
    if size > MAX_BYTES {
        return Err("too_large");
    }
    fs::read(path).map_err(|_| "not_found")
}

/// What the window keeps for the commands below.
#[derive(Default)]
pub struct Shelves {
    shelf: Mutex<Shelf>,
    /// A dialog is open. A second one behind it would look like a frozen app.
    choosing: AtomicBool,
}

impl Shelves {
    fn lock(&self) -> MutexGuard<'_, Shelf> {
        self.shelf.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    /// `CXR_APP_DATA`, else the folder that Windows gives this app for the user who is signed in.
    pub fn load(&self, app: &AppHandle) {
        let folder = match std::env::var_os("CXR_APP_DATA") {
            Some(folder) if !folder.is_empty() => Some(PathBuf::from(folder)),
            _ => app.path().app_data_dir().ok(),
        };
        if let Some(folder) = folder {
            *self.lock() = Shelf::stored_in(folder.join("home.json"));
        }
    }

    fn choose<T>(&self, window: &WebviewWindow, ask: impl FnOnce(FileDialog) -> Option<T>) -> Option<T> {
        if self.choosing.swap(true, Ordering::Relaxed) {
            return None;
        }
        let mut dialog = FileDialog::new().set_parent(window);
        if let Some(folder) = self.lock().saved.folder.clone().filter(|folder| folder.is_dir()) {
            dialog = dialog.set_directory(folder);
        }
        let chosen = ask(dialog);
        self.choosing.store(false, Ordering::Relaxed);
        chosen
    }
}

// `async`: a dialog, a network drive or a sleeping disk must not freeze the window.

#[tauri::command(async)]
pub fn load_shelf(shelves: State<'_, Shelves>) -> Contents {
    let saved = shelves.lock().saved.clone();
    let recent = saved.recent.into_iter().map(|Opened { path, at }| {
        let place = path.parent().unwrap_or(Path::new("")).to_path_buf();
        Recent { missing: !path.is_file(), entry: entry(path, &place), opened: at }
    });
    Contents { recent: recent.collect(), folder: saved.folder }
}

/// None: the doctor chose nothing.
#[tauri::command(async)]
pub fn choose_files(window: WebviewWindow, shelves: State<'_, Shelves>) -> Option<Listing> {
    let chosen = shelves.choose(&window, |dialog| {
        dialog
            .set_title("Pilih foto rontgen")
            .add_filter("Foto rontgen (DICOM, PNG, JPEG)", &["dcm", "dicom", "png", "jpg", "jpeg"])
            .add_filter("Semua berkas", &["*"])
            .pick_files()
    })?;
    let single = chosen.len() == 1;
    let mut listing = Listing::default();
    for path in chosen {
        // A single file is always tried, so that it gets an explanation.
        if path.to_str().is_some() && (single || may_be_xray(&path)) {
            listing.files.push(entry(path, Path::new("")));
        } else {
            listing.skipped += 1;
        }
    }
    shelves.lock().know(&listing);
    Some(listing)
}

/// The new folder, or None when the doctor chose nothing. `list_folder` tells what is in it.
#[tauri::command(async)]
pub fn choose_folder(window: WebviewWindow, shelves: State<'_, Shelves>) -> Option<PathBuf> {
    let folder = shelves.choose(&window, |dialog| dialog.set_title("Pilih folder foto rontgen").pick_folder())?;
    shelves.lock().set_folder(Some(folder.clone()));
    Some(folder)
}

#[tauri::command(async)]
pub fn list_folder(shelves: State<'_, Shelves>) -> Result<Listing, Code> {
    let folder = shelves.lock().saved.folder.clone().ok_or("not_found")?;
    let listing = list(&folder, MAX_FILES)?;
    shelves.lock().know(&listing);
    Ok(listing)
}

#[tauri::command(async)]
pub fn close_folder(shelves: State<'_, Shelves>) {
    shelves.lock().set_folder(None);
}

#[tauri::command(async)]
pub fn read_file(shelves: State<'_, Shelves>, path: PathBuf) -> Result<Response, Code> {
    if !shelves.lock().known.contains(&path) {
        return Err("unknown");
    }
    read(&path).map(Response::new)
}

#[tauri::command(async)]
pub fn remember_file(shelves: State<'_, Shelves>, path: PathBuf) -> Result<(), Code> {
    shelves.lock().remember(path, millis(SystemTime::now()))
}

#[tauri::command(async)]
pub fn forget_files(shelves: State<'_, Shelves>, path: Option<PathBuf>) {
    shelves.lock().forget(path.as_deref());
}

#[cfg(test)]
mod tests {
    use super::*;

    /// An empty folder of its own for each test.
    fn folder(name: &str) -> PathBuf {
        let folder = std::env::temp_dir().join(format!("cxr-shelf-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&folder);
        fs::create_dir_all(&folder).unwrap();
        folder
    }

    fn names(listing: &Listing) -> Vec<String> {
        let mut names: Vec<_> = listing.files.iter().map(|file| format!("{}|{}", file.place, file.name)).collect();
        names.sort();
        names
    }

    #[test]
    fn lists_what_can_be_an_xray() {
        let root = folder("list");
        fs::create_dir(root.join("sub")).unwrap();
        fs::write(root.join("a.png"), "broken, but it must be seen").unwrap();
        fs::write(root.join("sub/B.DCM"), "").unwrap();
        fs::write(root.join("sub/no-extension"), [&[0; 128][..], b"DICM"].concat()).unwrap();
        for other in ["notes.txt", "DICOMDIR", "._a.png", "short"] {
            fs::write(root.join(other), "x").unwrap();
        }
        let listing = list(&root, MAX_FILES).unwrap();
        assert_eq!(names(&listing), ["sub|B.DCM", "sub|no-extension", "|a.png"]);
        assert_eq!((listing.skipped, listing.unreadable, listing.truncated), (4, 0, false));
        assert!(listing.files.iter().all(|file| file.modified.is_some()));

        assert!(list(&root, 3).unwrap().truncated);
        assert_eq!(list(&root.join("gone"), MAX_FILES).unwrap_err(), "not_found");
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn remembers_only_files_it_knows() {
        let root = folder("recent");
        let store = root.join("data/home.json");
        for n in 0..25 {
            fs::write(root.join(format!("{n}.png")), "x").unwrap();
        }
        let mut shelf = Shelf::stored_in(store.clone());
        assert_eq!(shelf.remember(root.join("0.png"), 1), Err("unknown"));
        shelf.know(&list(&root, MAX_FILES).unwrap());
        for n in 0..25 {
            shelf.remember(root.join(format!("{n}.png")), n).unwrap();
        }
        shelf.remember(root.join("10.png"), 99).unwrap(); // again: it moves to the top, once
        shelf.set_folder(Some(root.clone()));

        let mut again = Shelf::stored_in(store.clone());
        let kept: Vec<_> = again.saved.recent.iter().map(|opened| opened.at).collect();
        assert_eq!(kept.len(), MAX_RECENT);
        assert_eq!(kept[..3], [99, 24, 23]);
        assert_eq!(again.saved.folder, Some(root.clone()));
        assert!(again.known.contains(&root.join("24.png")) && !again.known.contains(&root.join("1.png")));

        again.forget(Some(&root.join("24.png")));
        assert_eq!(again.saved.recent.len(), MAX_RECENT - 1);
        again.forget(None);
        assert!(Shelf::stored_in(store.clone()).saved.recent.is_empty());
        assert_eq!(Shelf::stored_in(store.clone()).saved.folder, Some(root.clone()));

        fs::write(&store, "{ broken").unwrap();
        assert!(Shelf::stored_in(store).saved.recent.is_empty());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn a_file_that_is_gone_or_too_large_has_a_code() {
        let root = folder("read");
        fs::write(root.join("a.png"), "abc").unwrap();
        assert_eq!(read(&root.join("a.png")).unwrap(), b"abc");
        assert_eq!(read(&root.join("b.png")), Err("not_found"));
        File::create(root.join("big.dcm")).unwrap().set_len(MAX_BYTES + 1).unwrap();
        assert_eq!(read(&root.join("big.dcm")), Err("too_large"));
        fs::remove_dir_all(root).unwrap();
    }
}
