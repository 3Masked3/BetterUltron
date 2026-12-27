use std::sync::mpsc::TryRecvError;

use eframe::egui::{self, Color32, RichText, TextEdit};
use zeroize::{Zeroize, Zeroizing};

use crate::config::{CredentialChange, Language, Provider, SaveRequest, Theme, View};
use crate::worker::{Reply, Request, Worker};

#[derive(Clone, Copy)]
enum Status {
    Loading,
    Ready,
    Saving,
    Verifying,
    Saved,
    Verified,
}

pub struct DesktopApp {
    worker: Option<Worker>,
    view: View,
    theme: Theme,
    language: Language,
    provider: Provider,
    endpoint: String,
    model: String,
    key: Zeroizing<String>,
    remove_key: bool,
    ready: bool,
    busy: bool,
    status: Status,
    error: Option<String>,
}

impl DesktopApp {
    pub fn new(context: &eframe::CreationContext<'_>) -> Self {
        let mut app = Self {
            worker: None,
            view: View::default(),
            theme: Theme::default(),
            language: Language::default(),
            provider: Provider::default(),
            endpoint: String::new(),
            model: String::new(),
            key: Zeroizing::new(String::new()),
            remove_key: false,
            ready: false,
            busy: false,
            status: Status::Loading,
            error: None,
        };
        app.apply_theme(&context.egui_ctx);
        app.start_worker(&context.egui_ctx);
        app
    }

    fn start_worker(&mut self, context: &egui::Context) {
        self.ready = false;
        self.busy = true;
        self.status = Status::Loading;
        self.error = None;
        match Worker::launch(context.clone()) {
            Ok(worker) => self.worker = Some(worker),
            Err(error) => {
                self.busy = false;
                self.error = Some(error.to_string());
            }
        }
    }

    fn accent(&self) -> Color32 {
        match self.theme {
            Theme::Ultron => Color32::from_rgb(255, 23, 68),
            Theme::Jarvis => Color32::from_rgb(0, 229, 255),
        }
    }

    fn apply_theme(&self, context: &egui::Context) {
        let mut visuals = egui::Visuals::dark();
        visuals.selection.bg_fill = self.accent().gamma_multiply(0.3);
        visuals.selection.stroke.color = self.accent();
        visuals.hyperlink_color = self.accent();
        visuals.panel_fill = match self.theme {
            Theme::Ultron => Color32::from_rgb(18, 12, 17),
            Theme::Jarvis => Color32::from_rgb(7, 20, 31),
        };
        context.set_visuals(visuals);
    }

    fn select_connection(&mut self) {
        let connection = &self.view.connections[&self.provider];
        self.endpoint.clone_from(&connection.endpoint);
        self.model.clone_from(&connection.model);
        self.key.zeroize();
        self.remove_key = false;
    }

    fn change_view(&mut self, view: View, context: &egui::Context) {
        self.theme = view.theme;
        self.language = view.language;
        self.provider = view.provider;
        self.view = view;
        self.select_connection();
        self.apply_theme(context);
        self.ready = true;
    }

    fn dispatch(&mut self, request: Request, status: Status) {
        let accepted = self
            .worker
            .as_ref()
            .is_some_and(|worker| worker.requests.try_send(request).is_ok());
        if accepted {
            self.error = None;
            self.busy = true;
            self.status = status;
        } else {
            self.error = Some(
                self.language
                    .text(
                        "Operação indisponível.",
                        "Operation unavailable.",
                        "Operación no disponible.",
                    )
                    .into(),
            );
        }
    }

    fn save(&mut self) {
        let credential = if self.remove_key {
            CredentialChange::Remove
        } else if self.key.is_empty() {
            CredentialChange::Keep
        } else {
            CredentialChange::Replace(Zeroizing::new(std::mem::take(&mut *self.key)))
        };
        self.dispatch(
            Request::Save(SaveRequest {
                theme: self.theme,
                language: self.language,
                provider: self.provider,
                endpoint: self.endpoint.clone(),
                model: self.model.clone(),
                credential,
            }),
            Status::Saving,
        );
    }

