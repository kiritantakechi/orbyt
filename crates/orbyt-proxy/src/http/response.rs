//! HTTP/1.1 response parser supporting `Content-Length`, `Transfer-Encoding: chunked`,
//! and connection-close body framing.

use std::io::{self, Read, Write};

/// Maximum HTTP response header or chunk-header block size in bytes.
const HEADER: usize = 64 * 1024;
/// Maximum HTTP response body size (8 MiB, ample for multi-thousand-node subscriptions).
const BODY: usize = 8 * 1024 * 1024;
/// Maximum number of HTTP response or trailer headers parsed.
const HEADERS: usize = 64;

/// Decoded HTTP response outcome.
#[derive(Debug)]
pub(super) enum Answer {
    Body(Vec<u8>),
    Redirect(String),
}

/// HTTP response framing or status error.
#[derive(Debug, thiserror::Error)]
pub(super) enum AnswerError {
    #[error("the connection failed")]
    Io(#[from] io::Error),
    #[error("a malformed response")]
    Malformed,
    #[error("HTTP status {0}")]
    Status(u16),
    #[error("a body over {BODY} bytes")]
    TooLong,
}

/// Parsed HTTP response status and body-framing metadata.
#[derive(Debug)]
struct Head {
    status: u16,
    framing: Framing,
    location: Option<String>,
    /// Byte offset where the response headers end and the body begins.
    length: usize,
}

/// HTTP/1.1 response body termination strategy. Closed.
#[derive(Debug, Clone, Copy)]
enum Framing {
    Chunked,
    Length(usize),
    Close,
}

impl Head {
    /// Whether another response follows this one. None follows a 101, which
    /// hands the connection to a protocol that the request never asked for.
    const fn is_interim(&self) -> bool {
        matches!(self.status, 100 | 102..200)
    }
}

/// Sends `request` over `stream` and reads the full HTTP/1.1 response.
pub(super) fn exchange<S: Read + Write>(
    stream: &mut S,
    request: &str,
) -> Result<Answer, AnswerError> {
    stream.write_all(request.as_bytes())?;
    stream.flush()?;
    let mut buffer = Vec::new();
    let head = read_head(stream, &mut buffer)?;
    match head.status {
        200 => {
            let body = buffer.split_off(head.length);
            read_body(stream, body, head.framing).map(Answer::Body)
        }
        304 => Err(AnswerError::Status(304)),
        300..400 => head
            .location
            .map(Answer::Redirect)
            .ok_or(AnswerError::Malformed),
        status => Err(AnswerError::Status(status)),
    }
}

/// Reads from `stream` into `buffer` until it begins with the header block of
/// the final response, dropping the interim responses a server may send before
/// it (RFC 9110 §15.2).
fn read_head<S: Read>(stream: &mut S, buffer: &mut Vec<u8>) -> Result<Head, AnswerError> {
    loop {
        match parse_head(buffer)? {
            Some(head) if head.is_interim() => drop(buffer.drain(..head.length)),
            Some(head) => return Ok(head),
            None if buffer.len() >= HEADER => return Err(AnswerError::Malformed),
            None => read_on(stream, buffer)?,
        }
    }
}

/// Parses the HTTP response header prefix of `buffer`, returning `Ok(None)`
/// while incomplete.
fn parse_head(buffer: &[u8]) -> Result<Option<Head>, AnswerError> {
    let mut headers = [httparse::EMPTY_HEADER; HEADERS];
    let mut response = httparse::Response::new(&mut headers);
    let length = match response.parse(buffer) {
        Ok(httparse::Status::Complete(length)) => length,
        Ok(httparse::Status::Partial) => return Ok(None),
        Err(_) => return Err(AnswerError::Malformed),
    };
    let values = |name: &'static str| {
        response
            .headers
            .iter()
            .filter(move |header| header.name.eq_ignore_ascii_case(name))
            .map(|header| std::str::from_utf8(header.value).map(str::trim))
    };
    let mut is_chunked = false;
    for encoding in values("transfer-encoding") {
        let encoding = encoding.map_err(|_| AnswerError::Malformed)?;
        if encoding.eq_ignore_ascii_case("chunked") && !is_chunked {
            is_chunked = true;
        } else {
            return Err(AnswerError::Malformed);
        }
    }
    let mut content_length: Option<usize> = None;
    for value in values("content-length") {
        let parsed = value
            .ok()
            .and_then(|text| text.parse::<usize>().ok())
            .ok_or(AnswerError::Malformed)?;
        if content_length.is_some_and(|existing| existing != parsed) {
            return Err(AnswerError::Malformed);
        }
        content_length = Some(parsed);
    }
    let framing = if is_chunked {
        Framing::Chunked
    } else if let Some(length) = content_length {
        Framing::Length(length)
    } else {
        Framing::Close
    };
    let location = values("location")
        .next()
        .transpose()
        .map_err(|_| AnswerError::Malformed)?
        .map(str::to_owned);
    Ok(Some(Head {
        status: response.code.unwrap_or_default(),
        framing,
        location,
        length,
    }))
}

