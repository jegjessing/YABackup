# Security and ransomware
<!-- level: Intermediate; order: 23; keywords: security, ransomware, encryption, password, keyring, append-only, attack, safe -->

## What is protected

- **Data at rest**: everything in the repository is encrypted and
  authenticated (AES-256 and Poly1305). Without the password, the files in a
  repository are useless, and tampering is detected.
- **Data in transit**: encrypted by restic before it is sent, whatever the
  connection.
- **Passwords on your computer**: kept in the system keyring, never in
  YABackup's settings file. That is the Secret Service (GNOME Keyring,
  KeePassXC) or KWallet on Linux, the login Keychain on macOS, and Credential
  Manager on Windows. Each is tied to your user account and unlocked when you
  log in.

## The weak spot: your own computer

Your computer can write to the repository. Ransomware or an intruder on your
computer can therefore also delete it. Options, from simple to strong:

1. **A USB disk you unplug** after the backup. Simple, but manual.
2. **Snapshots on the NAS** (Synology *Snapshot Replication*, Btrfs). The NAS
   keeps read-only copies of the repository folder that your computer cannot
   touch.
3. **An append-only REST server** (see [Synology REST server](guide:synology-rest-server)).
   Your computer can add backups but not delete them.
4. **Cloud storage with object lock / versioning** turned on at the provider.

Combining 2 or 3 with an off-site copy is a strong setup for a home.

## The password

- Use a long password (a few random words is fine).
- Store a copy outside the computer: a password manager, or on paper with
  your important documents.
- Anyone with the password **and** access to the storage can read your
  backups. Treat it like the key to your house.
