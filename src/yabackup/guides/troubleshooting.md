# Troubleshooting
<!-- level: All levels; order: 6; keywords: error, problem, fail, failed, help, log, not working, locked, password, permission, keyring -->

## Where to look

- **History** shows every run with its full message.
- The **log file** has every restic command YABackup ran and the error text
  restic gave. Passwords are never written to it. It is `yabackup.log` in:
  - Linux: `~/.local/share/yabackup/`
  - macOS: `~/Library/Application Support/YABackup/` (scheduled runs also
    write `logs/job-<id>.log` there)
  - Windows: `%LOCALAPPDATA%\YABackup\`

  The exact folders are shown at the bottom of **Settings**.

## Common messages

### restic is not ready / restic was not found / too old

Click **Fix…** in the red bar and choose **Download and install**. Note that
some Linux distributions ship an old restic (Ubuntu 24.04 has 0.16); YABackup
needs 0.17 or newer.

### No repository was found at this location

Either the path is wrong, or the repository was never created.

- Check the path. On a Synology over SFTP, paths are different from what
  File Station shows (see [Synology via SFTP](guide:synology-sftp)).
- To create it: **Repositories → Edit…**, choose **Create a new repository
  at this location**, **Save**.

### Wrong repository password

The password you entered does not open the repository. Edit the repository
and type the password again. If it is truly lost, the data cannot be
recovered; create a new repository.

### The repository is locked by another restic process

Another backup, check or prune is running against the same repository,
possibly from another computer. Wait for it to finish. If you are sure
nothing is running (for example after a crash or power cut), use
**Repositories → Unlock**.

### Permission denied (publickey)

SFTP key login is not set up or not accepted. Follow
[SSH key login](guide:ssh-keys), including the permissions step.

### Host key verification failed

The computer has never connected to this server, or the server's identity
changed. Connect once in a terminal with `sftp user@host` and answer *yes*.
If it says the key *changed* and you did not reinstall the server, stop and
find out why.

### ssh: connect to host ... timed out / no route to host

The server is off, asleep, or not reachable from this network (for example
you are away from home and the NAS is only reachable at home). The next
scheduled run tries again.

### Backup finished, but some files could not be read

Usually files you have no permission to read, or files that changed or
disappeared during the backup. Everything else was backed up. Look at the
run on the **History** page for the list; exclude those files if you do not
need them (see [Excluding files](guide:exclusions)).

### Keyring error / Could not read from keyring

Passwords are stored in your system keyring, which must be unlocked.

- **Linux**: KWallet or GNOME Keyring (Secret Service). On KDE, make sure
  KWallet is enabled; on GNOME, that *Passwords and Keys* has a default
  keyring.
- **macOS**: the login Keychain. If macOS asks whether YABackup (or Python)
  may use a Keychain item, choose **Always Allow**, or scheduled runs cannot
  read it.
- **Windows**: Credential Manager; nothing to set up.

Scheduled backups started before you log in cannot reach a locked keyring.

### macOS: Operation not permitted

macOS protects some folders (Desktop, Documents, Downloads, Mail, Photos
libraries, other users' files). To back them up, open **System Settings →
Privacy & Security → Full Disk Access** and add YABackup (when running from
source: the Python program and your terminal). Scheduled runs need it too.

### Windows: files in use are skipped

Files that another program keeps open (for example Outlook's `.pst` or a
running database) may be reported as unreadable. Close the program before
the backup, or exclude those files. (restic can read open files through
Volume Shadow Copy with `--use-fs-snapshot`, but that needs administrator
rights, so YABackup does not offer it yet.)

### Retention fails with *permission denied* or *forbidden*

The repository is on an append-only REST server, which forbids deleting.
Turn off automatic retention for that job (see
[Synology REST server](guide:synology-rest-server)).

## Still stuck?

Run the failing action again, then look at the end of the log file. The last
lines contain restic's own error message, which usually says exactly what is
wrong.