/// Reads the response body according to `framing`, starting from `read` bytes
/// already buffered after the header block.
fn read_body<S: Read>(
    stream: &mut S,
    mut read: Vec<u8>,
    framing: Framing,
) -> Result<Vec<u8>, AnswerError> {
    match framing {
        Framing::Chunked => read_chunks(stream, read),
        Framing::Length(length) => {
            if length > BODY {
                return Err(AnswerError::TooLong);
            }
            while read.len() < length {
                read_on(stream, &mut read)?;
            }
            read.truncate(length);
            Ok(read)
        }
        Framing::Close => {
            if read.len() > BODY {
                return Err(AnswerError::TooLong);
            }
            while read_more(stream, &mut read)? > 0 {
                if read.len() > BODY {
                    return Err(AnswerError::TooLong);
                }
            }
            Ok(read)
        }
    }
}

/// Decodes an HTTP/1.1 chunked body (RFC 9112 §7.1), enforcing [`HEADER`] on
/// chunk headers/trailers, [`BODY`] on payload bytes, and `\r\n` chunk delimiters.
fn read_chunks<S: Read>(stream: &mut S, mut read: Vec<u8>) -> Result<Vec<u8>, AnswerError> {
    let mut body = Vec::new();
    loop {
        let (header, size) = match httparse::parse_chunk_size(&read) {
            Ok(httparse::Status::Complete(chunk)) => chunk,
            Ok(httparse::Status::Partial) => {
                if read.len() >= HEADER {
                    return Err(AnswerError::Malformed);
                }
                read_on(stream, &mut read)?;
                continue;
            }
            Err(_) => return Err(AnswerError::Malformed),
        };
        if size == 0 {
            read.drain(..header);
            return finish_chunks(stream, &mut read).map(|()| body);
        }
        let size = usize::try_from(size).map_err(|_| AnswerError::TooLong)?;
        if body.len().saturating_add(size) > BODY {
            return Err(AnswerError::TooLong);
        }
        let data_end = header.checked_add(size).ok_or(AnswerError::TooLong)?;
        let frame_end = data_end.checked_add(2).ok_or(AnswerError::TooLong)?;
        while read.len() < frame_end {
            read_on(stream, &mut read)?;
        }
        if read.get(data_end..frame_end) != Some(b"\r\n") {
            return Err(AnswerError::Malformed);
        }
        body.extend_from_slice(read.get(header..data_end).unwrap_or_default());
        read.drain(..frame_end);
    }
}

/// Consumes any optional HTTP trailer headers and the terminating `\r\n` line
/// following the `0\r\n` last-chunk marker.
fn finish_chunks<S: Read>(stream: &mut S, read: &mut Vec<u8>) -> Result<(), AnswerError> {
    loop {
        let mut trailers = [httparse::EMPTY_HEADER; HEADERS];
        match httparse::parse_headers(read, &mut trailers) {
            Ok(httparse::Status::Complete(_)) => return Ok(()),
            Ok(httparse::Status::Partial) => {
                if read.len() >= HEADER {
                    return Err(AnswerError::Malformed);
                }
                read_on(stream, read)?;
            }
            Err(_) => return Err(AnswerError::Malformed),
        }
    }
}

/// Reads at least one byte from `stream` into `buffer`, treating premature EOF
/// as [`AnswerError::Malformed`].
fn read_on<S: Read>(stream: &mut S, buffer: &mut Vec<u8>) -> Result<(), AnswerError> {
    match read_more(stream, buffer)? {
        0 => Err(AnswerError::Malformed),
        _ => Ok(()),
    }
}

