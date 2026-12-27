use crate::config::Language;

impl Language {
    pub fn text(self, pt: &'static str, en: &'static str, es: &'static str) -> &'static str {
        match self {
            Self::Pt => pt,
            Self::En => en,
            Self::Es => es,
        }
    }

    pub fn name(self) -> &'static str {
        self.text("Português (Brasil)", "English", "Español")
    }
}
