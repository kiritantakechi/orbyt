//! Closed sets whose values are words: the settings of a few values, the
//! schemes of an address and the backends' names, each spelled in one place
//! for what reads it and what writes it.

/// A closed set, each value of which has a word of its own.
pub(crate) trait Word: Copy + 'static {
    /// Every value, in the order a message lists them.
    const ALL: &'static [Self];

    /// The value's word.
    fn as_str(self) -> &'static str;

    /// The value whose word is `word`, if it is any's.
    fn from_word(word: &str) -> Option<Self> {
        Self::ALL
            .iter()
            .copied()
            .find(|value| value.as_str() == word)
    }

    /// Every word, comma-separated, for a message.
    fn list() -> String {
        Self::ALL
            .iter()
            .map(|value| value.as_str())
            .collect::<Vec<_>>()
            .join(", ")
    }
}
