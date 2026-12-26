//! sing-box's configuration as JSON: objects built field by field.

use serde_json::{Map, Value};

/// An object under construction. A field without a value, `null` or an empty
/// list, is not written: sing-box's default is what it has then.
#[derive(Debug, Clone, Default, PartialEq, Eq, Hash)]
pub(super) struct Object(Map<String, Value>);

impl Object {
    /// An object of the `type`.
    pub(super) fn of(kind: &str) -> Self {
        Self::default().with("type", kind)
    }

    /// The object with `key` set to `value`, if it is one.
    #[must_use]
    pub(super) fn with(mut self, key: &str, value: impl Into<Value>) -> Self {
        let value = value.into();
        let is_unset = value.is_null() || value.as_array().is_some_and(Vec::is_empty);
        if !is_unset {
            self.0.insert(key.to_owned(), value);
        }
        self
    }

    /// The object with the fields of `other` too.
    #[must_use]
    pub(super) fn and(mut self, other: Self) -> Self {
        self.0.extend(other.0);
        self
    }

    /// Whether the object has no field.
    pub(super) fn is_empty(&self) -> bool {
        self.0.is_empty()
    }
}

impl From<Object> for Value {
    fn from(object: Object) -> Self {
        Self::Object(object.0)
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn fields_without_a_value_are_left_out() {
        let object = Object::of("ws")
            .with("path", "/")
            .with("host", None::<&str>)
            .with("alpn", Vec::<String>::new())
            .and(Object::default().with("early", Some(0)));
        assert_eq!(
            Value::from(object),
            json!({ "type": "ws", "path": "/", "early": 0 })
        );
        assert!(Object::default().with("x", Value::Null).is_empty());
    }
}
