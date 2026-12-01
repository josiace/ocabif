"""Stockage Supabase S3 pour les fichiers publics et privés d'Ocabif.

En développement local (DEBUG=True), les fichiers restent sur le disque.
En production, les deux buckets Supabase sont utilisés séparément.
"""
import os
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.storage import FileSystemStorage, Storage
from django.utils.deconstruct import deconstructible
from storages.backends.s3 import S3Storage


@deconstructible
class SupabaseStorage(Storage):
    """Backend Django compatible S3, avec repli local uniquement en développement."""

    def __init__(self, bucket_name, public=False):
        self.bucket_name = bucket_name
        self.public = public
        self._backend = self._build_backend()

    def _build_backend(self):
        endpoint = os.environ.get("SUPABASE_S3_ENDPOINT", "").strip()
        region = os.environ.get("SUPABASE_S3_REGION", "").strip()
        access_key = os.environ.get("SUPABASE_S3_ACCESS_KEY_ID", "").strip()
        secret_key = os.environ.get("SUPABASE_S3_SECRET_ACCESS_KEY", "").strip()

        credentials = (endpoint, region, access_key, secret_key)
        if not all(credentials):
            if not settings.DEBUG:
                raise ImproperlyConfigured(
                    "Les quatre variables SUPABASE_S3_* sont obligatoires en production."
                )
            if self.public:
                return FileSystemStorage(
                    location=settings.MEDIA_ROOT,
                    base_url=settings.MEDIA_URL,
                )
            return FileSystemStorage(location=settings.PRIVATE_ROOT)

        custom_domain = None
        if self.public:
            host = urlsplit(endpoint).hostname or ""
            suffix = ".storage.supabase.co"
            if not host.endswith(suffix):
                raise ImproperlyConfigured(
                    "L'endpoint S3 Supabase doit utiliser le domaine "
                    "*.storage.supabase.co pour construire l'URL publique."
                )
            project_ref = host[: -len(suffix)]
            custom_domain = (
                f"{project_ref}.supabase.co/storage/v1/object/public/{self.bucket_name}"
            )

        return S3Storage(
            bucket_name=self.bucket_name,
            endpoint_url=endpoint,
            region_name=region,
            access_key=access_key,
            secret_key=secret_key,
            addressing_style="path",
            signature_version="s3v4",
            default_acl=None,
            querystring_auth=not self.public,
            file_overwrite=False,
            custom_domain=custom_domain,
        )

    def _open(self, name, mode="rb"):
        return self._backend.open(name, mode)

    def _save(self, name, content):
        return self._backend._save(name, content)

    def delete(self, name):
        return self._backend.delete(name)

    def exists(self, name):
        return self._backend.exists(name)

    def listdir(self, path):
        return self._backend.listdir(path)

    def size(self, name):
        return self._backend.size(name)

    def path(self, name):
        return self._backend.path(name)

    def url(self, name):
        if not self.public:
            raise ValueError(
                "Les fichiers du bucket privé ne possèdent pas d'URL publique."
            )
        return self._backend.url(name)

    def get_accessed_time(self, name):
        return self._backend.get_accessed_time(name)

    def get_created_time(self, name):
        return self._backend.get_created_time(name)

    def get_modified_time(self, name):
        return self._backend.get_modified_time(name)
