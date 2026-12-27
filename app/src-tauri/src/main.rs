// No console window next to the app in release builds.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use tauri::{webview::NewWindowResponse, Url, WebviewUrl, WebviewWindowBuilder};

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

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("Asisten rontgen dada (prototipe riset)")
                .inner_size(1280.0, 820.0)
                .min_inner_size(720.0, 560.0)
                // Private profile: WebView2 keeps no cache or page data after the app closes.
                .incognito(true)
                // Lets the page receive dropped files itself, so no file system access is needed.
                .disable_drag_drop_handler()
                .on_navigation(is_app_url)
                .on_new_window(|_, _| NewWindowResponse::Deny)
                .build()?;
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
