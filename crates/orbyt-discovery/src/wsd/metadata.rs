//! HTTP WS-Transfer metadata exchange on TCP port 5357.
//!
//! Answers the `POST /<uuid>` SOAP `Get` request Windows sends to an endpoint's
//! `XAddrs` URL, returning the router's computer name and SMB workgroup.

use std::time::Duration;

use compio::{
    BufResult,
    io::{AsyncReadExt, AsyncWriteExt},
    net::TcpStream,
    time::timeout,
};

use super::soap::{Endpoint, Kind, Request};
use crate::random;

/// Maximum total size of an HTTP metadata request (headers + body; Windows WSD
/// requests are under 1 KiB).
const MAX_REQUEST: usize = 64 * 1024;

/// Per-phase I/O timeout bounding both request reading and response writing so
/// stalled peers cannot pin connection slots.
const REQUEST_LIMIT: Duration = Duration::from_secs(10);

/// Maximum number of HTTP headers parsed from a metadata request.
const MAX_HEADERS: usize = 32;

/// Serves a single HTTP request on `stream` and closes the connection.
pub(crate) async fn answer(mut stream: TcpStream, endpoint: &Endpoint) {
    let Ok(request) = timeout(REQUEST_LIMIT, read_request(&mut stream)).await else {
        log::debug!("metadata request read timed out");
        return;
    };
    let response = match request {
        Ok(Some((path, body))) => respond(endpoint, &path, &body),
        Ok(None) => status(400, "Bad Request"),
        Err(error) => {
            log::debug!("cannot read metadata request: {error}");
            return;
        }
    };
    match timeout(REQUEST_LIMIT, stream.write_all(response)).await {
        Ok(BufResult(Ok(()), _)) => {}
        Ok(BufResult(Err(error), _)) => log::debug!("cannot write metadata response: {error}"),
        Err(_) => log::debug!("metadata response write timed out"),
    }
}

/// Builds the HTTP response for `POST <path>` with `body`.
fn respond(endpoint: &Endpoint, path: &str, body: &[u8]) -> Vec<u8> {
    if path.strip_prefix('/') != Some(endpoint.uuid.as_str()) {
        return status(404, "Not Found");
    }
    let request = std::str::from_utf8(body).ok().and_then(Request::read);
    let Some(request) = request.filter(|request| request.kind == Kind::Get) else {
        return status(400, "Bad Request");
    };
    let Ok(message_id) = random::uuid() else {
        return status(500, "Internal Server Error");
    };
    log::debug!("answered WS-Discovery metadata request");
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

/// Reads an HTTP `POST` request with an explicit `Content-Length` up to
/// [`MAX_REQUEST`], returning `Ok(None)` on malformed or unsupported requests.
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

/// Incremental HTTP request parse state.
#[derive(Debug, PartialEq, Eq)]
enum Parsed {
    Complete { path: String, body: Vec<u8> },
    Partial,
    Refused,
}

/// Parses the HTTP request at the start of `buffer`, rejecting non-`POST`
/// methods, `Transfer-Encoding`, missing or conflicting `Content-Length`
/// headers, and requests exceeding [`MAX_REQUEST`].
fn parse(buffer: &[u8]) -> Parsed {
    let mut headers = [httparse::EMPTY_HEADER; MAX_HEADERS];
    let mut request = httparse::Request::new(&mut headers);
    let start = match request.parse(buffer) {
        Ok(httparse::Status::Complete(start)) => start,
        Ok(httparse::Status::Partial) => return Parsed::Partial,
        Err(_) => return Parsed::Refused,
    };
    if request
        .headers
        .iter()
        .any(|header| header.name.eq_ignore_ascii_case("Transfer-Encoding"))
    {
        return Parsed::Refused;
    }
    let mut content_length: Option<usize> = None;
    for header in request
        .headers
        .iter()
        .filter(|header| header.name.eq_ignore_ascii_case("Content-Length"))
    {
        let Some(parsed) = std::str::from_utf8(header.value)
            .ok()
            .and_then(|value| value.trim().parse::<usize>().ok())
        else {
            return Parsed::Refused;
        };
        if content_length.is_some_and(|existing| existing != parsed) {
            return Parsed::Refused;
        }
        content_length = Some(parsed);
    }
    let end = content_length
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
    fn get_chunked_conflicting_length_and_lengthless_post_are_refused() {
        assert_eq!(parse(b"GET / HTTP/1.1\r\n\r\n"), Parsed::Refused);
        assert_eq!(parse(b"POST / HTTP/1.1\r\n\r\n"), Parsed::Refused);
        assert_eq!(
            parse(b"POST / HTTP/1.1\r\nTransfer-Encoding: chunked\r\nContent-Length: 0\r\n\r\n"),
            Parsed::Refused
        );
        assert_eq!(
            parse(b"POST / HTTP/1.1\r\nContent-Length: 2\r\nContent-Length: 3\r\n\r\nabc"),
            Parsed::Refused
        );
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
    fn request_to_another_path_or_malformed_slashes_is_not_found() {
        let uuid = endpoint().uuid;
        for path in [
            "/other".to_owned(),
            uuid.clone(),
            format!("///{uuid}"),
            format!("/{uuid}/extra"),
        ] {
            let response = respond(&endpoint(), &path, get().as_bytes());
            assert!(response.starts_with(b"HTTP/1.1 404"), "path={path:?}");
        }
    }

    #[test]
    fn request_other_than_get_is_refused() {
        let response = respond(&endpoint(), &format!("/{}", endpoint().uuid), b"<x/>");
        assert!(response.starts_with(b"HTTP/1.1 400"));
    }
}
