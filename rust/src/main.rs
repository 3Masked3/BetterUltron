#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

#[cfg(not(windows))]
compile_error!("BetterUltron requires the x86_64-pc-windows-msvc target.");

mod app;
mod config;
mod i18n;
mod platform;
mod worker;

use anyhow::{Result, anyhow};
use eframe::egui;

fn main() {
    if let Err(error) = run() {
        // The release build uses the Windows subsystem, so this also works without a console.
        platform::show_startup_error(&format!("{error:#}"));
        std::process::exit(1);
    }
}

fn run() -> Result<()> {
    let options = eframe::NativeOptions {
        renderer: eframe::Renderer::Glow,
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([760.0, 660.0])
            .with_min_inner_size([520.0, 560.0]),
        ..Default::default()
    };
    eframe::run_native(
        "BetterUltron · Rust",
        options,
        Box::new(|context| Ok(Box::new(app::DesktopApp::new(context)))),
    )
    .map_err(|error| anyhow!("Falha ao iniciar a janela nativa: {error}"))
}
