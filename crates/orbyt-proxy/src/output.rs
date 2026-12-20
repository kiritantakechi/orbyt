//! Files written whole or not at all, readable by root alone: a temporary
//! file beside the target, renamed over it. Writes into one directory take
//! turns, as cron's update and a service's render may come together.

use std::{
    fs::{self, DirBuilder, File, OpenOptions},
    io::{self, Write as _},
    os::unix::fs::{DirBuilderExt as _, OpenOptionsExt as _},
    path::Path,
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
/// The write holds the directory's lock from the comparison to the rename:
/// a second write into it waits, then compares with what the first wrote,
/// and the temporary file is never another's.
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
    DirBuilder::new()
        .recursive(true)
        .mode(0o700)
        .create(directory)?;
    let turn = File::open(directory)?;
    turn.lock()?;
    if fs::read(path).is_ok_and(|current| current == contents) {
        return Ok(false);
    }
    let name = path
        .file_name()
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "a path with no file name"))?;
    let mut temporary = name.to_owned();
    temporary.push(".new");
    let temporary = directory.join(format!(".{}", temporary.to_string_lossy()));
    let written = OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(true)
        .mode(0o600)
        .open(&temporary)
        .and_then(|mut file| {
            file.write_all(contents)?;
            file.sync_all()
        })
        .and_then(|()| check(&temporary))
        .and_then(|()| fs::rename(&temporary, path));
    if written.is_err() {
        let _ = fs::remove_file(&temporary);
    }
    written.map(|()| true)
}

#[cfg(test)]
mod tests {
    use std::{os::unix::fs::PermissionsExt as _, sync::mpsc, thread, time::Duration};

    use super::*;

    /// A directory of its own for a test, under the target directory.
    fn scratch(name: &str) -> std::path::PathBuf {
        let directory =
            std::env::temp_dir().join(format!("orbyt-proxy-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&directory);
        directory
    }

    #[test]
    fn file_is_written_once_and_root_s_alone() {
        let directory = scratch("output");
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
        fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn a_write_waits_for_the_one_before_in_its_directory() {
        let directory = scratch("turns");
        let path = directory.join("config.dae");
        let (checking, checked) = mpsc::channel();
        let (release, released) = mpsc::channel::<()>();
        let first = thread::spawn({
            let path = path.clone();
            move || {
                write_checked(&path, b"same", |_| {
                    checking.send(()).unwrap();
                    released.recv().unwrap();
                    Ok(())
                })
            }
        });
        checked.recv().unwrap();
        let second = thread::spawn({
            let path = path.clone();
            move || write_checked(&path, b"same", |_| panic!("checked an unchanged file"))
        });
        thread::sleep(Duration::from_millis(300));
        assert!(!second.is_finished(), "the second write did not wait");
        release.send(()).unwrap();
        assert!(first.join().unwrap().unwrap());
        assert!(!second.join().unwrap().unwrap());
        assert_eq!(fs::read(&path).unwrap(), b"same");
        assert_eq!(fs::read_dir(&directory).unwrap().count(), 1);
        fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn failed_check_writes_nothing() {
        let directory = scratch("checked");
        let path = directory.join("config.dae");
        let refused = write_checked(&path, b"bad", |_| Err(io::Error::other("refused")));
        assert!(refused.is_err());
        assert!(!path.exists());
        assert_eq!(fs::read_dir(&directory).unwrap().count(), 0);
        assert!(
            write_checked(&path, b"good", |new| {
                assert_eq!(fs::read(new).unwrap(), b"good");
                Ok(())
            })
            .unwrap()
        );
        fs::remove_dir_all(directory).unwrap();
    }
}
