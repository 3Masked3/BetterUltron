use std::collections::BTreeMap;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::path::PathBuf;

use anyhow::{Context, Result, anyhow};
use base64::{Engine, engine::general_purpose::STANDARD};
use serde::{Deserialize, Serialize};
use tempfile::Builder;
use thiserror::Error;
use url::{Host, Url};
use zeroize::Zeroizing;

use crate::platform;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Theme {
    #[default]
    Ultron,
    Jarvis,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Language {
    #[default]
    Pt,
    En,
    Es,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Provider {
    #[default]
    Nvidia,
    Ollama,
    Compatible,
}

impl Provider {
    pub const ALL: [Self; 3] = [Self::Nvidia, Self::Ollama, Self::Compatible];

    pub fn name(self) -> &'static str {
        match self {
            Self::Nvidia => "NVIDIA",
            Self::Ollama => "Ollama",
            Self::Compatible => "OpenAI-compatible",
        }
    }
}

#[derive(Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Connection {
    endpoint: String,
    model: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    dpapi_key: Option<String>,
}

impl Connection {
    fn for_provider(provider: Provider) -> Self {
        let (endpoint, model) = match provider {
            Provider::Nvidia => (
                "https://integrate.api.nvidia.com/v1",
                "nvidia/nemotron-3.5-lightning-30b-a3b",
            ),
            Provider::Ollama => ("http://127.0.0.1:11434", "nemotron-3.5-bolt:e2b"),
            Provider::Compatible => ("https://api.openai.com/v1", ""),
        };
        Self {
            endpoint: endpoint.into(),
            model: model.into(),
            dpapi_key: None,
        }
    }
}

#[derive(Clone, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Settings {
    version: u32,
    theme: Theme,
    language: Language,
    provider: Provider,
    connections: BTreeMap<Provider, Connection>,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            version: 1,
            theme: Theme::default(),
            language: Language::default(),
            provider: Provider::default(),
            connections: BTreeMap::new(),
        }
    }
}

// The UI sees connection metadata and a boolean. It never receives a decrypted key.
#[derive(Clone)]
pub struct ConnectionView {
    pub endpoint: String,
    pub model: String,
    pub credential_saved: bool,
}

pub struct View {
    pub theme: Theme,
    pub language: Language,
    pub provider: Provider,
    pub connections: BTreeMap<Provider, ConnectionView>,
}

impl Default for View {
    fn default() -> Self {
        Settings::default().view()
    }
}

pub enum CredentialChange {
    Keep,
    Replace(Zeroizing<String>),
    Remove,
}

pub struct SaveRequest {
    pub theme: Theme,
    pub language: Language,
    pub provider: Provider,
    pub endpoint: String,
    pub model: String,
    pub credential: CredentialChange,
}

#[derive(Debug, Error)]
pub enum Validation {
    #[error("URL inválida / Invalid endpoint URL")]
    Endpoint,
    #[error("Informe um modelo válido / Enter a valid model ID")]
    Model,
    #[error("Informe uma chave sem espaços / Enter a key without spaces")]
    Key,
}

fn checked_endpoint(value: &str, provider: Provider) -> Result<String, Validation> {
    let raw = value.trim();
    if raw.len() > 2048 || raw.chars().any(char::is_whitespace) {
        return Err(Validation::Endpoint);
    }
    let mut url = Url::parse(raw).map_err(|_| Validation::Endpoint)?;
    let localhost = match url.host() {
        Some(Host::Ipv4(address)) => address.is_loopback(),
        Some(Host::Ipv6(address)) => address.is_loopback(),
        Some(Host::Domain(name)) => name == "localhost",
        None => false,
    };
    if url.host().is_none()
        || !(url.scheme() == "https"
            || (provider == Provider::Ollama && url.scheme() == "http" && localhost))
        || !url.username().is_empty()
        || url.password().is_some()
        || url.query().is_some()
        || url.fragment().is_some()
        || (provider == Provider::Nvidia
            && (url.host_str() != Some("integrate.api.nvidia.com")
                || url.port_or_known_default() != Some(443)
                || url.path().trim_end_matches('/') != "/v1"))
    {
        return Err(Validation::Endpoint);
    }
    let path = url.path().trim_end_matches('/').to_owned();
    url.set_path(&path);
    Ok(url.to_string().trim_end_matches('/').to_owned())
}

