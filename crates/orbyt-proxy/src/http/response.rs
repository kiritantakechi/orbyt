//! A request sent on a stream, and its answer read whole: HTTP/1.1's header and
//! the three ways a body ends.

use std::io::{self, Read, Write};

/// A response's header, at most.
const HEADER: usize = 64 * 1024;
/// A response's body, at most: a subscription of thousands of nodes is a few
/// hundred KiB.
const BODY: usize = 8 * 1024 * 1024;
/// Headers parsed, at most.
const HEADERS: usize = 64;

/// What a request was answered with.
#[derive(Debug)]
pub(super) enum Answer {
    Body(Vec<u8>),
    Redirect(String),
}

/// Why a request got no answer that can be used.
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

/// What a response's header says of the rest.
#[derive(Debug)]
struct Head {
    status: u16,
    framing: Framing,
    location: Option<String>,
    /// The header's own length.
    length: usize,
}

/// How a body ends. Closed: HTTP/1.1's three ways.
#[derive(Debug, Clone, Copy)]
enum Framing {
    Chunked,
    Length(usize),
    Close,
}

/// Sends `request` on `stream`, and reads the answer.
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

/// The response's header, read into `buffer` with what comes after it.
fn read_head<S: Read>(stream: &mut S, buffer: &mut Vec<u8>) -> Result<Head, AnswerError> {
    loop {
        if let Some(head) = parse_head(buffer)? {
            return Ok(head);
        }
        if buffer.len() >= HEADER {
            return Err(AnswerError::Malformed);
        }
        read_on(stream, buffer)?;
    }
}

/// The header `buffer` starts with; `None` while it is not whole.
fn parse_head(buffer: &[u8]) -> Result<Option<Head>, AnswerError> {
    let mut headers = [httparse::EMPTY_HEADER; HEADERS];
    let mut response = httparse::Response::new(&mut headers);
    let length = match response.parse(buffer) {
        Ok(httparse::Status::Complete(length)) => length,
        Ok(httparse::Status::Partial) => return Ok(None),
        Err(_) => return Err(AnswerError::Malformed),
    };
    let header = |name: &str| {
        response
            .headers
            .iter()
            .find(|header| header.name.eq_ignore_ascii_case(name))
            .and_then(|header| std::str::from_utf8(header.value).ok())
            .map(str::trim)
    };
    let is_chunked =
        header("transfer-encoding").is_some_and(|value| value.eq_ignore_ascii_case("chunked"));
    let framing = match header("content-length") {
        _ if is_chunked => Framing::Chunked,
        Some(length) => Framing::Length(length.parse().map_err(|_| AnswerError::Malformed)?),
        None => Framing::Close,
    };
    Ok(Some(Head {
        status: response.code.unwrap_or_default(),
        framing,
        location: header("location").map(str::to_owned),
        length,
    }))
}

/// The body, `read` of it already in hand.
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
            while read_more(stream, &mut read)? > 0 {
                if read.len() > BODY {
                    return Err(AnswerError::TooLong);
                }
            }
            Ok(read)
        }
    }
}

/// The body of chunks, `read` of them already in hand.
fn read_chunks<S: Read>(stream: &mut S, mut read: Vec<u8>) -> Result<Vec<u8>, AnswerError> {
    let mut body = Vec::new();
    let mut at = 0;
    loop {
        let left = read.get(at..).unwrap_or_default();
        let (header, size) = match httparse::parse_chunk_size(left) {
            Ok(httparse::Status::Complete(chunk)) => chunk,
            Ok(httparse::Status::Partial) => {
                read_on(stream, &mut read)?;
                continue;
            }
            Err(_) => return Err(AnswerError::Malformed),
        };
        if size == 0 {
            return Ok(body);
        }
        let size = usize::try_from(size).map_err(|_| AnswerError::TooLong)?;
        if body.len().saturating_add(size) > BODY {
            return Err(AnswerError::TooLong);
        }
        let start = at + header;
        let end = start + size;
        // The chunk's data, and the CRLF after it.
        at = end + 2;
        while read.len() < at {
            read_on(stream, &mut read)?;
        }
        body.extend(read.get(start..end).unwrap_or_default());
    }
}

/// Reads what `stream` has into `buffer`; its end here cuts the response
/// short.
fn read_on<S: Read>(stream: &mut S, buffer: &mut Vec<u8>) -> Result<(), AnswerError> {
    match read_more(stream, buffer)? {
        0 => Err(AnswerError::Malformed),
        _ => Ok(()),
    }
}

/// Reads what `stream` has into `buffer`; 0 at its end. TLS says its end, so
/// that a stream cut short is an error of its own.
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
    }

    /// A TLS stream whose other end goes away without saying so.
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
    fn failures_are_errors() {
        assert!(matches!(
            answer("HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n"),
            Err(AnswerError::Status(403))
        ));
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nshort"),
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