    fn poll(&mut self, context: &egui::Context) {
        let Some(worker) = &self.worker else { return };
        match worker.replies.try_recv() {
            Ok(reply) => {
                self.busy = false;
                self.error = None;
                match reply {
                    Reply::Loaded(Ok(view)) => {
                        self.change_view(view, context);
                        self.status = Status::Ready;
                    }
                    Reply::Saved(Ok(view)) => {
                        self.change_view(view, context);
                        self.status = Status::Saved;
                    }
                    Reply::Verified(Ok(())) => self.status = Status::Verified,
                    Reply::Loaded(Err(error))
                    | Reply::Saved(Err(error))
                    | Reply::Verified(Err(error)) => {
                        self.error = Some(error);
                        self.status = Status::Ready;
                    }
                }
            }
            Err(TryRecvError::Empty) => {}
            Err(TryRecvError::Disconnected) => {
                self.worker = None;
                self.ready = false;
                self.busy = false;
                self.error.get_or_insert_with(|| {
                    "Worker de configuração desconectado / Settings worker disconnected".into()
                });
            }
        }
    }

    fn status_text(&self) -> &str {
        let language = self.language;
        match self.status {
            Status::Loading => language.text(
                "Carregando configurações…",
                "Loading settings…",
                "Cargando ajustes…",
            ),
            Status::Ready => language.text("Pronto", "Ready", "Listo"),
            Status::Saving => language.text("Salvando…", "Saving…", "Guardando…"),
            Status::Verifying => language.text(
                "Verificando chave local…",
                "Checking local key…",
                "Comprobando la clave local…",
            ),
            Status::Saved => language.text(
                "Configurações salvas.",
                "Settings saved.",
                "Ajustes guardados.",
            ),
            Status::Verified => language.text(
                "O DPAPI conseguiu abrir a chave.",
                "DPAPI decrypted the saved key.",
                "DPAPI abrió la clave guardada.",
            ),
        }
    }

