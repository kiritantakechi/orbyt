//! A subscription's GET: HTTP/1.1 over TCP, or over TLS for https, every
//! socket direct (proxy-engine D4), following redirects.
//!
//! One request at a time, with blocking sockets and their timeouts: the
//! command fetches a handful of subscriptions in a run, one after the other.

use std::{
    fmt,
    io::{self, Read, Write},
    net::{IpAddr, SocketAddr, TcpStream},
    path::Path,
    sync::Arc,
    time::Duration,
};

use rustls::{
    ClientConfig, ClientConnection, RootCertStore, StreamOwned,
    pki_types::{CertificateDer, ServerName, pem::PemObject as _},
};
use socket2::Type;

use crate::{dns, net};

/// The CA bundle OpenWrt's ca-bundle installs.
pub(crate) const CA_BUNDLE: &str = "/etc/ssl/certs/ca-certificates.crt";
/// How long a connection may take to open, and a read or write to finish.
const CONNECT_TIMEOUT: Duration = Duration::from_secs(10);
const IO_TIMEOUT: Duration = Duration::from_secs(30);
/// Redirects followed, at most.
const REDIRECTS: usize = 5;
/// A response's header, at most.
const HEADER: usize = 64 * 1024;
/// A response's body, at most: a subscription of thousands of nodes is a few
/// hundred KiB.
pub(crate) const BODY: usize = 8 * 1024 * 1024;
/// Headers parsed, at most.
const HEADERS: usize = 64;

/// An `http` or `https` URL, as a subscription's is written.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Url {
    tls: bool,
    host: String,
    port: u16,
    /// The path and query.
    target: String,
}

/// Why a URL is not one.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub(crate) enum UrlError {
    #[error("not an http or https URL")]
    Scheme,
    #[error("no host")]
    Host,
    #[error("a malformed port")]
    Port,
    #[error("a user and password in the URL; give them in its path or query")]
    Credentials,
    #[error("a blank, quote, backslash or control character; percent-encode it")]
    Character,
}

