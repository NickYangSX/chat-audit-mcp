"""Egress allowlist: fixed URL templates, no arbitrary outbound targets.

The attack surface is reduced from "validate any URL the caller wants" to
"substitute a handful of query-parameter values into hard-coded templates".
Scheme, host, path and parameter names are all fixed; only the parameter
VALUES are caller data, and they are URL-encoded so they cannot smuggle
extra query fields. Every redirect hop is re-checked: scheme must stay
https and the host must stay on the allowlist.

Honest boundary: this is pure HTTP-layer defense. DNS rebinding is not
defeated at this layer; document a host-firewall recommendation instead of
pretending the allowlist covers it.
"""

from __future__ import annotations

import dataclasses
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from chat_audit_mcp import __version__ as _package_version
from chat_audit_mcp.network.gate import assert_gate_open

_MAX_REDIRECTS = 3
_TIMEOUT_SECONDS = 10.0
_MAX_BODY_BYTES = 10_000_000
_USER_AGENT = f"chat-audit-mcp/{_package_version} (trust-check)"


class EgressBlockedError(RuntimeError):
    """Raised when a request violates the egress allowlist."""

    def __init__(self, message: str):
        super().__init__(message)
        self.code = "EGRESS_BLOCKED"


class OutboundError(RuntimeError):
    """Raised for network-level failures (DNS, TLS, timeouts)."""

    def __init__(self, message: str):
        super().__init__(message)
        self.code = "OUTBOUND_ERROR"


@dataclasses.dataclass(frozen=True)
class EndpointTemplate:
    """A hard-coded endpoint whose only variable part is parameter values.

    ``method`` defaults to ``"GET"`` for backward compatibility. A ``"POST"``
    endpoint has a fixed ``url_template`` (no ``{}`` placeholders) — the
    parameter values travel in a JSON request body built by the outbound
    request layer, never in the URL, so they cannot smuggle extra query
    fields or path segments.
    """

    key: str
    url_template: str
    allowed_params: tuple[str, ...]
    method: str = "GET"


# Hard-coded allowlist. Everything about these URLs except the query-parameter
# values is fixed and cannot be influenced by callers.
#
# Source selection rationale (see docs/ideal-alignment-assessment.md §1):
#   - GitHub anonymous API: usable within its 60 req/hour anonymous limit for
#     repo metadata (stars/forks/last-commit). Needs no key, so no credential
#     isolation problem in v1.
#   - OSV.dev: Google's open vulnerability database, no key required, covers
#     npm/PyPI/Go and supersedes NVD's anonymous endpoint (largely 403 since
#     2024). Its query API is POST with a JSON body, so the template carries
#     method="POST" and a fixed URL; values go in the body, never the URL.
#   - Endpoints that need a key (NVD with key, GitHub authenticated) are
#     deferred: a key in the gate process reintroduces a credential-isolation
#     surface, and we will not ship that without a separate design pass.
ALLOWED_ENDPOINTS: dict[str, EndpointTemplate] = {
    "m8ven.score": EndpointTemplate(
        key="m8ven.score",
        url_template="https://m8ven.ai/api/mcp/score?url={url}",
        allowed_params=("url",),
    ),
    "m8ven.history": EndpointTemplate(
        key="m8ven.history",
        url_template="https://m8ven.ai/api/mcp/score/history?url={url}&days={days}",
        allowed_params=("url", "days"),
    ),
    "m8ven.badge": EndpointTemplate(
        key="m8ven.badge",
        url_template="https://m8ven.ai/api/mcp/badge?repo={repo}",
        allowed_params=("repo",),
    ),
    "m8ven.verify": EndpointTemplate(
        key="m8ven.verify",
        url_template="https://m8ven.ai/api/mcp/verify?url={url}&signature={signature}",
        allowed_params=("url", "signature"),
    ),
    "github.repo": EndpointTemplate(
        key="github.repo",
        url_template="https://api.github.com/repos/{owner}/{repo}",
        allowed_params=("owner", "repo"),
        method="GET",
    ),
    # Recent commit activity for the profiling fetcher (reviewer line A).
    # Only the count is read; no commit message ever enters an outbound
    # request or a returned fact value.
    "github.commits": EndpointTemplate(
        key="github.commits",
        url_template="https://api.github.com/repos/{owner}/{repo}/commits?per_page=100",
        allowed_params=("owner", "repo"),
        method="GET",
    ),
    "osv.query": EndpointTemplate(
        key="osv.query",
        url_template="https://api.osv.dev/v1/query",
        allowed_params=("ecosystem", "name", "version"),
        method="POST",
    ),
}

_ALLOWED_NETLOCS = frozenset(
    urllib.parse.urlparse(template.url_template).netloc
    for template in ALLOWED_ENDPOINTS.values()
)


