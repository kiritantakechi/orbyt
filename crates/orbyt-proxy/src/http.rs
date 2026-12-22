//! A subscription's GET: HTTP/1.1 over TCP, or over TLS for https, every
//! socket direct (proxy-engine D4), following redirects.
//!
//! One request at a time, with blocking sockets and their timeouts: the
//! command fetches a handful of subscriptions in a run, one after the other.

use std::{
    fmt,
    io::{self, Read, Write},
    net::{Ipv6Addr, SocketAddr, TcpStream},
    path::Path,
    sync::Arc,
    time::Duration,
};

use rustls::{
    ClientConfig, ClientConnection, RootCertStore, StreamOwned,
    pki_types::{CertificateDer, ServerName, pem::PemObject as _},
};
use socket2::Type;

use crate::{dns, net, text, word::Word};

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
    scheme: Scheme,
    host: String,
    port: u16,
    /// The path and query.
    target: String,
}

/// How a URL is fetched. Closed: the two schemes a subscription has.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Scheme {
    Http,
    Https,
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

/// A fetch that failed.
#[derive(Debug, thiserror::Error)]
#[error("cannot fetch {url}")]
pub(crate) struct FetchError {
    /// The URL that failed, after the redirects before it, as it displays.
    url: String,
    #[source]
    problem: Problem,
}