/// Why a fetch failed.
#[derive(Debug, thiserror::Error)]
pub(crate) enum FetchError {
    #[error(transparent)]
    Resolve(#[from] dns::ResolveError),
    #[error("cannot connect to {0}")]
    Connect(String, #[source] io::Error),
    #[error("{0}: TLS")]
    Tls(String, #[source] rustls::Error),
    #[error("{0}")]
    Io(String, #[source] io::Error),
    #[error("{0}: a malformed response")]
    Malformed(String),
    #[error("{0}: HTTP status {1}")]
    Status(String, u16),
    #[error("{0}: more than {REDIRECTS} redirects")]
    Redirects(String),
    #[error("{0}: a redirect to {1:?}")]
    Location(String, String, #[source] UrlError),
    #[error("{0}: a body over {BODY} bytes")]
    TooLong(String),
}

/// Why the CA bundle cannot be used.
#[derive(Debug, thiserror::Error)]
pub(crate) enum TrustError {
    #[error("cannot read the CA bundle {CA_BUNDLE}")]
    Bundle(#[source] rustls::pki_types::pem::Error),
    #[error("the CA bundle {CA_BUNDLE} holds no certificate")]
    Empty,
    #[error("TLS")]
    Tls(#[from] rustls::Error),
}

impl Url {
    /// `text` as a URL.
    ///
    /// # Errors
    ///
    /// When it is not an `http` or `https` URL with a host, or holds a user
    /// and password, or a character a URL percent-encodes.
    pub(crate) fn parse(text: &str) -> Result<Self, UrlError> {
        if text.chars().any(|character| {
            character.is_whitespace() || character.is_control() || "'\"\\".contains(character)
        }) {
            return Err(UrlError::Character);
        }
        let (scheme, rest) = text.split_once("://").ok_or(UrlError::Scheme)?;
        let tls = if scheme.eq_ignore_ascii_case("https") {
            true
        } else if scheme.eq_ignore_ascii_case("http") {
            false
        } else {
            return Err(UrlError::Scheme);
        };
        let rest = rest.split('#').next().unwrap_or_default();
        let end = rest.find(['/', '?']).unwrap_or(rest.len());
        let (authority, target) = rest.split_at(end);
        if authority.contains('@') {
            return Err(UrlError::Credentials);
        }
        let (host, port) = match authority.strip_prefix('[') {
            Some(bracketed) => {
                let (host, after) = bracketed.split_once(']').ok_or(UrlError::Host)?;
                host.parse::<std::net::Ipv6Addr>()
                    .map_err(|_| UrlError::Host)?;
                (host, after.strip_prefix(':'))
            }
            None => match authority.split_once(':') {
                Some((host, port)) => (host, Some(port)),
                None => (authority, None),
            },
        };
        if host.is_empty() {
            return Err(UrlError::Host);
        }
        let port = match port {
            Some(port) => port
                .parse()
                .ok()
                .filter(|&port| port != 0)
                .ok_or(UrlError::Port)?,
            None if tls => 443,
            None => 80,
        };
        let target = if target.starts_with('/') {
            target.to_owned()
        } else {
            format!("/{target}")
        };
        Ok(Self {
            tls,
            host: host.to_ascii_lowercase(),
            port,
            target,
        })
    }

    /// Where a redirect's `location` leads from this URL.
    fn join(&self, location: &str) -> Result<Self, UrlError> {
        if location.contains("://") {
            return Self::parse(location);
        }
        let scheme = if self.tls { "https" } else { "http" };
        if location.starts_with("//") {
            return Self::parse(&format!("{scheme}:{location}"));
        }
        let path = self.target.split('?').next().unwrap_or_default();
        let target = if location.starts_with('/') {
            location.to_owned()
        } else {
            let directory = path.rsplit_once('/').map_or("", |(directory, _)| directory);
            format!("{directory}/{location}")
        };
        Self::parse(&format!("{scheme}://{}{target}", self.authority()))
    }

    /// The host, and the port unless it is the scheme's: the Host header.
    fn authority(&self) -> String {
        let host = if self.host.contains(':') {
            format!("[{}]", self.host)
        } else {
            self.host.clone()
        };
        let default = if self.tls { 443 } else { 80 };
        if self.port == default {
            host
        } else {
            format!("{host}:{}", self.port)
        }
    }
}

/// The URL with its path and query left out: they may hold a token.
impl fmt::Display for Url {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        let scheme = if self.tls { "https" } else { "http" };
        write!(formatter, "{scheme}://{}/…", self.authority())
    }
}

/// What fetches: the trusted CAs and the resolvers.
#[derive(Debug)]
pub(crate) struct Client {
    tls: Arc<ClientConfig>,
    resolvers: Vec<SocketAddr>,
}

impl Client {
    /// A client trusting the CAs of the bundle at `bundle`, resolving with
    /// `resolvers`.
    ///
    /// # Errors
    ///
    /// When the bundle cannot be read or holds no certificate.
    pub(crate) fn new(bundle: &Path, resolvers: Vec<SocketAddr>) -> Result<Self, TrustError> {
        let certificates = CertificateDer::pem_file_iter(bundle)
            .map_err(TrustError::Bundle)?
            .filter_map(Result::ok);
        let mut roots = RootCertStore::empty();
        let (added, _) = roots.add_parsable_certificates(certificates);
        if added == 0 {
            return Err(TrustError::Empty);
        }
        #[expect(
            deprecated,
            reason = "ring has no post-quantum key exchange, and aws-lc-rs, which has, builds C \
                      with cmake for every target (proxy-engine D4)"
        )]
        let provider = rustls::crypto::ring::default_provider();
        let tls = ClientConfig::builder_with_provider(Arc::new(provider))
            .with_safe_default_protocol_versions()?
            .with_root_certificates(roots)
            .with_no_client_auth();
        Ok(Self {
            tls: Arc::new(tls),
            resolvers,
        })
    }

    /// The body `url` answers a GET with, following redirects.
    ///
    /// # Errors
    ///
    /// When no address is found, no connection opens, TLS fails, the answer
    /// is malformed, too long or not 200 after the redirects.
    pub(crate) fn get(&self, url: &Url, user_agent: &str) -> Result<Vec<u8>, FetchError> {
        let mut url = url.clone();
        for _ in 0..=REDIRECTS {
            match self.exchange(&url, user_agent)? {
                Answer::Body(body) => return Ok(body),
                Answer::Redirect(location) => {
                    url = url
                        .join(&location)
                        .map_err(|error| FetchError::Location(url.to_string(), location, error))?;
                }
            }
        }
        Err(FetchError::Redirects(url.to_string()))
    }

    /// One request and its answer.
    fn exchange(&self, url: &Url, user_agent: &str) -> Result<Answer, FetchError> {
        let stream = self.connect(url)?;
        let request = format!(
            "GET {} HTTP/1.1\r\nHost: {}\r\nUser-Agent: {user_agent}\r\nAccept: */*\r\nConnection: close\r\n\r\n",
            url.target,
            url.authority(),
        );
        if url.tls {
            let name = ServerName::try_from(url.host.clone())
                .map_err(|_| FetchError::Malformed(url.to_string()))?;
            let connection = ClientConnection::new(Arc::clone(&self.tls), name)
                .map_err(|error| FetchError::Tls(url.to_string(), error))?;
            exchange(&mut StreamOwned::new(connection, stream), &request, url)
        } else {
            exchange(&mut { stream }, &request, url)
        }
    }

    /// A connection to the first of the host's addresses that takes one.
    fn connect(&self, url: &Url) -> Result<TcpStream, FetchError> {
        let addresses = dns::resolve(&url.host, &self.resolvers)?;
        let mut last = io::Error::from(io::ErrorKind::NotFound);
        for address in addresses {
            let address = SocketAddr::new(address, url.port);
            let opened = net::marked(&address, Type::STREAM, IO_TIMEOUT).and_then(|socket| {
                socket
                    .connect_timeout(&address.into(), CONNECT_TIMEOUT)
                    .map(|()| socket)
            });
            match opened {
                Ok(socket) => return Ok(socket.into()),
                Err(error) => {
                    log::debug!("{}: {error}", display(address.ip(), url.port));
                    last = error;
                }
            }
        }
        Err(FetchError::Connect(url.to_string(), last))
    }
}

/// An address and port as a URL writes them.
fn display(address: IpAddr, port: u16) -> String {
    SocketAddr::new(address, port).to_string()
}

/// What a request was answered with.
#[derive(Debug)]
enum Answer {
    Body(Vec<u8>),
    Redirect(String),
}

/// Sends `request` on `stream`, and reads the answer.
fn exchange<S: Read + Write>(
    stream: &mut S,
    request: &str,
    url: &Url,
) -> Result<Answer, FetchError> {
    let io_error = |error| FetchError::Io(url.to_string(), error);
    stream
        .write_all(request.as_bytes())
        .and_then(|()| stream.flush())
        .map_err(io_error)?;
    let mut buffer = Vec::new();
    let (status, framing, location, start) = loop {
        let mut headers = [httparse::EMPTY_HEADER; HEADERS];
        let mut response = httparse::Response::new(&mut headers);
        match response.parse(&buffer) {
            Ok(httparse::Status::Complete(length)) => {
                let header = |name: &str| {
                    response
                        .headers
                        .iter()
                        .find(|header| header.name.eq_ignore_ascii_case(name))
                        .and_then(|header| std::str::from_utf8(header.value).ok())
                        .map(str::trim)
                };
                let framing = if header("transfer-encoding")
                    .is_some_and(|value| value.eq_ignore_ascii_case("chunked"))
                {
                    Framing::Chunked
                } else if let Some(length) = header("content-length") {
                    Framing::Length(
                        length
                            .parse()
                            .map_err(|_| FetchError::Malformed(url.to_string()))?,
                    )
                } else {
                    Framing::Close
                };
                let location = header("location").map(str::to_owned);
                break (response.code.unwrap_or_default(), framing, location, length);
            }
            Ok(httparse::Status::Partial) if buffer.len() < HEADER => {
                if read_more(stream, &mut buffer).map_err(io_error)? == 0 {
                    return Err(FetchError::Malformed(url.to_string()));
                }
            }
            Ok(httparse::Status::Partial) | Err(_) => {
                return Err(FetchError::Malformed(url.to_string()));
            }
        }
    };
    if (300..400).contains(&status) && status != 304 {
        return location
            .map(Answer::Redirect)
            .ok_or_else(|| FetchError::Malformed(url.to_string()));
    }
    if status != 200 {
        return Err(FetchError::Status(url.to_string(), status));
    }
    let body = buffer.split_off(start);
    read_body(stream, body, framing, url).map(Answer::Body)
}

/// How a body ends. Closed: HTTP/1.1's three ways.
#[derive(Debug, Clone, Copy)]
enum Framing {
    Chunked,
    Length(usize),
    Close,
}

/// The body, `read` of it already in hand.
fn read_body<S: Read>(
    stream: &mut S,
    mut read: Vec<u8>,
    framing: Framing,
    url: &Url,
) -> Result<Vec<u8>, FetchError> {
    let io_error = |error| FetchError::Io(url.to_string(), error);
    let too_long = || FetchError::TooLong(url.to_string());
    match framing {
        Framing::Length(length) => {
            if length > BODY {
                return Err(too_long());
            }
            while read.len() < length {
                if read_more(stream, &mut read).map_err(io_error)? == 0 {
                    return Err(FetchError::Malformed(url.to_string()));
                }
            }
            read.truncate(length);
            Ok(read)
        }
        Framing::Close => {
            while read_more(stream, &mut read).map_err(io_error)? > 0 {
                if read.len() > BODY {
                    return Err(too_long());
                }
            }
            Ok(read)
        }
        Framing::Chunked => {
            let mut body = Vec::new();
            let mut at = 0;
            loop {
                match read.get(at..).map(httparse::parse_chunk_size) {
                    Some(Ok(httparse::Status::Complete((header, 0)))) => {
                        let _ = header;
                        return Ok(body);
                    }
                    Some(Ok(httparse::Status::Complete((header, size)))) => {
                        let size = usize::try_from(size).map_err(|_| too_long())?;
                        if body.len() + size > BODY {
                            return Err(too_long());
                        }
                        // The chunk's data and its CRLF.
                        let end = at + header + size + 2;
                        while read.len() < end {
                            if read_more(stream, &mut read).map_err(io_error)? == 0 {
                                return Err(FetchError::Malformed(url.to_string()));
                            }
                        }
                        body.extend(read.get(at + header..end - 2).unwrap_or_default());
                        at = end;
                    }
                    Some(Ok(httparse::Status::Partial)) => {
                        if read_more(stream, &mut read).map_err(io_error)? == 0 {
                            return Err(FetchError::Malformed(url.to_string()));
                        }
                    }
                    Some(Err(_)) | None => return Err(FetchError::Malformed(url.to_string())),
                }
            }
        }
    }
}

/// Reads what `stream` has into `buffer`; 0 at its end. A TLS peer that
/// closes without a `close_notify` ends it too: the framing says whether the
/// body is whole.
fn read_more<S: Read>(stream: &mut S, buffer: &mut Vec<u8>) -> io::Result<usize> {
    let mut chunk = [0; 16 * 1024];
    match stream.read(&mut chunk) {
        Ok(read) => {
            buffer.extend(chunk.get(..read).unwrap_or_default());
            Ok(read)
        }
        Err(error) if error.kind() == io::ErrorKind::UnexpectedEof => Ok(0),
        Err(error) => Err(error),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn urls_parse() {
        let url = Url::parse("https://Sub.Example.net/api/v1/client/subscribe?token=abc").unwrap();
        assert_eq!(
            url,
            Url {
                tls: true,
                host: "sub.example.net".to_owned(),
                port: 443,
                target: "/api/v1/client/subscribe?token=abc".to_owned(),
            }
        );
        let url = Url::parse("http://[2001:db8::50]:8080?x=1#y").unwrap();
        assert_eq!(
            (url.host.as_str(), url.port, url.target.as_str()),
            ("2001:db8::50", 8080, "/?x=1")
        );
        assert_eq!(url.authority(), "[2001:db8::50]:8080");
    }

    #[test]
    fn display_leaves_the_token_out() {
        let url = Url::parse("https://sub.example.net/s?token=secret").unwrap();
        assert_eq!(url.to_string(), "https://sub.example.net/…");
    }

    #[test]
    fn malformed_urls_are_refused() {
        let cases = [
            ("ftp://example.net/", UrlError::Scheme),
            ("example.net", UrlError::Scheme),
            ("https:///x", UrlError::Host),
            ("https://example.net:0/", UrlError::Port),
            ("https://example.net:99999/", UrlError::Port),
            ("https://user:pw@example.net/", UrlError::Credentials),
            ("https://example.net/a b", UrlError::Character),
            ("https://[nope]/", UrlError::Host),
        ];
        for (text, error) in cases {
            assert_eq!(Url::parse(text), Err(error), "{text:?}");
        }
    }

    #[test]
    fn redirects_join() {
        let url = Url::parse("https://a.example/x/y?z").unwrap();
        assert_eq!(url.join("/b").unwrap().target, "/b");
        assert_eq!(url.join("c?d").unwrap().target, "/x/c?d");
        assert_eq!(url.join("//b.example/e").unwrap().host, "b.example");
        assert_eq!(
            url.join("http://c.example:81/").unwrap().authority(),
            "c.example:81"
        );
    }

    /// A stream that answers with `answer` and keeps what is written.
    struct Fake {
        answer: io::Cursor<Vec<u8>>,
        written: Vec<u8>,
    }

    impl Read for Fake {
        fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
            // A byte at a time: every read boundary is tried.
            self.answer.read(buffer.get_mut(..1).unwrap_or_default())
        }
    }

    impl Write for Fake {
        fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
            self.written.write(buffer)
        }

        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    fn answer(text: &str) -> Result<Answer, FetchError> {
        let mut fake = Fake {
            answer: io::Cursor::new(text.as_bytes().to_vec()),
            written: Vec::new(),
        };
        let url = Url::parse("http://sub.example/s").unwrap();
        exchange(&mut fake, "GET / HTTP/1.1\r\n\r\n", &url)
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
            Err(FetchError::Status(_, 403))
        ));
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nshort"),
            Err(FetchError::Malformed(_))
        ));
        assert!(matches!(
            answer("garbage\r\n\r\n"),
            Err(FetchError::Malformed(_))
        ));
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nContent-Length: 99999999999\r\n\r\n"),
            Err(FetchError::TooLong(_))
        ));
    }
}
