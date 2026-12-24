//! A subscription's GET: HTTP/1.1 over TCP, or over TLS for https, every
//! socket direct (proxy-engine D4), following redirects.
//!
//! One request at a time, with blocking sockets: the command fetches a
//! handful of subscriptions in a run, one after the other. Each has one
//! deadline, from its first lookup to its last byte, however slowly a server
//! answers.

mod response;
mod url;

use std::{io, net::SocketAddr, path::Path, sync::Arc, time::Duration};

use rustls::{
    ClientConfig, ClientConnection, RootCertStore, StreamOwned,
    pki_types::{CertificateDer, ServerName, pem::PemObject as _},
};
use socket2::Type;

pub(crate) use self::url::{Url, UrlError};
use self::{
    response::{Answer, AnswerError, exchange},
    url::Scheme,
};
use crate::{
    dns,
    net::{Deadline, Direct},
};

/// The CA bundle OpenWrt's ca-bundle installs.
pub(crate) const CA_BUNDLE: &str = "/etc/ssl/certs/ca-certificates.crt";
/// How long a fetch may take, its redirects included.
const FETCH_TIMEOUT: Duration = Duration::from_secs(60);
/// How long the connection to one of a host's addresses may take to open,
/// before the next is tried.
const CONNECT_TIMEOUT: Duration = Duration::from_secs(10);
/// Redirects followed, at most.
const REDIRECTS: usize = 5;

/// What fetches: the trusted CAs and the resolvers.
#[derive(Debug)]
pub(crate) struct Client {
    tls: Arc<ClientConfig>,
    resolvers: Vec<SocketAddr>,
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
    #[error(transparent)]
    Answer(#[from] AnswerError),
    #[error("more than {REDIRECTS} redirects")]
    Redirects,
    #[error("a redirect that cannot be followed")]
    Location(#[source] UrlError),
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
    /// is malformed, too long or not 200 after the redirects, or all of it
    /// takes longer than a fetch may.
    pub(crate) fn get(&self, url: &Url, user_agent: &str) -> Result<Vec<u8>, FetchError> {
        let deadline = Deadline::after(FETCH_TIMEOUT);
        let mut url = url.clone();
        let failed = |url: &Url, problem| FetchError {
            url: url.to_string(),
            problem,
        };
        for _ in 0..=REDIRECTS {
            let answer = self
                .request(&url, user_agent, deadline)
                .map_err(|problem| failed(&url, problem))?;
            url = match answer {
                Answer::Body(body) => return Ok(body),
                Answer::Redirect(location) => url
                    .join(&location)
                    .map_err(|error| failed(&url, Problem::Location(error)))?,
            };
        }
        Err(failed(&url, Problem::Redirects))
    }

    /// One request and its answer.
    fn request(&self, url: &Url, user_agent: &str, deadline: Deadline) -> Result<Answer, Problem> {
        let mut stream = self.connect(url, deadline)?;
        let request = format!(
            "GET {} HTTP/1.1\r\nHost: {}\r\nUser-Agent: {user_agent}\r\nAccept: */*\r\nConnection: close\r\n\r\n",
            url.target,
            url.authority(),
        );
        match url.scheme {
            Scheme::Http => Ok(exchange(&mut stream, &request)?),
            Scheme::Https => {
                let name = ServerName::try_from(url.host.clone())
                    .map_err(|error| Problem::Connect(io::Error::other(error)))?;
                let connection = ClientConnection::new(Arc::clone(&self.tls), name)?;
                let mut stream = StreamOwned::new(connection, stream);
                Ok(exchange(&mut stream, &request)?)
            }
        }
    }

    /// A connection to the first of the host's addresses that takes one.
    fn connect(&self, url: &Url, deadline: Deadline) -> Result<Direct, Problem> {
        let mut last = io::Error::from(io::ErrorKind::NotFound);
        for address in dns::resolve(&url.host, &self.resolvers, deadline)? {
            let address = SocketAddr::new(address, url.port);
            match Direct::connect(address, Type::STREAM, deadline.within(CONNECT_TIMEOUT)) {
                Ok(mut stream) => {
                    stream.set_deadline(deadline);
                    return Ok(stream);
                }
                Err(error) => {
                    log::debug!("{address}: {error}");
                    last = error;
                }
            }
        }
        Err(Problem::Connect(last))
    }
}
