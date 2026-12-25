//! Files written whole or not at all, readable by root alone: a temporary
//! file beside the target, renamed over it. Writes do not wait for one
//! another, as cron's update and a service's render may come together
//! (failure-paths D7): each has a temporary file of its own, and the one
//! renamed last stands.

use std::{
    fs::{self, DirBuilder, OpenOptions},
    io::{self, Write as _},
    os::unix::fs::{DirBuilderExt as _, OpenOptionsExt as _},
    path::{Path, PathBuf},
    process,
    sync::atomic::{AtomicU32, Ordering},
};

/// Writes `contents` to `path` unless it holds them already, and says
/// whether it wrote. The directory is made, root's alone, when it is
/// missing.
///
/// # Errors
///
/// When the directory or the file cannot be written.
pub(crate) fn write_if_changed(path: &Path, contents: &[u8]) -> io::Result<bool> {
    write_checked(path, contents, |_| Ok(()))
}

/// Writes `contents` to `path` as [`write_if_changed`] does, once `check`
/// has passed the new file, in its temporary place beside `path`.
///
/// No lock is held meanwhile: a check that runs the backend's init script
/// waits for procd's lock on the service, which a reload holds while it
/// renders.
///
/// # Errors
///
/// When the directory or the file cannot be written, or `check` fails.
pub(crate) fn write_checked(
    path: &Path,
    contents: &[u8],
    check: impl FnOnce(&Path) -> io::Result<()>,
) -> io::Result<bool> {
    let directory = path
        .parent()
        .filter(|directory| !directory.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let name = path
        .file_name()
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "a path with no file name"))?;
    let prefix = format!(".{}.new.", name.to_string_lossy());
    DirBuilder::new()
        .recursive(true)
        .mode(0o700)
        .create(directory)?;
    remove_abandoned(directory, &prefix)?;
    if fs::read(path).is_ok_and(|current| current == contents) {
        return Ok(false);
    }
    let temporary = Temporary::new(directory, &prefix);
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&temporary.0)?;
    file.write_all(contents)?;
    file.sync_all()?;
    check(&temporary.0)?;
    fs::rename(&temporary.0, path)?;
    Ok(true)
}

/// The path of a write's temporary file, which goes with this unless it has
/// been renamed.
#[derive(Debug)]
struct Temporary(PathBuf);

impl Temporary {
    /// A path in `directory` that no other write has: `prefix`, then the
    /// process's ID and the number of its write.
    fn new(directory: &Path, prefix: &str) -> Self {
        static WRITES: AtomicU32 = AtomicU32::new(0);
        let write = WRITES.fetch_add(1, Ordering::Relaxed);
        Self(directory.join(format!("{prefix}{}.{write}", process::id())))
    }
}

impl Drop for Temporary {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

/// Removes the temporary files that start with `prefix` in `directory` and
/// whose process is gone, killed before it could: they hold credentials.
fn remove_abandoned(directory: &Path, prefix: &str) -> io::Result<()> {
    for entry in fs::read_dir(directory)? {
        let entry = entry?;
        let is_abandoned = entry
            .file_name()
            .to_str()
            .and_then(|name| name.strip_prefix(prefix)?.split_once('.'))
            .and_then(|(process, _)| process.parse::<u32>().ok())
            .is_some_and(|process| !Path::new("/proc").join(process.to_string()).exists());
        if is_abandoned {
            let _ = fs::remove_file(entry.path());
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use std::os::unix::fs::PermissionsExt as _;

    use super::*;
    use crate::testing::Scratch;

    #[test]
    fn file_is_written_once_and_root_s_alone() {
        let directory = Scratch::new("output");
        let path = directory.join("sub/config.dae");
        assert!(write_if_changed(&path, b"one").unwrap());
        assert!(!write_if_changed(&path, b"one").unwrap());
        assert!(write_if_changed(&path, b"two").unwrap());
        assert_eq!(fs::read(&path).unwrap(), b"two");
        assert_eq!(
            fs::metadata(&path).unwrap().permissions().mode() & 0o777,
            0o600
        );
        assert_eq!(fs::read_dir(path.parent().unwrap()).unwrap().count(), 1);
    }

    #[test]
    fn a_write_goes_on_during_the_check_of_another() {
        let directory = Scratch::new("together");
        let path = directory.join("config.dae");
        let written = write_checked(&path, b"first", |first| {
            assert!(write_checked(&path, b"second", |_| Ok(())).unwrap());
            assert_eq!(fs::read(&path).unwrap(), b"second");
            assert_eq!(fs::read(first).unwrap(), b"first");
            Ok(())
        });
        assert!(written.unwrap());
        assert_eq!(fs::read(&path).unwrap(), b"first");
        assert_eq!(fs::read_dir(&*directory).unwrap().count(), 1);
    }

    #[test]
    fn what_a_killed_run_left_goes_at_the_next() {
        let directory = Scratch::new("killed");
        let path = directory.join("config.dae");
        assert!(write_if_changed(&path, b"same").unwrap());
        // Linux gives no process an ID this high.
        let abandoned = directory.join(format!(".config.dae.new.{}.0", u32::MAX));
        let anothers = directory.join(format!(".config.dae.new.{}.x", process::id()));
        for file in [&abandoned, &anothers] {
            fs::write(file, b"credentials").unwrap();
        }
        assert!(!write_if_changed(&path, b"same").unwrap());
        assert!(!abandoned.exists());
        assert!(anothers.exists());
    }

    #[test]
    fn failed_check_writes_nothing() {
        let directory = Scratch::new("checked");
        let path = directory.join("config.dae");
        let refused = write_checked(&path, b"bad", |_| Err(io::Error::other("refused")));
        assert!(refused.is_err());
        assert!(!path.exists());
        assert_eq!(fs::read_dir(&*directory).unwrap().count(), 0);
        assert!(
            write_checked(&path, b"good", |new| {
                assert_eq!(fs::read(new).unwrap(), b"good");
                Ok(())
            })
            .unwrap()
        );
    }
}