impl Settings {
    pub fn view(&self) -> View {
        let connections = Provider::ALL
            .into_iter()
            .map(|provider| {
                let row = self
                    .connections
                    .get(&provider)
                    .cloned()
                    .unwrap_or_else(|| Connection::for_provider(provider));
                (
                    provider,
                    ConnectionView {
                        endpoint: row.endpoint,
                        model: row.model,
                        credential_saved: row.dpapi_key.is_some(),
                    },
                )
            })
            .collect();
        View {
            theme: self.theme,
            language: self.language,
            provider: self.provider,
            connections,
        }
    }

    fn apply(&self, request: SaveRequest) -> Result<Self> {
        let model = request.model.trim();
        if model.is_empty()
            || model.len() > 240
            || model
                .chars()
                .any(|ch| ch.is_control() || ch.is_whitespace())
        {
            return Err(Validation::Model.into());
        }
        let mut next = self.clone();
        next.theme = request.theme;
        next.language = request.language;
        next.provider = request.provider;
        let profile = next
            .connections
            .entry(request.provider)
            .or_insert_with(|| Connection::for_provider(request.provider));
        let endpoint = checked_endpoint(&request.endpoint, request.provider)?;
        if endpoint != profile.endpoint
            && profile.dpapi_key.is_some()
            && matches!(request.credential, CredentialChange::Keep)
        {
            return Err(anyhow!(
                "Ao trocar a URL, substitua ou remova a chave salva / Replace or remove the saved key when changing its URL"
            ));
        }
        profile.endpoint = endpoint;
        profile.model = model.to_owned();
        match request.credential {
            CredentialChange::Keep => {}
            CredentialChange::Remove => profile.dpapi_key = None,
            CredentialChange::Replace(value) => {
                let secret = value.trim();
                if secret.is_empty()
                    || secret.len() > 4096
                    || secret
                        .chars()
                        .any(|ch| ch.is_whitespace() || ch.is_control())
                {
                    return Err(Validation::Key.into());
                }
                profile.dpapi_key = Some(
                    STANDARD.encode(platform::protect(secret.as_bytes()).context("DPAPI protect")?),
                );
            }
        }
        Ok(next)
    }

    pub fn verify_key(&self, provider: Provider) -> Result<()> {
        let blob = self
            .connections
            .get(&provider)
            .and_then(|profile| profile.dpapi_key.as_ref())
            .context("Nenhuma chave salva / No key saved")?;
        let sealed = STANDARD.decode(blob).context("Invalid DPAPI storage")?;
        let secret = platform::unprotect(&sealed).context("DPAPI unprotect")?;
        if secret.is_empty() || std::str::from_utf8(&secret).is_err() {
            return Err(anyhow!("Credencial inválida / Invalid credential"));
        }
        Ok(())
    }
}

pub struct Store {
    path: PathBuf,
    // Windows releases this lock when the worker exits or the process closes.
    _lock: File,
}

impl Store {
    pub fn for_current_user() -> Result<Self> {
        let local = std::env::var_os("LOCALAPPDATA").context("LOCALAPPDATA indisponível")?;
        Self::open_at(PathBuf::from(local).join("BetterUltron").join("Rust"))
    }

    fn open_at(directory: PathBuf) -> Result<Self> {
        fs::create_dir_all(&directory)
            .context("Criar diretório de configuração / Create settings directory")?;
        let lock = OpenOptions::new()
            .read(true)
            .write(true)
            .create(true)
            .truncate(false)
            .open(directory.join("settings.lock"))
            .context("Abrir lock de configuração / Open settings lock")?;
        lock.try_lock()
            .context("Configuração em uso / Settings already in use")?;
        Ok(Self {
            path: directory.join("settings.toml"),
            _lock: lock,
        })
    }

