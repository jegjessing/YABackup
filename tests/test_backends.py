import pytest

from yabackup.models import Repository
from yabackup.restic.backends import BackendKind, missing_fields
from yabackup.restic.commands import repository_environment, repository_url
from yabackup.secrets import PASSWORD_FIELD, MemorySecretStore, SecretError


@pytest.mark.parametrize(
    ("kind", "settings", "expected"),
    [
        (BackendKind.LOCAL, {"path": "/mnt/backup"}, "/mnt/backup"),
        (BackendKind.SFTP, {"host": "nas", "user": "jo", "path": "/srv/r"}, "sftp:jo@nas:/srv/r"),
        (
            BackendKind.SFTP,
            {"host": "nas", "user": "jo", "port": "2222", "path": "/srv/r"},
            "sftp://jo@nas:2222//srv/r",
        ),
        (BackendKind.REST, {"url": "https://h:8000/repo/"}, "rest:https://h:8000/repo/"),
        (BackendKind.S3, {"bucket": "b", "prefix": "/x/"}, "s3:s3.amazonaws.com/b/x"),
        (
            BackendKind.S3,
            {"endpoint": "https://minio:9000", "bucket": "b"},
            "s3:https://minio:9000/b",
        ),
        (BackendKind.B2, {"bucket": "b", "prefix": "laptop"}, "b2:b:laptop"),
        (BackendKind.AZURE, {"container": "c", "prefix": "p"}, "azure:c:/p"),
        (BackendKind.GCS, {"bucket": "b"}, "gs:b:/"),
        (BackendKind.RCLONE, {"remote": "onedrive:", "path": "bk"}, "rclone:onedrive:bk"),
    ],
)
def test_repository_url(kind, settings, expected):
    assert repository_url(Repository("r", kind, settings)) == expected


def test_environment_includes_password_and_backend_credentials():
    secrets = MemorySecretStore()
    repo = Repository(
        "s3", BackendKind.S3, {"bucket": "b", "access_key": "AKIA", "region": "eu-north-1"}
    )
    secrets.set(repo.id, PASSWORD_FIELD, "pw")
    secrets.set(repo.id, "secret_key", "shh")
    env = repository_environment(repo, secrets)
    assert env == {
        "RESTIC_REPOSITORY": "s3:s3.amazonaws.com/b",
        "RESTIC_PASSWORD": "pw",
        "AWS_DEFAULT_REGION": "eu-north-1",
        "AWS_ACCESS_KEY_ID": "AKIA",
        "AWS_SECRET_ACCESS_KEY": "shh",
    }


def test_environment_requires_password():
    with pytest.raises(SecretError):
        repository_environment(Repository("x", settings={"path": "/a"}), MemorySecretStore())


def test_missing_fields_lists_required_labels():
    assert missing_fields(BackendKind.S3, {"bucket": " "}) == [
        "Bucket",
        "Access key ID",
        "Secret access key",
    ]