@dataclasses.dataclass(frozen=True)
class HttpResult:
    """A completed HTTP exchange (including HTTP error statuses)."""

    url: str
    status: int
    headers: dict[str, str]
    body: bytes
    redirects: int


def _read_capped(read, url: str) -> bytes:
    """Read a response body, failing loudly instead of truncating silently.

    Reading exactly ``_MAX_BODY_BYTES`` cannot distinguish "the body was
    exactly at the limit" from "the body was cut off", and a silently
    truncated body surfaces in callers as a misleading "non-JSON response".
    Reading one extra byte makes the difference observable.
    """
    body = read(_MAX_BODY_BYTES + 1)
    if len(body) > _MAX_BODY_BYTES:
        parsed = urllib.parse.urlsplit(url)
        where = f"{parsed.netloc}{parsed.path or '/'}"
        raise OutboundError(
            f"response body from {where} exceeds the {_MAX_BODY_BYTES} byte "
            f"limit; refusing to truncate silently"
        )
    return body


def build_url(endpoint_key: str, **params: str) -> str:
    """Build the request URL for a hard-coded endpoint template.

    For GET endpoints the parameter values are URL-encoded and substituted
    into the template. For POST endpoints the URL is fixed (the values travel
    in a JSON body built by the outbound request layer) — parameter *names*
    are still validated here so a caller cannot sneak in an unexpected field.

    Unknown parameter names and (for GET) missing required parameters raise
    :class:`EgressBlockedError` — the allowlist is enforced before any
    request exists.
    """
    template = ALLOWED_ENDPOINTS.get(endpoint_key)
    if template is None:
        raise EgressBlockedError(f"unknown endpoint key: {endpoint_key!r}")
    unknown = set(params) - set(template.allowed_params)
    if unknown:
        raise EgressBlockedError(
            f"parameters not in the endpoint template {endpoint_key}: "
            f"{sorted(unknown)}"
        )
    if template.method == "GET":
        try:
            return template.url_template.format(
                **{key: urllib.parse.quote(value, safe="") for key, value in params.items()}
            )
        except KeyError as exc:
            raise EgressBlockedError(
                f"missing required parameter {exc.args[0]!r} for endpoint {endpoint_key}"
            ) from exc
    # POST: the URL carries no caller data. Validate that the template really
    # is fixed (no placeholders that would silently drop a value) and return
    # it as-is; the body is assembled separately by the outbound layer.
    if "{" in template.url_template or "}" in template.url_template:
        raise EgressBlockedError(
            f"POST endpoint {endpoint_key} must have a fixed URL with no "
            f"placeholders; template contains placeholders"
        )
    return template.url_template


