"""Scoped GitHub App transport. Only qf-ci can start the signing client."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request


REPOSITORY = "quant-fabric-labs/quant-fabric"
REPOSITORY_ID = 1400728485
APP = 6069474
INSTALLATION = 189269128
SERVICE_UID = 396
SERVICE_ROOT = Path("/private/var/db/quant-fabric-ci")
CHECK_NAME = "qf-ci / gate"
SHA = re.compile(r"[a-f0-9]{40}\Z")


class GitHubError(Exception):
    def __init__(self, method, status):
        super().__init__(f"GitHub {method} failed with HTTP {status}")
        self.status = status


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, stream, code, message, headers, location):
        return None


class GitHub:
    def __init__(self, token):
        self._token = token
        self._open = urllib.request.build_opener(NoRedirects(), urllib.request.ProxyHandler({})).open

    def _api_request(self, method, endpoint, payload=None):
        if not endpoint.startswith("/") or endpoint.startswith("//"):
            raise ValueError("invalid GitHub API path")
        encoded = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
        return urllib.request.Request("https://api.github.com" + endpoint, data=encoded, method=method,
                                      headers={"Authorization": "Bearer " + self._token,
                                               "Accept": "application/vnd.github+json",
                                               "X-GitHub-Api-Version": "2022-11-28",
                                               "Content-Type": "application/json",
                                               "User-Agent": "quant-fabric-official-gate"})

    def api(self, method, endpoint, payload=None):
        try:
            with self._open(self._api_request(method, endpoint, payload), timeout=20) as result:
                body = result.read(4_000_001)
        except urllib.error.HTTPError as error:
            raise GitHubError(method, error.code) from None
        if len(body) > 4_000_000:
            raise ValueError("GitHub response exceeds bound")
        return json.loads(body) if body else None

    def repo(self, method, endpoint, payload=None):
        return self.api(method, f"/repos/{REPOSITORY}{endpoint}", payload)

    def listing(self, endpoint):
        marker = "&" if "?" in endpoint else "?"
        for page in range(1, 11):
            records = self.repo("GET", f"{endpoint}{marker}per_page=100&page={page}")
            if not isinstance(records, list):
                raise ValueError("invalid GitHub list")
            yield from records
            if len(records) < 100:
                return
        raise ValueError("GitHub list did not terminate within the budget")

    def blob(self, path, ref):
        if not SHA.fullmatch(ref):
            raise ValueError("invalid immutable ref")
        quoted = urllib.parse.quote(path, safe="/")
        response = self.repo("GET", f"/contents/{quoted}?ref={ref}")
        if response["type"] != "file" or response["encoding"] != "base64":
            raise ValueError("expected a small immutable source file")
        return base64.b64decode(response["content"])

    def archive(self, ref):
        if not SHA.fullmatch(ref):
            raise ValueError("invalid archive ref")
        req = self._api_request("GET", f"/repos/{REPOSITORY}/tarball/{ref}")
        try:
            response = self._open(req, timeout=20)
        except urllib.error.HTTPError as error:
            if error.code not in (301, 302, 307, 308):
                raise GitHubError("archive", error.code) from None
            parsed = urllib.parse.urlsplit(error.headers.get("Location", ""))
            if (parsed.scheme != "https" or parsed.netloc != "codeload.github.com"
                    or not re.fullmatch(rf"/{REPOSITORY}/(?:legacy\.)?tar\.gz/{ref}", parsed.path)):
                raise ValueError("unexpected immutable archive redirect") from None
            # The signed codeload URL is local to this request and never enters evidence.
            try:
                response = self._open(urllib.request.Request(parsed.geturl()), timeout=25)
            except urllib.error.HTTPError as download_error:
                raise GitHubError("codeload", download_error.code) from None
        with response:
            archive = response.read(32 * 1024 * 1024 + 1)
        if len(archive) > 32 * 1024 * 1024:
            raise ValueError("compressed archive exceeds the bounded gate")
        return archive


def encode_jwt(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=")


def service_client():
    if os.getuid() != SERVICE_UID:
        raise SystemExit("gate requires the isolated qf-ci identity")
    key = SERVICE_ROOT / "qffabricci" / "github.pem"
    now = int(time.time())
    claims = {"iat": now - 30, "exp": now + 420, "iss": str(APP)}
    message = encode_jwt(b'{"alg":"RS256","typ":"JWT"}') + b"." + encode_jwt(json.dumps(claims).encode())
    signature = subprocess.run(
        ["/usr/bin/openssl", "dgst", "-sha256", "-sign", str(key)], input=message,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=8,
        env={"PATH": "/usr/bin:/bin", "HOME": "/var/empty"},
    ).stdout
    app = GitHub((message + b"." + encode_jwt(signature)).decode())
    access = app.api("POST", f"/app/installations/{INSTALLATION}/access_tokens",
                     {"repository_ids": [REPOSITORY_ID],
                      "permissions": {"checks": "write", "contents": "read", "pull_requests": "read",
                                      "issues": "read", "metadata": "read"}})
    client = GitHub(access["token"])
    repos = client.api("GET", "/installation/repositories?per_page=100")
    permissions = access["permissions"]
    if ({(repo["id"], repo["full_name"]) for repo in repos["repositories"]}
            != {(REPOSITORY_ID, REPOSITORY)}
            or permissions.get("checks") != "write"
            or permissions.get("contents") != "read"
            or any(value == "write" and key != "checks" for key, value in permissions.items())):
        raise ValueError("installation scope does not match the isolated signing client")
    return client
