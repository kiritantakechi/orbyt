//! Atomic root-only (`0o600` in `0o700`) file replacement via sibling temporary
//! files and `rename(2)`.
//!
//! Concurrent writers (`cron` updates and service reloads) allocate distinct
//! PID-and-nonce temporary filenames without holding a file lock across the
//! backend's configuration check, so neither deadlocks on `procd`'s service lock.

use std::{
    fs::{self, DirBuilder, File, OpenOptions},
    io::{self, Write as _},
    os::unix::fs::{DirBuilderExt as _, OpenOptionsExt as _},
    path::{Path, PathBuf},
    process,
};

use orbyt_daemon::Random;

/// Atomically writes `contents` to `path` (`0o600`) if the existing file
/// differs or is absent, creating parent directories (`0o700`) as needed.
///
/// # Errors
///
/// Returns an [`io::Error`] if directory creation, file writing, `fsync`, or
/// rename fails.
pub(crate) fn write_if_changed(path: &Path, contents: &[u8]) -> io::Result<bool> {
    write_checked(path, contents, |_| Ok(()))
}

/// Atomically writes `contents` to `path` like [`write_if_changed`], validating
/// the staged temporary file with `check` prior to `rename(2)`.
///
/// # Errors
///
/// Returns an [`io::Error`] if writing fails or `check` rejects the staged file.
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
    let temporary = Temporary::new(directory, &prefix)?;
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&temporary.0)?;
    file.write_all(contents)?;
    file.sync_all()?;
    drop(file);
    check(&temporary.0)?;
    fs::rename(&temporary.0, path)?;
    File::open(directory)?.sync_all()?;
    Ok(true)
}

/// The path of a write's temporary file, which goes with this unless it has
/// been renamed.
#[derive(Debug)]
struct Temporary(PathBuf);

impl Temporary {
    /// A path in `directory` that no other write has: `prefix`, then the
    /// process's ID and a 64-bit random hexadecimal nonce.
    fn new(directory: &Path, prefix: &str) -> io::Result<Self> {
        let nonce = u64::from_be_bytes(Random::bytes::<8>()?);
        Ok(Self(directory.join(format!(
            "{prefix}{}.{nonce:016x}.tmp",
            process::id()
        ))))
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

    #[test]
    fn same_pid_leftovers_do_not_collide_with_fresh_writes() {
        let directory = Scratch::new("same-pid");
        fs::create_dir_all(&*directory).unwrap();
        let path = directory.join("config.dae");
        let pid = process::id();
        let legacy = directory.join(format!(".config.dae.new.{pid}.0"));
        let nonced = directory.join(format!(".config.dae.new.{pid}.0000000000000000.tmp"));
        fs::write(&legacy, b"stale").unwrap();
        fs::write(&nonced, b"stale").unwrap();

        assert!(
            write_checked(&path, b"fresh", |staged| {
                let name = staged.file_name().unwrap().to_str().unwrap();
                assert!(name.starts_with(&format!(".config.dae.new.{pid}.")));
                assert!(
                    Path::new(name)
                        .extension()
                        .is_some_and(|ext| ext.eq_ignore_ascii_case("tmp"))
                );
                Ok(())
            })
            .unwrap()
        );
        assert_eq!(fs::read(&path).unwrap(), b"fresh");
    }
}
