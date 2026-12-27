use std::io;
use std::sync::mpsc::{self, Receiver, SyncSender};
use std::thread;

use eframe::egui;

use crate::config::{Provider, SaveRequest, Store, View};

pub enum Request {
    Save(SaveRequest),
    Verify(Provider),
}

pub enum Reply {
    Loaded(Result<View, String>),
    Saved(Result<View, String>),
    Verified(Result<(), String>),
}

pub struct Worker {
    pub requests: SyncSender<Request>,
    pub replies: Receiver<Reply>,
}

impl Worker {
    pub fn launch(context: egui::Context) -> io::Result<Self> {
        let (requests, work) = mpsc::sync_channel(1);
        let (results, replies) = mpsc::channel();
        thread::Builder::new()
            .name("betterultron-settings".into())
            .spawn(move || {
                // The worker owns the persistent state. The UI queues requests and never holds a disk lock.
                let send = |result| {
                    let delivered = results.send(result).is_ok();
                    context.request_repaint();
                    delivered
                };
                let opened = Store::for_current_user().and_then(|store| Ok((store.load()?, store)));
                let (mut settings, store) = match opened {
                    Ok(value) => value,
                    Err(error) => {
                        send(Reply::Loaded(Err(format!("{error:#}"))));
                        return;
                    }
                };
                if !send(Reply::Loaded(Ok(settings.view()))) {
                    return;
                }
                for job in work {
                    let reply = match job {
                        Request::Save(request) => Reply::Saved(
                            store
                                .save(&mut settings, request)
                                .map_err(|error| format!("{error:#}")),
                        ),
                        Request::Verify(provider) => Reply::Verified(
                            settings
                                .verify_key(provider)
                                .map_err(|error| format!("{error:#}")),
                        ),
                    };
                    if !send(reply) {
                        break;
                    }
                }
            })?;
        Ok(Self { requests, replies })
    }
}
