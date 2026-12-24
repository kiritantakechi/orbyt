//! The metadata exchange: the HTTP request Windows makes to the address a
//! ResolveMatch gives, and the answer that names the router and its
//! workgroup.

use std::time::Duration;

use compio::{
    BufResult,
    io::{AsyncReadExt, AsyncWriteExt},
    net::TcpStream,
    time::timeout,
};

use super::soap::{Endpoint, Kind, Request};
use crate::random;

/// The most a request may hold, headers and body; Windows's is under 1 KiB.
const MAX_REQUEST: usize = 64 * 1024;

/// How long a client has to send its request.
const REQUEST_LIMIT: Duration = Duration::from_secs(10);

/// How many headers a request may have.
const MAX_HEADERS: usize = 32;

/// Answers the one request a connection carries, then closes it. A request
/// that is not the endpoint's metadata request gets 400 or 404.
pub(crate) async fn answer(mut stream: TcpStream, endpoint: &Endpoint) {
    let Ok(request) = timeout(REQUEST_LIMIT, read_request(&mut stream)).await else {
        log::debug!("a metadata request timed out");
        return;
    };
    let response = match request {
        Ok(Some((path, body))) => respond(endpoint, &path, &body),
        Ok(None) => status(400, "Bad Request"),
        Err(error) => {
            log::debug!("cannot read a metadata request: {error}");
            return;
        }
    };
    let BufResult(written, _) = stream.write_all(response).await;
    if let Err(error) = written {
        log::debug!("cannot answer a metadata request: {error}");
    }
}

/// The response to a POST of `body` to `path`.
fn respond(endpoint: &Endpoint, path: &str, body: &[u8]) -> Vec<u8> {
    if path.trim_start_matches('/') != endpoint.uuid {
        return status(404, "Not Found");
    }
    let request = std::str::from_utf8(body).ok().and_then(Request::read);
    let Some(request) = request.filter(|request| request.kind == Kind::Get) else {
        return status(400, "Bad Request");
    };
    let Ok(message_id) = random::uuid() else {
        return status(500, "Internal Server Error");
    };
    log::debug!("answered a metadata request");
    let xml = endpoint.get_response(&request, &message_id);
    let mut response = format!(
        "HTTP/1.1 200 OK\r\nContent-Type: application/soap+xml\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
        xml.len()
    )
    .into_bytes();
    response.extend(xml.into_bytes());
    response
}

