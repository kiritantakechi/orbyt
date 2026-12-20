//! Durations as the model writes them: whole numbers, each with its unit,
//! such as `30s`, `90m` or `1h30m`.

use std::time::Duration;

/// Why a duration is not one.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
#[error("{0:?} is not a duration such as 30s, 10m, 6h or 1d")]
pub(crate) struct DurationError(pub(crate) String);

/// `text` as a duration: numbers each followed by `s`, `m`, `h` or `d`.
///
/// # Errors
///
/// When `text` is empty, a number lacks its unit, or the sum overflows.
pub(crate) fn parse(text: &str) -> Result<Duration, DurationError> {
    let error = || DurationError(text.to_owned());
    let mut seconds: u64 = 0;
    let mut number: Option<u64> = None;
    for character in text.chars() {
        if let Some(digit) = character.to_digit(10) {
            let value = number
                .unwrap_or(0)
                .checked_mul(10)
                .and_then(|value| value.checked_add(u64::from(digit)))
                .ok_or_else(error)?;
            number = Some(value);
            continue;
        }
        let unit = match character {
            's' => 1,
            'm' => 60,
            'h' => 60 * 60,
            'd' => 24 * 60 * 60,
            _ => return Err(error()),
        };
        let value = number.take().ok_or_else(error)?;
        seconds = value
            .checked_mul(unit)
            .and_then(|value| seconds.checked_add(value))
            .ok_or_else(error)?;
    }
    if number.is_some() || text.is_empty() {
        return Err(error());
    }
    Ok(Duration::from_secs(seconds))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn units_add_up() {
        assert_eq!(parse("30s"), Ok(Duration::from_secs(30)));
        assert_eq!(parse("10m"), Ok(Duration::from_secs(600)));
        assert_eq!(parse("1h30m"), Ok(Duration::from_mins(90)));
        assert_eq!(parse("1d"), Ok(Duration::from_hours(24)));
    }

    #[test]
    fn malformed_durations_are_refused() {
        for text in ["", "30", "s", "1x", "1h 2m", "-1s", "99999999999999999999s"] {
            assert!(parse(text).is_err(), "{text:?}");
        }
    }
}