    fn form(&mut self, ui: &mut egui::Ui) {
        let l = self.language;
        ui.heading(l.text("Aparência", "Appearance", "Apariencia"));
        let previous_theme = self.theme;
        let previous_provider = self.provider;
        egui::Grid::new("settings-fields")
            .num_columns(2)
            .spacing([16.0, 12.0])
            .show(ui, |ui| {
                ui.label(l.text("Idioma", "Language", "Idioma"));
                egui::ComboBox::from_id_salt("language")
                    .selected_text(self.language.name())
                    .show_ui(ui, |ui| {
                        for language in [Language::Pt, Language::En, Language::Es] {
                            ui.selectable_value(&mut self.language, language, language.name());
                        }
                    });
                ui.end_row();
                ui.label(l.text("Tema", "Theme", "Tema"));
                ui.horizontal(|ui| {
                    ui.selectable_value(&mut self.theme, Theme::Ultron, "Ultron");
                    ui.selectable_value(&mut self.theme, Theme::Jarvis, "Jarvis");
                });
                ui.end_row();
            });
        if self.theme != previous_theme {
            self.apply_theme(ui.ctx());
        }

        ui.add_space(20.0);
        ui.heading(l.text("Conexão", "Connection", "Conexión"));
        ui.label(l.text(
            "Salve um perfil para usar quando o chat for migrado.",
            "Save a profile for use when chat is migrated.",
            "Guarda un perfil para cuando se migre el chat.",
        ));
        ui.add_space(8.0);
        let width = (ui.available_width() - 130.0).clamp(230.0, 470.0);
        egui::Grid::new("provider-fields")
            .num_columns(2)
            .spacing([16.0, 12.0])
            .show(ui, |ui| {
                ui.label(l.text("Provedor", "Provider", "Proveedor"));
                egui::ComboBox::from_id_salt("provider")
                    .selected_text(self.provider.name())
                    .show_ui(ui, |ui| {
                        for provider in Provider::ALL {
                            ui.selectable_value(&mut self.provider, provider, provider.name());
                        }
                    });
                ui.end_row();
                if self.provider != previous_provider {
                    self.select_connection();
                }
                ui.label(l.text("URL base", "Base URL", "URL base"));
                ui.add_enabled(
                    self.provider != Provider::Nvidia,
                    TextEdit::singleline(&mut self.endpoint)
                        .desired_width(width)
                        .char_limit(2048),
                );
                ui.end_row();
                ui.label(l.text("Modelo", "Model", "Modelo"));
                ui.add(
                    TextEdit::singleline(&mut self.model)
                        .desired_width(width)
                        .char_limit(240),
                );
                ui.end_row();
                ui.label(l.text("Nova chave", "New key", "Nueva clave"));
                ui.add_enabled_ui(!self.remove_key, |ui| {
                    let edit = TextEdit::singleline(&mut *self.key)
                        .password(true)
                        .desired_width(width)
                        .char_limit(4096)
                        .hint_text(l.text("Opcional", "Optional", "Opcional"));
                    let mut output = edit.show(ui);
                    // Password mode masks the text. Clear egui's undo history each frame as well.
                    output.state.clear_undoer();
                    output.state.store(ui.ctx(), output.response.id);
                });
                ui.end_row();
            });
        let has_key = self.view.connections[&self.provider].credential_saved;
        if has_key {
            ui.label(l.text(
                "Chave protegida pelo DPAPI do Windows.",
                "Key protected by Windows DPAPI.",
                "Clave protegida por DPAPI de Windows.",
            ));
            if ui
                .checkbox(
                    &mut self.remove_key,
                    l.text(
                        "Remover chave ao salvar",
                        "Remove key on save",
                        "Borrar la clave al guardar",
                    ),
                )
                .changed()
                && self.remove_key
            {
                self.key.zeroize();
            }
        }
        ui.add_space(16.0);
        ui.horizontal_wrapped(|ui| {
            if ui
                .button(l.text("Salvar configurações", "Save settings", "Guardar ajustes"))
                .clicked()
            {
                self.save();
            }
            if ui
                .add_enabled(
                    has_key && !self.remove_key,
                    egui::Button::new(l.text(
                        "Verificar chave local",
                        "Check local key",
                        "Comprobar clave local",
                    )),
                )
                .clicked()
            {
                self.dispatch(Request::Verify(self.provider), Status::Verifying);
            }
        });
    }
}

impl eframe::App for DesktopApp {
    fn logic(&mut self, context: &egui::Context, _: &mut eframe::Frame) {
        self.poll(context);
    }

    fn ui(&mut self, ui: &mut egui::Ui, _: &mut eframe::Frame) {
        let l = self.language;
        egui::Frame::central_panel(ui.style())
            .inner_margin(egui::Margin::same(24))
            .show(ui, |ui| {
                egui::ScrollArea::vertical().show(ui, |ui| {
                    ui.heading(
                        RichText::new("BetterUltron")
                            .size(34.0)
                            .color(self.accent()),
                    );
                    ui.label(l.text(
                        "Configurações do aplicativo nativo",
                        "Native app settings",
                        "Ajustes de la aplicación nativa",
                    ));
                    ui.add_space(14.0);
                    ui.separator();
                    ui.add_space(14.0);
                    if self.ready {
                        ui.add_enabled_ui(!self.busy, |ui| self.form(ui));
                    } else if !self.busy
                        && ui
                            .button(l.text("Tentar de novo", "Retry", "Reintentar"))
                            .clicked()
                    {
                        self.start_worker(ui.ctx());
                    }
                    ui.add_space(12.0);
                    if let Some(error) = &self.error {
                        ui.colored_label(Color32::from_rgb(255, 154, 154), error);
                    } else {
                        ui.horizontal(|ui| {
                            if self.busy {
                                ui.spinner();
                            }
                            ui.label(self.status_text());
                        });
                    }
                });
            });
    }
}