fn status(code: u16, reason: &str) -> Vec<u8> {
    format!("HTTP/1.1 {code} {reason}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        .into_bytes()
}

/// Reads a POST: its path and body. `None` is a request that is not a POST
/// with a length, or is longer than [`MAX_REQUEST`].
async fn read_request(stream: &mut TcpStream) -> std::io::Result<Option<(String, Vec<u8>)>> {
    let mut buffer = Vec::with_capacity(4096);
    loop {
        match parse(&buffer) {
            Parsed::Complete { path, body } => return Ok(Some((path, body))),
            Parsed::Refused => return Ok(None),
            Parsed::Partial => {}
        }
        if buffer.len() >= MAX_REQUEST {
            return Ok(None);
        }
        buffer.reserve(4096);
        let BufResult(read, filled) = stream.append(buffer).await;
        buffer = filled;
        if read? == 0 {
            return Ok(None);
        }
    }
}

/// What the bytes read so far make.
#[derive(Debug, PartialEq, Eq)]
enum Parsed {
    Complete { path: String, body: Vec<u8> },
    Partial,
    Refused,
}

/// Reads the request at the start of `buffer`. Every number in it is the
/// client's.
fn parse(buffer: &[u8]) -> Parsed {
    let mut headers = [httparse::EMPTY_HEADER; MAX_HEADERS];
    let mut request = httparse::Request::new(&mut headers);
    let start = match request.parse(buffer) {
        Ok(httparse::Status::Complete(start)) => start,
        Ok(httparse::Status::Partial) => return Parsed::Partial,
        Err(_) => return Parsed::Refused,
    };
    let end = request
        .headers
        .iter()
        .find(|header| header.name.eq_ignore_ascii_case("Content-Length"))
        .and_then(|header| std::str::from_utf8(header.value).ok())
        .and_then(|value| value.trim().parse().ok())
        .and_then(|length| start.checked_add(length))
        .filter(|end| *end <= MAX_REQUEST);
    match (request.method, request.path, end) {
        (Some("POST"), Some(path), Some(end)) => {
            buffer
                .get(start..end)
                .map_or(Parsed::Partial, |body| Parsed::Complete {
                    path: path.to_owned(),
                    body: body.to_vec(),
                })
        }
        _ => Parsed::Refused,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::host::{HostName, Workgroup};

    fn endpoint() -> Endpoint {
        Endpoint {
            uuid: "12345678-1234-8234-9234-123456789abc".to_owned(),
            host: HostName::try_from("Orbyt".to_owned()).unwrap(),
            workgroup: Workgroup::try_from("WORKGROUP".to_owned()).unwrap(),
        }
    }

    fn get() -> String {
        format!(
            r#"<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope" xmlns:wsa="http://schemas.xmlsoap.org/ws/2004/08/addressing"><soap:Header><wsa:To>urn:uuid:{}</wsa:To><wsa:Action>http://schemas.xmlsoap.org/ws/2004/09/transfer/Get</wsa:Action><wsa:MessageID>urn:uuid:1</wsa:MessageID></soap:Header><soap:Body/></soap:Envelope>"#,
            endpoint().uuid
        )
    }

    #[test]
    fn complete_post_parses() {
        let request = "POST /x HTTP/1.1\r\nHost: a\r\nContent-Length: 3\r\n\r\nabc";
        assert_eq!(
            parse(request.as_bytes()),
            Parsed::Complete {
                path: "/x".to_owned(),
                body: b"abc".to_vec()
            }
        );
    }

    #[test]
    fn post_without_its_body_is_partial() {
        assert_eq!(
            parse(b"POST /x HTTP/1.1\r\nContent-Length: 3\r\n\r\na"),
            Parsed::Partial
        );
        assert_eq!(parse(b"POST /x HTTP/1.1\r\nContent-"), Parsed::Partial);
    }

    #[test]
    fn get_and_lengthless_post_are_refused() {
        assert_eq!(parse(b"GET / HTTP/1.1\r\n\r\n"), Parsed::Refused);
        assert_eq!(parse(b"POST / HTTP/1.1\r\n\r\n"), Parsed::Refused);
    }

    #[test]
    fn post_longer_than_a_request_is_refused() {
        for length in [MAX_REQUEST, usize::MAX] {
            let post = format!("POST / HTTP/1.1\r\nContent-Length: {length}\r\n\r\n");
            assert_eq!(parse(post.as_bytes()), Parsed::Refused, "{length}");
        }
    }

    #[test]
    fn metadata_request_to_the_endpoint_is_answered() {
        let response = respond(
            &endpoint(),
            &format!("/{}", endpoint().uuid),
            get().as_bytes(),
        );
        let response = String::from_utf8(response).unwrap();
        assert!(response.starts_with("HTTP/1.1 200 OK\r\n"));
        assert!(response.contains("<pub:Computer>Orbyt/Workgroup:WORKGROUP</pub:Computer>"));
    }

    #[test]
    fn request_to_another_path_is_not_found() {
        let response = respond(&endpoint(), "/other", get().as_bytes());
        assert!(response.starts_with(b"HTTP/1.1 404"));
    }

    #[test]
    fn request_other_than_get_is_refused() {
        let response = respond(&endpoint(), &format!("/{}", endpoint().uuid), b"<x/>");
        assert!(response.starts_with(b"HTTP/1.1 400"));
    }
}
