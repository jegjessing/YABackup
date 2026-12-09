"""Storage backends supported by restic and how to address them.

Each backend describes the fields the user fills in, which of those are
secrets (stored in the keyring), which are passed as environment variables,
and how the restic repository URL is built from them.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum


class BackendKind(StrEnum):
    LOCAL = "local"
    SFTP = "sftp"
    REST = "rest"
    S3 = "s3"
    B2 = "b2"
    AZURE = "azure"
    GCS = "gs"
    RCLONE = "rclone"


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    secret: bool = False
    env: str | None = None
    required: bool = True
    placeholder: str = ""
    is_path: bool = False


@dataclass(frozen=True)
class BackendSpec:
    kind: BackendKind
    label: str
    fields: tuple[Field, ...]
    build_url: Callable[[Mapping[str, str]], str]

    def field(self, key: str) -> Field:
        for field in self.fields:
            if field.key == key:
                return field
        raise KeyError(key)

    @property
    def secret_fields(self) -> tuple[Field, ...]:
        return tuple(f for f in self.fields if f.secret)


def _clean(value: str) -> str:
    return value.strip()


def _prefix(values: Mapping[str, str], separator: str = "/") -> str:
    prefix = _clean(values.get("prefix", "")).strip("/")
    return f"{separator}{prefix}" if prefix else ""


def _sftp_url(values: Mapping[str, str]) -> str:
    user = _clean(values.get("user", ""))
    host = _clean(values["host"])
    port = _clean(values.get("port", ""))
    path = _clean(values["path"])
    login = f"{user}@{host}" if user else host
    if port and port != "22":
        # URL form: an absolute path needs a leading double slash.
        return f"sftp://{login}:{port}/{path}"
    return f"sftp:{login}:{path}"


def _rest_url(values: Mapping[str, str]) -> str:
    url = _clean(values["url"]).rstrip("/")
    return f"rest:{url}/"


def _s3_url(values: Mapping[str, str]) -> str:
    endpoint = _clean(values.get("endpoint", "")) or "s3.amazonaws.com"
    endpoint = endpoint.rstrip("/")
    bucket = _clean(values["bucket"])
    return f"s3:{endpoint}/{bucket}{_prefix(values)}"


BACKENDS: dict[BackendKind, BackendSpec] = {
    BackendKind.LOCAL: BackendSpec(
        BackendKind.LOCAL,
        "Local folder / mounted drive",
        (Field("path", "Folder", placeholder="/media/backup/restic", is_path=True),),
        lambda v: _clean(v["path"]),
    ),
    BackendKind.SFTP: BackendSpec(
        BackendKind.SFTP,
        "SFTP (SSH server)",
        (
            Field("host", "Host", placeholder="nas.local"),
            Field("port", "Port", required=False, placeholder="22"),
            Field("user", "User", required=False),
            Field("path", "Remote path", placeholder="/srv/restic-repo"),
        ),
        _sftp_url,
    ),
    BackendKind.REST: BackendSpec(
        BackendKind.REST,
        "REST server",
        (
            Field("url", "Server URL", placeholder="https://host:8000/repo"),
            Field("username", "Username", env="RESTIC_REST_USERNAME", required=False),
            Field("password", "Password", secret=True, env="RESTIC_REST_PASSWORD", required=False),
        ),
        _rest_url,
    ),
    BackendKind.S3: BackendSpec(
        BackendKind.S3,
        "Amazon S3 / S3 compatible (MinIO, Wasabi, ...)",
        (
            Field("endpoint", "Endpoint", required=False, placeholder="s3.amazonaws.com"),
            Field("bucket", "Bucket"),
            Field("prefix", "Path prefix", required=False),
            Field("region", "Region", env="AWS_DEFAULT_REGION", required=False),
            Field("access_key", "Access key ID", env="AWS_ACCESS_KEY_ID"),
            Field("secret_key", "Secret access key", secret=True, env="AWS_SECRET_ACCESS_KEY"),
        ),
        _s3_url,
    ),
    BackendKind.B2: BackendSpec(
        BackendKind.B2,
        "Backblaze B2",
        (
            Field("bucket", "Bucket"),
            Field("prefix", "Path prefix", required=False),
            Field("account_id", "Key ID", env="B2_ACCOUNT_ID"),
            Field("account_key", "Application key", secret=True, env="B2_ACCOUNT_KEY"),
        ),
        lambda v: f"b2:{_clean(v['bucket'])}:{_clean(v.get('prefix', '')).strip('/')}",
    ),
    BackendKind.AZURE: BackendSpec(
        BackendKind.AZURE,
        "Azure Blob Storage",
        (
            Field("container", "Container"),
            Field("prefix", "Path prefix", required=False),
            Field("account_name", "Account name", env="AZURE_ACCOUNT_NAME"),
            Field("account_key", "Account key", secret=True, env="AZURE_ACCOUNT_KEY"),
        ),
        lambda v: f"azure:{_clean(v['container'])}:/{_clean(v.get('prefix', '')).strip('/')}",
    ),
    BackendKind.GCS: BackendSpec(
        BackendKind.GCS,
        "Google Cloud Storage",
        (
            Field("bucket", "Bucket"),
            Field("prefix", "Path prefix", required=False),
            Field("project_id", "Project ID", env="GOOGLE_PROJECT_ID"),
            Field(
                "credentials",
                "Service account JSON",
                env="GOOGLE_APPLICATION_CREDENTIALS",
                is_path=True,
            ),
        ),
        lambda v: f"gs:{_clean(v['bucket'])}:/{_clean(v.get('prefix', '')).strip('/')}",
    ),
    BackendKind.RCLONE: BackendSpec(
        BackendKind.RCLONE,
        "rclone remote (Dropbox, OneDrive, Drive, ...)",
        (
            Field("remote", "rclone remote name", placeholder="onedrive"),
            Field("path", "Path", placeholder="backups/restic"),
        ),
        lambda v: f"rclone:{_clean(v['remote']).rstrip(':')}:{_clean(v['path'])}",
    ),
}


def backend_spec(kind: BackendKind | str) -> BackendSpec:
    return BACKENDS[BackendKind(kind)]


def missing_fields(kind: BackendKind | str, values: Mapping[str, str]) -> list[str]:
    """Return labels of required fields that are empty."""
    spec = backend_spec(kind)
    return [f.label for f in spec.fields if f.required and not _clean(values.get(f.key, ""))]
