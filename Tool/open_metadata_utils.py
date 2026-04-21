"""
Thin Open Metadata client for tests-generator only.

Uses JWT authentication. Set OPEN_METADATA_API_KEY or pass api_key= to OpenMetadataUtils.
Set OPEN_METADATA_VERIFY_SSL=0 to disable SSL cert verification (e.g. internal/corporate certs).
"""

import json
import os
import ssl
import urllib.parse
import urllib.request

OPEN_METADATA_BASE_URL_DEFAULT = "https://open-metadata.my-organization.io"

# OpenMetadata list API page size (max 1000 per docs).
_TABLE_LIST_PAGE_LIMIT = 1000


def _table_entity_has_metadata(entity):
    """True if table or any column has a non-empty description (list response)."""
    if not isinstance(entity, dict):
        return False
    if (entity.get("description") or "").strip():
        return True
    for col in entity.get("columns") or []:
        if not isinstance(col, dict):
            continue
        if (col.get("description") or "").strip():
            return True
    return False


class OpenMetadataUtils:
    def __init__(
        self,
        base_url=None,
        api_key=None,
        verify_ssl=None,
    ):
        """
        OpenMetadataUtils class for calling Open Metadata REST API (tables, columns, etc.).

        @param base_url: (str) Open Metadata API base URL. Defaults to OPEN_METADATA_BASE_URL_DEFAULT.
        @param api_key: (str) JWT API key. If not provided, read from OPEN_METADATA_API_KEY env var.
        @param verify_ssl: (bool) Whether to verify SSL certificates. Defaults to True unless
            OPEN_METADATA_VERIFY_SSL=0 is set.
        """
        self.base_url = (base_url or OPEN_METADATA_BASE_URL_DEFAULT).rstrip("/")
        self._api_key = api_key
        if verify_ssl is None:
            self.verify_ssl = os.environ.get("OPEN_METADATA_VERIFY_SSL", "1") != "0"
        else:
            self.verify_ssl = verify_ssl

    def _get_api_key(self):
        """Get API key from instance or OPEN_METADATA_API_KEY."""
        if self._api_key is not None:
            return self._api_key
        key = os.environ.get("OPEN_METADATA_API_KEY")
        if key:
            return key
        raise ValueError(
            "OpenMetadata API key missing: set OPEN_METADATA_API_KEY or pass api_key= to OpenMetadataUtils."
        )

    def _ssl_context(self):
        """Build SSL context for requests (verification on/off)."""
        if self.verify_ssl:
            return ssl.create_default_context()
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx

    def _request(self, path, method="GET"):
        """Perform authenticated request to Open Metadata API. Returns parsed JSON."""
        url = f"{self.base_url}{path}"
        req = urllib.request.Request(
            url,
            method=method,
            headers={
                "Authorization": f"Bearer {self._get_api_key()}",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(req, context=self._ssl_context()) as resp:
            return json.loads(resp.read().decode())

    def get_table_columns(self, table_fqn):
        """
        Get column list with descriptions for a table by its FQN.

        @param table_fqn: (str) Fully qualified name, e.g. redshift_prod_public.prod.dwh.my_table.
        Returns:
            list: List of dicts with "name" and "description" keys per column.
        """
        encoded_name = urllib.parse.quote(table_fqn, safe="")
        data = self._request(f"/api/v1/tables/name/{encoded_name}")
        columns = data.get("columns") or []
        return [{"name": c.get("name"), "description": c.get("description") or ""} for c in columns]

    def list_table_fqns_with_metadata(self):
        """
        Paginate GET /api/v1/tables and return fullyQualifiedName for each table that
        has a non-empty table description or at least one column description.

        Uses fields=columns,description so filtering needs no extra HTTP per table.
        If your deployment omits columns in the list response, only table-level
        descriptions match until fields are adjusted.

        Returns:
            list[str]: FQNs, possibly empty.
        """
        fqns: list[str] = []
        after = None
        while True:
            params = {
                "limit": str(_TABLE_LIST_PAGE_LIMIT),
                "fields": "columns,description",
            }
            if after:
                params["after"] = after
            path = "/api/v1/tables?" + urllib.parse.urlencode(params)
            resp = self._request(path)
            for entity in resp.get("data") or []:
                if not _table_entity_has_metadata(entity):
                    continue
                fqn = entity.get("fullyQualifiedName")
                if isinstance(fqn, str) and fqn.strip():
                    fqns.append(fqn.strip())
            paging = resp.get("paging") or {}
            after = paging.get("after")
            if not after:
                break
        return fqns
