"""Stockage Supabase S3 pour les fichiers publics et privés d'Ocabif.

En développement local (DEBUG=True), les fichiers restent sur le disque.
En production, les deux buckets Supabase sont utilisés séparément.
"""
import mimetypes
import os
import posixpath
from urllib.parse import quote, urlsplit

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class SupabaseStorage(Storage):
    """Stockage S3 Supabase ; repli sur le disque uniquement en développement."""

    def __init__(self, bucket_name, public=False):
        self.bucket_name = bucket_name
        self.public = public
        self._local = None
        self._client = None

        endpoint = os.environ.get("SUPABASE_S3_ENDPOINT", "").strip()
        region = os.environ.get("SUPABASE_S3_REGION", "").strip()
        access_key = os.environ.get("SUPABASE_S3_ACCESS_KEY_ID", "").strip()
        secret_key = os.environ.get("SUPABASE_S3_SECRET_ACCESS_KEY", "").strip()

        if not all((endpoint, region, access_key, secret_key)):
            if not settings.DEBUG:
                raise ImproperlyConfigured(
                    "Les quatre variables SUPABASE_S3_* sont obligatoires en production."
                )
            if public:
                self._local = FileSystemStorage(
                    location=settings.MEDIA_ROOT,
                    base_url=settings.MEDIA_URL,
                )
            else:
                self._local = FileSystemStorage(location=settings.PRIVATE_ROOT)
            self._public_base_url = None
            return

        self.endpoint = endpoint
        self.region = region
        self.access_key = access_key
        self.secret_key = secret_key

        if public:
            host = urlsplit(endpoint).hostname or ""
            suffix = ".storage.supabase.co"
            if not host.endswith(suffix):
                raise ImproperlyConfigured(
                    "L'endpoint S3 Supabase doit utiliser le domaine "
                    "*.storage.supabase.co pour construire l'URL publique."
                )
            project_ref = host[: -len(suffix)]
            self._public_base_url = (
                f"https://{project_ref}.supabase.co/storage/v1/object/public/{bucket_name}"
            )
        else:
            self._public_base_url = None

    @property
    def client(self):
        if self._local is not None:
            return None
        if self._client is None:
            self._client = boto3.client(
                "s3",
                endpoint_url=self.endpoint,
                region_name=self.region,
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
                config=Config(
                    signature_version="s3v4",
                    s3={"addressing_style": "path"},
                ),
            )
        return self._client

    def _open(self, name, mode="rb"):
        if self._local is not None:
            return self._local.open(name, mode)
        if mode not in ("r", "rb"):
            raise ValueError("Le stockage Supabase n'autorise l'ouverture qu'en lecture.")
        response = self.client.get_object(Bucket=self.bucket_name, Key=name)
        return ContentFile(response["Body"].read(), name=name)

    def _save(self, name, content):
        if self._local is not None:
            return self._local._save(name, content)

        if hasattr(content, "seek"):
            content.seek(0)
        body = content.read()
        content_type = (
            getattr(content, "content_type", None)
            or mimetypes.guess_type(name)[0]
            or "application/octet-stream"
        )
        self.client.put_object(
            Bucket=self.bucket_name,
            Key=name,
            Body=body,
            ContentType=content_type,
        )
        return name

    def delete(self, name):
        if self._local is not None:
            return self._local.delete(name)
        self.client.delete_object(Bucket=self.bucket_name, Key=name)

    def exists(self, name):
        if self._local is not None:
            return self._local.exists(name)
        try:
            self.client.head_object(Bucket=self.bucket_name, Key=name)
            return True
        except ClientError as exc:
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            code = exc.response.get("Error", {}).get("Code")
            if status == 404 or code in ("404", "NoSuchKey", "NotFound"):
                return False
            raise

    def listdir(self, path):
        if self._local is not None:
            return self._local.listdir(path)
        prefix = path.strip("/")
        if prefix:
            prefix += "/"
        response = self.client.list_objects_v2(
            Bucket=self.bucket_name,
            Prefix=prefix,
            Delimiter="/",
        )
        directories = [
            posixpath.basename(item["Prefix"].rstrip("/"))
            for item in response.get("CommonPrefixes", [])
        ]
        files = [
            posixpath.basename(item["Key"])
            for item in response.get("Contents", [])
            if item["Key"] != prefix
        ]
        return directories, files

    def size(self, name):
        if self._local is not None:
            return self._local.size(name)
        return self.client.head_object(Bucket=self.bucket_name, Key=name)["ContentLength"]

    def path(self, name):
        if self._local is not None:
            return self._local.path(name)
        raise NotImplementedError("Les fichiers Supabase n'ont pas de chemin local.")

    def url(self, name):
        if not self.public:
            # URL volontairement non servie : l'accès réel passe par la vue Django réservée au staff.
            return f"/interdit/{quote(name, safe='/')}"
        if self._local is not None:
            return self._local.url(name)
        return f"{self._public_base_url}/{quote(name, safe='/')}"

    def get_modified_time(self, name):
        if self._local is not None:
            return self._local.get_modified_time(name)
        return self.client.head_object(
            Bucket=self.bucket_name, Key=name
        )["LastModified"]

    def get_created_time(self, name):
        if self._local is not None:
            return self._local.get_created_time(name)
        return self.get_modified_time(name)

    def get_accessed_time(self, name):
        if self._local is not None:
            return self._local.get_accessed_time(name)
        raise NotImplementedError("Supabase S3 ne fournit pas l'heure de dernier accès.")
