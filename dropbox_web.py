"""Read images from Dropbox over the internet and delete the ones already used."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from http.client import HTTPException
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


API = "https://api.dropboxapi.com"
CONTENT = "https://content.dropboxapi.com"
AUTHORIZE = "https://www.dropbox.com/oauth2/authorize"
SCOPES = {"files.metadata.read", "files.content.read", "files.content.write"}
ORDER_FILE = "order.txt"
PENDING_FILE = "pending-delete.json"
HASH_BLOCK_BYTES = 4 * 1024 * 1024
TIMEOUT_SECONDS = 60
RETRY_WAITS = (1, 3, 8, 15)  # Seconds between tries when the connection drops.


class DropboxError(RuntimeError):
    def __init__(self, message: str, summary: str = "", temporary: bool = False) -> None:
        super().__init__(message)
        self.summary = summary
        self.temporary = temporary


def new_verifier() -> str:
    return secrets.token_urlsafe(48)


def authorize_url(app_key: str, verifier: str) -> str:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return AUTHORIZE + "?" + urlencode({
        "client_id": app_key, "response_type": "code", "token_access_type": "offline",
        "code_challenge": challenge, "code_challenge_method": "S256",
    })


def connect(app_key: str, code: str, verifier: str) -> str:
    """Exchange the code shown by Dropbox for a lasting token."""
    answer = _token_request({
        "grant_type": "authorization_code", "code": code, "code_verifier": verifier, "client_id": app_key,
    })
    missing = SCOPES - set(answer.get("scope", "").split())
    if missing:
        raise DropboxError(
            f"App Dropbox còn thiếu quyền: {', '.join(sorted(missing))}. "
            "Hãy tick ở mục Permissions, bấm Submit rồi kết nối lại."
        )
    return answer["refresh_token"]


class DropboxWeb:
    def __init__(self, app_key: str, refresh_token: str) -> None:
        self._login = {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": app_key}
        self._token = ""

    def files(self, folder: str, extensions: set[str]) -> list[dict]:
        """Images (and order.txt) directly inside a folder, by name."""
        try:
            page = self._api("/2/files/list_folder", {"path": folder, "limit": 2000})
        except DropboxError as error:
            if "not_found" in error.summary:
                raise DropboxError(f"Không thấy folder {folder[1:]}. Trên dropbox.com, hãy chuyển folder này vào Apps/<tên app>, rồi bấm Nạp lại.") from error
            raise
        entries = page["entries"]
        while page["has_more"]:
            page = self._api("/2/files/list_folder/continue", {"cursor": page["cursor"]})
            entries += page["entries"]
        files = [
            entry for entry in entries
            if entry[".tag"] == "file" and (Path(entry["name"]).suffix.lower() in extensions or entry["name"] == ORDER_FILE)
        ]
        return sorted(files, key=lambda entry: entry["name"].casefold())

    def sync_folder(self, folder: str, local: Path, extensions: set[str], progress: Callable[[int, int], None]) -> None:
        """Make the local folder hold the same images. Unchanged files are left alone."""
        files = self.files(folder, extensions)
        local.mkdir(parents=True, exist_ok=True)
        for number, entry in enumerate(files, start=1):
            progress(number, len(files))
            self._download(entry, local)
        _remove_others(local, {entry["name"] for entry in files})

    def fetch_next(self, folder: str, local: Path, extensions: set[str]) -> tuple[Path, dict] | None:
        """Download the first unused image; None when the folder has no image left."""
        local.mkdir(parents=True, exist_ok=True)
        self.delete_pending(local)
        waiting = {(entry["path_lower"], entry["rev"]) for entry in _load_pending(local)}
        for entry in self.files(folder, extensions):
            if entry["name"] != ORDER_FILE and (entry["path_lower"], entry["rev"]) not in waiting:
                path = self._download(entry, local)
                _remove_others(local, {entry["name"]})
                return path, entry
        _remove_others(local, set())
        return None

    def delete_used(self, entry: dict, local: Path) -> bool:
        """Delete an image from Dropbox. If that fails now it is retried later, and not used again."""
        _save_pending(local, [*_load_pending(local), {"path_lower": entry["path_lower"], "rev": entry["rev"]}])
        return self.delete_pending(local)

    def delete_pending(self, local: Path) -> bool:
        left = []
        for entry in _load_pending(local):
            try:
                # With the revision Dropbox refuses to delete a newer picture of the same name.
                self._api("/2/files/delete_v2", {"path": entry["path_lower"], "parent_rev": entry["rev"]})
            except DropboxError as error:
                if "not_found" not in error.summary and "conflict" not in error.summary:
                    left.append(entry)
        _save_pending(local, left)
        return not left

    def _download(self, entry: dict, local: Path) -> Path:
        target = local / Path(entry["name"]).name
        if target.exists() and content_hash(target.read_bytes()) == entry["content_hash"]:
            return target
        data = self._call(CONTENT + "/2/files/download", b"", {
            "Dropbox-API-Arg": json.dumps({"path": entry["id"]}), "Content-Type": "application/octet-stream",
        })
        if content_hash(data) != entry["content_hash"]:
            raise DropboxError(f"Ảnh {entry['name']} tải về bị thiếu, hãy thử lại.")
        partial = local / f"{target.name}.part"
        partial.write_bytes(data)
        partial.replace(target)
        return target

    def _api(self, path: str, arguments: dict) -> dict:
        return json.loads(self._call(API + path, json.dumps(arguments).encode(), {"Content-Type": "application/json"}))

    def _call(self, url: str, body: bytes, headers: dict[str, str]) -> bytes:
        fresh = not self._token
        if fresh:
            self._token = _token_request(self._login)["access_token"]
        try:
            return _post(url, body, {**headers, "Authorization": f"Bearer {self._token}"})
        except DropboxError as error:
            if fresh or "expired_access_token" not in error.summary:
                raise
            self._token = ""  # Tokens last about four hours, the app can stay open longer.
            return self._call(url, body, headers)


def content_hash(data: bytes) -> str:
    blocks = (data[start:start + HASH_BLOCK_BYTES] for start in range(0, len(data), HASH_BLOCK_BYTES))
    return hashlib.sha256(b"".join(hashlib.sha256(block).digest() for block in blocks)).hexdigest()


def _token_request(fields: dict[str, str]) -> dict:
    return json.loads(_post(API + "/oauth2/token", urlencode(fields).encode(), {"Content-Type": "application/x-www-form-urlencoded"}))


def _post(url: str, body: bytes, headers: dict[str, str]) -> bytes:
    for wait in (*RETRY_WAITS, None):
        try:
            return _post_once(url, body, headers)
        except DropboxError as error:
            if wait is None or not error.temporary:
                raise
            time.sleep(wait)
    raise AssertionError("unreachable")


def _post_once(url: str, body: bytes, headers: dict[str, str]) -> bytes:
    try:
        with urlopen(Request(url, data=body, headers=headers, method="POST"), timeout=TIMEOUT_SECONDS) as response:
            return response.read()
    except HTTPError as error:
        summary = error.read().decode("utf-8", "replace")
        raise DropboxError(_explain(error.code, summary), summary, error.code == 429 or error.code >= 500) from error
    except (OSError, HTTPException) as error:  # No connection, a timeout, or cut off halfway.
        reason = error.reason if isinstance(error, URLError) else error
        raise DropboxError(f"Mạng tới Dropbox bị ngắt, đã thử lại nhiều lần: {reason}", temporary=True) from error


def _explain(status: int, summary: str) -> str:
    if "missing_scope" in summary:
        return "App Dropbox chưa được cấp đủ quyền. Hãy bật quyền ở mục Permissions, bấm Submit rồi kết nối lại."
    if "invalid_client" in summary:
        return "App key không đúng."
    if "invalid_grant" in summary:
        return "Mã đã hết hạn hoặc kết nối đã bị hủy. Hãy bấm nút Dropbox để lấy mã mới."
    if status == 401:
        return "Dropbox không nhận kết nối này nữa. Hãy bấm nút Dropbox để kết nối lại."
    return f"Dropbox báo lỗi {status}: {summary[:150]}"


def _remove_others(local: Path, keep: set[str]) -> None:
    for path in local.iterdir():
        if path.is_file() and path.name not in keep and path.name != PENDING_FILE:
            path.unlink()


def _load_pending(local: Path) -> list[dict]:
    try:
        return json.loads((local / PENDING_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []


def _save_pending(local: Path, entries: list[dict]) -> None:
    partial = local / f"{PENDING_FILE}.part"
    partial.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
    partial.replace(local / PENDING_FILE)