/// Why a fetch failed.
#[derive(Debug, thiserror::Error)]
enum Problem {
    #[error(transparent)]
    Resolve(#[from] dns::ResolveError),
    #[error("cannot connect")]
    Connect(#[source] io::Error),
    #[error("TLS")]
    Tls(#[from] rustls::Error),
    #[error("the connection failed")]
    Io(#[from] io::Error),
    #[error("a malformed response")]
    Malformed,
    #[error("HTTP status {0}")]
    Status(u16),
    #[error("more than {REDIRECTS} redirects")]
    Redirects,
    #[error("a redirect to {0:?}")]
    Location(String, #[source] UrlError),
    #[error("a body over {BODY} bytes")]
    TooLong,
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
        if text.contains(char::is_whitespace) || text.contains(text::breaks_quotes) {
            return Err(UrlError::Character);
        }
        let (scheme, rest) = text.split_once("://").ok_or(UrlError::Scheme)?;
        let scheme = Scheme::from_word(&scheme.to_ascii_lowercase()).ok_or(UrlError::Scheme)?;
        let rest = rest.split('#').next().unwrap_or_default();
        let end = rest.find(['/', '?']).unwrap_or(rest.len());
        let (authority, target) = rest.split_at(end);
        if authority.contains('@') {
            return Err(UrlError::Credentials);
        }
        let (host, port) = match authority.strip_prefix('[') {
            Some(bracketed) => {
                let (host, after) = bracketed.split_once(']').ok_or(UrlError::Host)?;
                host.parse::<Ipv6Addr>().map_err(|_| UrlError::Host)?;
                (host, after.strip_prefix(':'))
            }
            None => authority
                .split_once(':')
                .map_or((authority, None), |(host, port)| (host, Some(port))),
        };
        if host.is_empty() {
            return Err(UrlError::Host);
        }
        let port = match port {
            Some(port) => text::parse_port(port).ok_or(UrlError::Port)?,
            None => scheme.port(),
        };
        let target = if target.starts_with('/') {
            target.to_owned()
        } else {
            format!("/{target}")
        };
        Ok(Self {
            scheme,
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
        let scheme = self.scheme.as_str();
        if location.starts_with("//") {
            return Self::parse(&format!("{scheme}:{location}"));
        }
        // From the root, or from the directory of this URL's path.
        let directory = if location.starts_with('/') {
            ""
        } else {
            let path = self.target.split('?').next().unwrap_or_default();
            path.rfind('/')
                .and_then(|slash| path.get(..=slash))
                .unwrap_or("/")
        };
        let authority = self.authority();
        Self::parse(&format!("{scheme}://{authority}{directory}{location}"))
    }

    /// The host, and the port unless it is the scheme's: the Host header.
    fn authority(&self) -> String {
        let host = if self.host.contains(':') {
            format!("[{}]", self.host)
        } else {
            self.host.clone()
        };
        if self.port == self.scheme.port() {
            host
        } else {
            format!("{host}:{}", self.port)
        }
    }
}

/// The URL with its path and query left out: they may hold a token.
impl fmt::Display for Url {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            formatter,
            "{}://{}/…",
            self.scheme.as_str(),
            self.authority()
        )
    }
}

impl Scheme {
    /// The port of a URL that gives none.
    const fn port(self) -> u16 {
        match self {
            Self::Http => 80,
            Self::Https => 443,
        }
    }
}

impl Word for Scheme {
    const ALL: &'static [Self] = &[Self::Http, Self::Https];

    fn as_str(self) -> &'static str {
        match self {
            Self::Http => "http",
            Self::Https => "https",
        }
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
        let failed = |url: &Url, problem| FetchError {
            url: url.to_string(),
            problem,
        };
        for _ in 0..=REDIRECTS {
            let answer = self
                .request(&url, user_agent)
                .map_err(|problem| failed(&url, problem))?;
            url = match answer {
                Answer::Body(body) => return Ok(body),
                Answer::Redirect(location) => url
                    .join(&location)
                    .map_err(|error| failed(&url, Problem::Location(location, error)))?,
            };
        }
        Err(failed(&url, Problem::Redirects))
    }

    /// One request and its answer.
    fn request(&self, url: &Url, user_agent: &str) -> Result<Answer, Problem> {
        let mut stream = self.connect(url)?;
        let request = format!(
            "GET {} HTTP/1.1\r\nHost: {}\r\nUser-Agent: {user_agent}\r\nAccept: */*\r\nConnection: close\r\n\r\n",
            url.target,
            url.authority(),
        );
        match url.scheme {
            Scheme::Http => exchange(&mut stream, &request),
            Scheme::Https => {
                let name = ServerName::try_from(url.host.clone())
                    .map_err(|error| Problem::Connect(io::Error::other(error)))?;
                let connection = ClientConnection::new(Arc::clone(&self.tls), name)?;
                exchange(&mut StreamOwned::new(connection, stream), &request)
            }
        }
    }

    /// A connection to the first of the host's addresses that takes one.
    fn connect(&self, url: &Url) -> Result<TcpStream, Problem> {
        let mut last = io::Error::from(io::ErrorKind::NotFound);
        for address in dns::resolve(&url.host, &self.resolvers)? {
            let address = SocketAddr::new(address, url.port);
            let opened = net::marked(&address, Type::STREAM, IO_TIMEOUT).and_then(|socket| {
                socket
                    .connect_timeout(&address.into(), CONNECT_TIMEOUT)
                    .map(|()| socket)
            });
            match opened {
                Ok(socket) => return Ok(socket.into()),
                Err(error) => {
                    log::debug!("{address}: {error}");
                    last = error;
                }
            }
        }
        Err(Problem::Connect(last))
    }
}

/// What a request was answered with.
#[derive(Debug)]
enum Answer {
    Body(Vec<u8>),
    Redirect(String),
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
fn exchange<S: Read + Write>(stream: &mut S, request: &str) -> Result<Answer, Problem> {
    stream.write_all(request.as_bytes())?;
    stream.flush()?;
    let mut buffer = Vec::new();
    let head = read_head(stream, &mut buffer)?;
    match head.status {
        200 => {
            let body = buffer.split_off(head.length);
            read_body(stream, body, head.framing).map(Answer::Body)
        }
        304 => Err(Problem::Status(304)),
        300..400 => head
            .location
            .map(Answer::Redirect)
            .ok_or(Problem::Malformed),
        status => Err(Problem::Status(status)),
    }
}

/// The response's header, read into `buffer` with what comes after it.
fn read_head<S: Read>(stream: &mut S, buffer: &mut Vec<u8>) -> Result<Head, Problem> {
    loop {
        if let Some(head) = parse_head(buffer)? {
            return Ok(head);
        }
        if buffer.len() >= HEADER {
            return Err(Problem::Malformed);
        }
        read_on(stream, buffer)?;
    }
}

/// The header `buffer` starts with; `None` while it is not whole.
fn parse_head(buffer: &[u8]) -> Result<Option<Head>, Problem> {
    let mut headers = [httparse::EMPTY_HEADER; HEADERS];
    let mut response = httparse::Response::new(&mut headers);
    let length = match response.parse(buffer) {
        Ok(httparse::Status::Complete(length)) => length,
        Ok(httparse::Status::Partial) => return Ok(None),
        Err(_) => return Err(Problem::Malformed),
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
        Some(length) => Framing::Length(length.parse().map_err(|_| Problem::Malformed)?),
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
) -> Result<Vec<u8>, Problem> {
    match framing {
        Framing::Chunked => read_chunks(stream, read),
        Framing::Length(length) => {
            if length > BODY {
                return Err(Problem::TooLong);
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
                    return Err(Problem::TooLong);
                }
            }
            Ok(read)
        }
    }
}

/// The body of chunks, `read` of them already in hand.
fn read_chunks<S: Read>(stream: &mut S, mut read: Vec<u8>) -> Result<Vec<u8>, Problem> {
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
            Err(_) => return Err(Problem::Malformed),
        };
        if size == 0 {
            return Ok(body);
        }
        let size = usize::try_from(size).map_err(|_| Problem::TooLong)?;
        if body.len().saturating_add(size) > BODY {
            return Err(Problem::TooLong);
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
fn read_on<S: Read>(stream: &mut S, buffer: &mut Vec<u8>) -> Result<(), Problem> {
    match read_more(stream, buffer)? {
        0 => Err(Problem::Malformed),
        _ => Ok(()),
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
                scheme: Scheme::Https,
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
            ("https://example.net:+443/", UrlError::Port),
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

    fn answer(text: &str) -> Result<Answer, Problem> {
        let mut fake = Fake {
            answer: io::Cursor::new(text.as_bytes().to_vec()),
            written: Vec::new(),
        };
        exchange(&mut fake, "GET / HTTP/1.1\r\n\r\n")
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
            Err(Problem::Status(403))
        ));
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nshort"),
            Err(Problem::Malformed)
        ));
        assert!(matches!(
            answer("HTTP/1.1 304 Not Modified\r\nLocation: /next\r\n\r\n"),
            Err(Problem::Status(304))
        ));
        assert!(matches!(
            answer("HTTP/1.1 302 Found\r\nContent-Length: 0\r\n\r\n"),
            Err(Problem::Malformed)
        ));
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n9\r\nshort"),
            Err(Problem::Malformed)
        ));
        assert!(matches!(answer("garbage\r\n\r\n"), Err(Problem::Malformed)));
        assert!(matches!(
            answer("HTTP/1.1 200 OK\r\nContent-Length: 99999999999\r\n\r\n"),
            Err(Problem::TooLong)
        ));
    }
}