    pub fn load(&self) -> Result<Settings> {
        let contents = match fs::read_to_string(&self.path) {
            Ok(contents) => contents,
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Settings::default()),
            Err(error) => return Err(error).context("Ler configurações / Read settings"),
        };
        let state: Settings = toml::from_str(&contents)
            // Serde parse errors can quote the input. Only show a safe message here.
            .map_err(|_| anyhow!("Configuração TOML inválida / Invalid settings TOML"))?;
        if state.version != 1 {
            return Err(anyhow!(
                "Versão de configuração incompatível / Unsupported settings version"
            ));
        }
        Ok(state)
    }

    pub fn save(&self, current: &mut Settings, request: SaveRequest) -> Result<View> {
        let next = current.apply(request)?;
        let payload = toml::to_string_pretty(&next)
            .context("Serializar configurações / Serialize settings")?;
        let folder = self
            .path
            .parent()
            .context("Diretório de configuração / Settings directory")?;
        let mut temp = Builder::new()
            .prefix("settings-")
            .suffix(".tmp")
            .tempfile_in(folder)?;
        temp.write_all(payload.as_bytes())?;
        temp.as_file().sync_all()?;
        temp.persist(&self.path)
            .context("Salvar configurações / Save settings")?;
        let view = next.view();
        *current = next;
        Ok(view)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn nvidia(credential: CredentialChange) -> SaveRequest {
        SaveRequest {
            theme: Theme::Jarvis,
            language: Language::En,
            provider: Provider::Nvidia,
            endpoint: Connection::for_provider(Provider::Nvidia).endpoint,
            model: "unit-test-model".into(),
            credential,
        }
    }

    #[test]
    fn persists_replaces_and_removes_dpapi_key() {
        let dir = tempfile::tempdir().unwrap();
        let store = Store::open_at(dir.path().into()).unwrap();
        let mut state = store.load().unwrap();
        const DUMMY: &str = "unit-test-only-credential";
        store
            .save(
                &mut state,
                nvidia(CredentialChange::Replace(Zeroizing::new(DUMMY.into()))),
            )
            .unwrap();
        assert!(!fs::read_to_string(&store.path).unwrap().contains(DUMMY));
        let mut reopened = store.load().unwrap();
        reopened.verify_key(Provider::Nvidia).unwrap();
        assert_eq!(reopened.view().theme, Theme::Jarvis);
        assert_eq!(reopened.view().language, Language::En);
        store
            .save(&mut reopened, nvidia(CredentialChange::Keep))
            .unwrap();
        reopened.verify_key(Provider::Nvidia).unwrap();
        store
            .save(&mut reopened, nvidia(CredentialChange::Remove))
            .unwrap();
        assert!(store.load().unwrap().verify_key(Provider::Nvidia).is_err());
    }

    #[test]
    fn validates_endpoint_and_keeps_previous_state_after_failure() {
        let dir = tempfile::tempdir().unwrap();
        let store = Store::open_at(dir.path().into()).unwrap();
        let mut state = store.load().unwrap();
        store
            .save(&mut state, nvidia(CredentialChange::Keep))
            .unwrap();
        let before = fs::read(&store.path).unwrap();
        let mut request = nvidia(CredentialChange::Keep);
        request.endpoint = "https://integrate.api.nvidia.com.example.org/v1".into();
        assert!(store.save(&mut state, request).is_err());
        assert_eq!(fs::read(&store.path).unwrap(), before);
        assert!(checked_endpoint("http://[::1]:11434", Provider::Ollama).is_ok());
        assert!(checked_endpoint("http://192.168.1.10:11434", Provider::Ollama).is_err());
        assert!(Store::open_at(dir.path().into()).is_err());
    }
}
