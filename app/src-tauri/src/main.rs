// No console window next to the app in release builds.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod service;
mod shelf;

use std::sync::{
    atomic::{AtomicBool, Ordering},
    Mutex,
};

use service::{Address, Failure, Service};
use shelf::Shelves;
use tauri::{
    webview::{Color, NewWindowResponse},
    AppHandle, Manager, State, Theme, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent,
};

#[derive(Default)]
struct App {
    service: Mutex<Option<Service>>,
    /// The page has changes that are not saved.
    unsaved: AtomicBool,
    /// The page was told that the user wants to close, and has not answered yet.
    close_asked: AtomicBool,
}

/// The window may only ever show the app itself. The CSP does not cover navigation, so this
/// is what stops a link, a script or a dropped file from taking the window elsewhere.
fn is_app_url(url: &Url) -> bool {
    match (url.scheme(), url.host_str()) {
        // Windows serves the bundled page from http://tauri.localhost, other systems from tauri://.
        ("http" | "https", Some("tauri.localhost")) | ("tauri", _) => true,
        ("http", Some("127.0.0.1")) => cfg!(dev) && url.port() == Some(1420),
        _ => false,
    }
}

/// Gives the page the port and token, and starts the service when it is not running yet.
/// The lock makes a second call wait for the first instead of starting twice.
// `async`: runs outside the window's thread, so the window stays alive while Python starts.
#[tauri::command(async)]
fn connect_service(app: State<'_, App>, restart: bool) -> Result<Address, Failure> {
    let mut slot = app.service.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    if let Some(service) = slot.as_mut() {
        if !restart && service.is_running() {
            return Ok(service.address.clone());
        }
    }
    *slot = None; // stops the old one first
    let service = service::start(service::command(), service::START_TIMEOUT)?;
    let address = service.address.clone();
    *slot = Some(service);
    Ok(address)
}

#[tauri::command]
fn set_unsaved(app: State<'_, App>, unsaved: bool) {
    app.unsaved.store(unsaved, Ordering::Relaxed);
    app.close_asked.store(false, Ordering::Relaxed);
}

#[tauri::command]
fn close_window(window: WebviewWindow) -> tauri::Result<()> {
    window.destroy()
}

/// Asks the page before unsaved work is lost. A page that did not react to the first request is
/// broken, so the second one closes the window.
fn on_close(app: &AppHandle, api: &tauri::CloseRequestApi) {
    let state = app.state::<App>();
    if !state.unsaved.load(Ordering::Relaxed) || state.close_asked.swap(true, Ordering::Relaxed) {
        return;
    }
    if let Some(window) = app.get_webview_window("main") {
        if window.eval("window.dispatchEvent(new Event('cxr:close'))").is_ok() {
            api.prevent_close();
        }
    }
}

fn main() {
    tauri::Builder::default()
        .manage(App::default())
        .manage(Shelves::default())
        // These commands need no entry in capabilities/: Tauri accepts them from the app's own page only.
        .invoke_handler(tauri::generate_handler![
            connect_service,
            set_unsaved,
            close_window,
            shelf::load_shelf,
            shelf::choose_files,
            shelf::choose_folder,
            shelf::list_folder,
            shelf::close_folder,
            shelf::read_file,
            shelf::remember_file,
            shelf::forget_files,
        ])
        .setup(|app| {
            app.state::<Shelves>().load(app.handle());
            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("Asisten rontgen dada (prototipe riset)")
                .inner_size(1280.0, 720.0)
                .min_inner_size(960.0, 560.0)
                .maximized(true)
                .theme(Some(Theme::Dark))
                .background_color(Color(0, 0, 0, 255)) // no white flash in a dark room
                // Private profile: WebView2 keeps no cache or page data after the app closes.
                .incognito(true)
                // Lets the page receive dropped files itself. They come without a path, so they are
                // not in the list of recent files after the next start.
                .disable_drag_drop_handler()
                .on_navigation(is_app_url)
                .on_new_window(|_, _| NewWindowResponse::Deny)
                .build()?;
            let handle = app.handle().clone();
            window.on_window_event(move |event| {
                if let WindowEvent::CloseRequested { api, .. } = event {
                    on_close(&handle, api);
                }
            });
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("the app window could not be started");
}

#[cfg(test)]
mod tests {
    use super::is_app_url;

    #[test]
    fn only_the_app_may_load() {
        let allowed = |u: &str| is_app_url(&u.parse().unwrap());
        assert!(allowed("http://tauri.localhost/index.html"));
        for url in [
            "https://example.com/",
            "http://tauri.localhost.example.com/",
            "file:///C:/x.png",
            "http://127.0.0.1:8000/",
            "data:text/html,x",
        ] {
            assert!(!allowed(url), "{url}");
        }
    }
}