/// Appends up to 16 KiB from `stream` into `buffer`, returning `0` on clean EOF
/// (unclean TLS truncation surfaces as an [`io::Error`] from `rustls`).
fn read_more<S: Read>(stream: &mut S, buffer: &mut Vec<u8>) -> io::Result<usize> {
    let mut chunk = [0; 16 * 1024];
    let read = stream.read(&mut chunk)?;
    buffer.extend(chunk.get(..read).unwrap_or_default());
    Ok(read)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::Peer;

    fn answer(text: &str) -> Result<Answer, AnswerError> {
        exchange(&mut Peer::new(text), "GET / HTTP/1.1\r\n\r\n")
    }

    fn body(text: &str) -> Vec<u8> {
        match answer(text).unwrap() {
            Answer::Body(body) => body,
            Answer::Redirect(location) => panic!("redirected to {location}"),
        }
    }

    #[test]
    fn bodies_end_by_each_framing() {
        assert_eq!(
            body("HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello, and more"),
            b"hello"
        );
        assert_eq!(body("HTTP/1.1 200 OK\r\n\r\nto the end"), b"to the end");
        assert_eq!(
            body(
                "HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n7;x=y\r\n, world\r\n0\r\n\r\n"
            ),
            b"hello, world"
        );
        assert_eq!(
            body(
                "HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nhi\r\n0\r\nX-Trailer: ok\r\n\r\n"
            ),
            b"hi"
        );
    }

    /// Simulated TLS stream whose peer drops the connection without `close_notify`.
    struct Cut(Peer);

    impl Read for Cut {
        fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
            match self.0.read(buffer)? {
                0 => Err(io::ErrorKind::UnexpectedEof.into()),
                read => Ok(read),
            }
        }
    }

    impl Write for Cut {
        fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
            self.0.write(buffer)
        }

        fn flush(&mut self) -> io::Result<()> {
            self.0.flush()
        }
    }

    #[test]
    fn cut_stream_ends_no_body_but_one_of_known_length() {
        let answer = |text: &str| exchange(&mut Cut(Peer::new(text)), "GET / HTTP/1.1\r\n\r\n");
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\n\r\nto the en"),
            Err(AnswerError::Io(_))
        ));
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello"),
            Ok(Answer::Body(body)) if body == b"hello"
        ));
    }

    #[test]
    fn redirect_names_its_location() {
        let redirect =
            answer("HTTP/1.1 302 Found\r\nLocation: /next\r\nContent-Length: 0\r\n\r\n").unwrap();
        assert!(matches!(redirect, Answer::Redirect(location) if location == "/next"));
    }

    #[test]
    fn interim_responses_are_passed_over() {
        assert_eq!(
            body(
                "HTTP/1.1 103 Early Hints\r\nLink: </a>\r\n\r\nHTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nhi"
            ),
            b"hi"
        );
        assert!(matches!(
            answer("HTTP/1.1 103 Early Hints\r\n\r\n"),
            Err(AnswerError::Malformed)
        ));
    }

    #[test]
    fn failures_are_errors() {
        assert!(matches!(
            answer("HTTP/1.1 101 Switching Protocols\r\n\r\n"),
            Err(AnswerError::Status(101))
        ));
        assert!(matches!(
            answer("HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n"),
            Err(AnswerError::Status(403))
        ));
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nshort"),
            Err(AnswerError::Malformed)
        ));
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nContent-Length: 5\r\nContent-Length: 9\r\n\r\nhello"),
            Err(AnswerError::Malformed)
        ));
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nTransfer-Encoding: gzip\r\n\r\nhello"),
            Err(AnswerError::Malformed)
        ));
        assert!(matches!(
            answer("HTTP/1.1 304 Not Modified\r\nLocation: /next\r\n\r\n"),
            Err(AnswerError::Status(304))
        ));
        assert!(matches!(
            answer("HTTP/1.1 302 Found\r\nContent-Length: 0\r\n\r\n"),
            Err(AnswerError::Malformed)
        ));
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n9\r\nshort"),
            Err(AnswerError::Malformed)
        ));
        // Missing CRLF after chunk payload (`5\r\nhelloXX0\r\n\r\n`).
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhelloXX0\r\n\r\n"),
            Err(AnswerError::Malformed)
        ));
        // Truncated right after `0\r\n` without the terminating empty line.
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nhi\r\n0\r\n"),
            Err(AnswerError::Malformed)
        ));
        assert!(matches!(
            answer("garbage\r\n\r\n"),
            Err(AnswerError::Malformed)
        ));
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nContent-Length: 99999999999\r\n\r\n"),
            Err(AnswerError::TooLong)
        ));
    }
}