class _GuardedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-validate scheme and host on every redirect hop."""

    def __init__(self, allowed_netlocs: frozenset[str]):
        super().__init__()
        self._allowed_netlocs = allowed_netlocs
        self.redirect_count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.redirect_count += 1
        if self.redirect_count > _MAX_REDIRECTS:
            raise EgressBlockedError(f"too many redirects (>{_MAX_REDIRECTS})")
        method = req.get_method()
        if method != "GET":
            # Non-GET redirects have inconsistent method+body semantics:
            # 301/302/303 downgrade POST to GET and drop the body; 307/308
            # preserve them but older Python versions did not. Rather than
            # silently lose a body or re-POST to a re-checked host, refuse
            # outright. OSV's fixed URL does not redirect in practice, so this
            # only blocks the silent-failure path, not the normal one.
            raise EgressBlockedError(
                f"redirect on a {method} request blocked: non-GET redirects "
                f"have inconsistent method/body semantics (301/302 drop the "
                f"body, 307/308 keep it); refusing to avoid silent body loss"
            )
        parsed = urllib.parse.urlparse(newurl)
        if parsed.scheme != "https":
            raise EgressBlockedError(f"redirect to non-https target blocked: {newurl}")
        if parsed.netloc not in self._allowed_netlocs:
            raise EgressBlockedError(
                f"redirect to non-allowlisted host blocked: {parsed.netloc}"
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_url(
    endpoint_key: str,
    *,
    extra_headers: dict[str, str] | None = None,
    timeout: float = _TIMEOUT_SECONDS,
    **params: str,
) -> HttpResult:
    """Run one GET through the gate + allowlist and return the result.

    Raises :class:`GateClosedError` while the gate is closed (nothing reaches
    the network), :class:`EgressBlockedError` on allowlist violations (including
    an attempt to fetch a POST endpoint, which must go through the outbound
    request layer), and :class:`OutboundError` on network-level failures. HTTP
    error statuses (4xx/5xx) are returned as :class:`HttpResult` so the caller
    can classify them (e.g. 429 -> provider rate limit -> circuit breaker).
    """
    assert_gate_open()
    template = ALLOWED_ENDPOINTS.get(endpoint_key)
    if template is None:
        raise EgressBlockedError(f"unknown endpoint key: {endpoint_key!r}")
    if template.method != "GET":
        raise EgressBlockedError(
            f"endpoint {endpoint_key} uses method={template.method}; fetch_url "
            f"only supports GET. POST endpoints must go through the outbound "
            f"request layer."
        )
    url = build_url(endpoint_key, **params)

    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "application/json, image/svg+xml;q=0.9, */*;q=0.1",
    }
    if extra_headers:
        headers.update(extra_headers)

    redirect_handler = _GuardedRedirectHandler(_ALLOWED_NETLOCS)
    # ProxyHandler({}) disables environment proxies so outbound traffic uses
    # a deterministic egress path. Document this; it also means corporate
    # proxy environments need a direct egress route.
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        redirect_handler,
    )
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with opener.open(request, timeout=timeout) as response:
            return HttpResult(
                url=response.geturl(),
                status=int(response.status),
                headers={str(k).lower(): str(v) for k, v in response.headers.items()},
                body=_read_capped(response.read, response.geturl()),
                redirects=redirect_handler.redirect_count,
            )
    except urllib.error.HTTPError as exc:
        return HttpResult(
            url=exc.geturl(),
            status=int(exc.code),
            headers={str(k).lower(): str(v) for k, v in exc.headers.items()},
            body=_read_capped(exc.read, exc.geturl()),
            redirects=redirect_handler.redirect_count,
        )
    except EgressBlockedError:
        raise
    except urllib.error.URLError as exc:
        raise OutboundError(f"request failed: {exc.reason}") from exc


# ---------------------------------------------------------------------------
# Intent-abstraction layer (outbound request construction)
#
# Design principle (docs/ideal-alignment-assessment.md §1): the request is
# built from a *whitelisted action + a user-authorized, format-constrained
# target* — never from chat content. Chat content does not appear in the
# OutboundRequest type at all, so it cannot leak into an outbound request by
# construction. The "rule engine" here only checks that the action is on the
# whitelist and that the target matches a rigid format; it does not need to
# (and must not) read chat content to decide what to send.
# ---------------------------------------------------------------------------

# Whitelisted actions, each bound to an endpoint and a target *kind* that
# dictates the target's format. Adding an action means adding it here AND to
# ALLOWED_ENDPOINTS — there is no way to reach the network with an action that
# is not in both.
_ACTION_TO_ENDPOINT: dict[str, tuple[str, str]] = {
    "github_repo_metadata": ("github.repo", "repo"),
    "github_commits": ("github.commits", "repo"),
    "osv_vulnerabilities": ("osv.query", "package"),
}
ALLOWED_ACTIONS: frozenset[str] = frozenset(_ACTION_TO_ENDPOINT)

# owner/repo: GitHub allows [A-Za-z0-9._-]; the "/" separates exactly once.
_REPO_TARGET_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
# OSV ecosystems we accept in a package target (ecosystem:name[:version]).
# Not the full OSV list on purpose — only the ecosystems we actually query.
_OSV_ECOSYSTEMS: frozenset[str] = frozenset({
    "PyPI", "npm", "Go", "Maven", "NuGet", "RubyGems", "Cargo", "Hex", "Pub",
})
# Package name / version format constraints. These are an outbound-quota and
# request-shape guard, not an injection defense (OSV is a read-only POST whose
# body never enters the URL) — but a 100KB "name" would still waste an
# outbound slot and could produce a malformed request, so bound it up front.
_PACKAGE_NAME_RE = re.compile(r"^[A-Za-z0-9._/@-]{1,128}$")
_PACKAGE_VERSION_RE = re.compile(r"^[A-Za-z0-9.+~-]{1,64}$")


@dataclasses.dataclass(frozen=True)
class OutboundRequest:
    """An outbound request built from intent, not from chat content.

    The only two fields are ``action`` (a whitelisted action key) and
    ``target`` (a user-authorized, format-constrained identifier). There is
    deliberately **no field for chat content, message text, speaker names, or
    timestamps** — so the request-construction input set cannot carry raw
    chat data even if a caller tried to pass it. This is a structural
    guarantee, not a rule-engine "please don't".
    """

    action: str
    target: str


def _validate_repo_target(target: str) -> None:
    if not _REPO_TARGET_RE.match(target):
        raise EgressBlockedError(
            f"repo target must match 'owner/repo' (alphanumerics, ., _, -): {target!r}"
        )


def _validate_package_target(target: str) -> None:
    parts = target.split(":")
    if len(parts) < 2 or len(parts) > 3:
        raise EgressBlockedError(
            f"package target must be 'ecosystem:name[:version]': {target!r}"
        )
    ecosystem, name = parts[0], parts[1]
    if ecosystem not in _OSV_ECOSYSTEMS:
        raise EgressBlockedError(
            f"unknown ecosystem {ecosystem!r}; expected one of {sorted(_OSV_ECOSYSTEMS)}"
        )
    if not _PACKAGE_NAME_RE.match(name):
        raise EgressBlockedError(
            f"package name must be 1-128 chars of [A-Za-z0-9._/@-]: {name!r}"
        )
    if len(parts) == 3:
        version = parts[2]
        if not _PACKAGE_VERSION_RE.match(version):
            raise EgressBlockedError(
                f"version must be 1-64 chars of [A-Za-z0-9.+~-]: {version!r}"
            )


def build_outbound_request(action: str, target: str) -> OutboundRequest:
    """Construct an :class:`OutboundRequest` from a whitelisted action + target.

    The action must be in :data:`ALLOWED_ACTIONS`; the target must match the
    format dictated by the action's target kind (``repo`` → ``owner/repo``,
    ``package`` → ``ecosystem:name[:version]``). Anything else raises
    :class:`EgressBlockedError` before any request exists.

    There is no parameter for chat content — by construction.
    """
    if action not in _ACTION_TO_ENDPOINT:
        raise EgressBlockedError(
            f"action not in whitelist {sorted(ALLOWED_ACTIONS)}: {action!r}"
        )
    _, target_kind = _ACTION_TO_ENDPOINT[action]
    if target_kind == "repo":
        _validate_repo_target(target)
    elif target_kind == "package":
        _validate_package_target(target)
    else:  # pragma: no cover — defensive; every action maps to a known kind
        raise EgressBlockedError(f"unknown target kind for action {action!r}")
    return OutboundRequest(action=action, target=target)


def resolve_outbound(req: OutboundRequest) -> tuple[str, dict[str, str]]:
    """Map an :class:`OutboundRequest` to ``(endpoint_key, params)``.

    This is the only place a target string is decomposed into endpoint
    parameters; the decomposition mirrors the format validated at construction
    time, so a well-formed ``OutboundRequest`` always resolves cleanly.
    """
    endpoint_key, target_kind = _ACTION_TO_ENDPOINT[req.action]
    if target_kind == "repo":
        owner, repo = req.target.split("/", 1)
        return endpoint_key, {"owner": owner, "repo": repo}
    # package
    parts = req.target.split(":")
    params: dict[str, str] = {"ecosystem": parts[0], "name": parts[1]}
    if len(parts) == 3:
        params["version"] = parts[2]
    return endpoint_key, params


def _build_post_body(endpoint_key: str, params: dict[str, str]) -> bytes:
    """Build the JSON body for a POST endpoint from its validated params."""
    if endpoint_key == "osv.query":
        doc: dict[str, object] = {
            "package": {"ecosystem": params["ecosystem"], "name": params["name"]}
        }
        if params.get("version"):
            doc["version"] = params["version"]
        return json.dumps(doc).encode("utf-8")
    raise EgressBlockedError(f"no body builder for POST endpoint {endpoint_key!r}")


def execute_outbound(
    req: OutboundRequest,
    *,
    extra_headers: dict[str, str] | None = None,
    timeout: float = _TIMEOUT_SECONDS,
) -> HttpResult:
    """Run an :class:`OutboundRequest` through the gate + allowlist.

    GET actions reuse :func:`fetch_url`; POST actions build a JSON body from
    the validated params and POST it to the endpoint's fixed URL, re-checking
    scheme and host on every redirect hop just like GET. Raises
    :class:`GateClosedError` while the gate is closed.
    """
    endpoint_key, params = resolve_outbound(req)
    template = ALLOWED_ENDPOINTS[endpoint_key]
    if template.method == "GET":
        return fetch_url(endpoint_key, extra_headers=extra_headers, timeout=timeout, **params)

    # POST
    assert_gate_open()
    url = build_url(endpoint_key, **params)
    body = _build_post_body(endpoint_key, params)
    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)

    redirect_handler = _GuardedRedirectHandler(_ALLOWED_NETLOCS)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        redirect_handler,
    )
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with opener.open(request, timeout=timeout) as response:
            return HttpResult(
                url=response.geturl(),
                status=int(response.status),
                headers={str(k).lower(): str(v) for k, v in response.headers.items()},
                body=_read_capped(response.read, response.geturl()),
                redirects=redirect_handler.redirect_count,
            )
    except urllib.error.HTTPError as exc:
        return HttpResult(
            url=exc.geturl(),
            status=int(exc.code),
            headers={str(k).lower(): str(v) for k, v in exc.headers.items()},
            body=_read_capped(exc.read, exc.geturl()),
            redirects=redirect_handler.redirect_count,
        )
    except EgressBlockedError:
        raise
    except urllib.error.URLError as exc:
        raise OutboundError(f"request failed: {exc.reason}") from exc
