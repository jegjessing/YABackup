# SSH key login (for SFTP)
<!-- level: Intermediate; order: 11; keywords: ssh, key, ssh-keygen, ssh-copy-id, authorized_keys, publickey, password -->

A key pair replaces the password: a private key stays on your computer, the
public key is placed on the server.

## 1. Create a key (once per computer)

Open a terminal and run:

```
ssh-keygen -t ed25519
```

Press Enter to accept the default file. You may leave the passphrase empty, or
set one and let your desktop's SSH agent remember it. Scheduled backups run
without you, so the key must be usable without typing.

## 2. Copy the public key to the server

On most Linux servers:

```
ssh-copy-id alice@192.168.1.10
```

You type your normal password one last time.

### On a Synology

`ssh-copy-id` needs a shell login, which DSM only gives to administrators
(**Control Panel → Terminal & SNMP → Enable SSH service**). If your user is an
administrator, `ssh-copy-id` works. Otherwise:

1. In **File Station**, open your home folder and create a folder **.ssh**
   (enable *Show hidden files* in File Station settings).
2. Upload your public key (the file `~/.ssh/id_ed25519.pub`) into it and
   rename it to **authorized_keys**.

## 3. Fix permissions if login still asks for a password

SSH refuses keys when the folders are too open. Log in with SSH as an
administrator and run:

```
chmod 755 ~
chmod 700 ~/.ssh
chmod 600 ~/.ssh/authorized_keys
```

On Synology, also check that the home folder is not writable by *everyone*
in its permissions in File Station.

## 4. Test

```
ssh -o BatchMode=yes alice@192.168.1.10 true && echo "key login works"
```

`BatchMode=yes` forbids password prompts, just like a backup in the
background. Note: non-admin Synology users can use SFTP but not a shell, so
test with `sftp alice@192.168.1.10` instead.

## Host key question

The first time you connect, SSH asks whether you trust the server. restic
cannot answer that question. Connect once with `sftp` or `ssh` in a terminal
and answer **yes**.
