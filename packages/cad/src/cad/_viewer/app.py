"""The installation's HTTP application: document routes and the one viewer page.

One engine serves one page, at its origin. Every document is addressed by path, ``/p/<id>``
(``cad._engine.ids``): a model's id, or a file's once a launcher or the page registers it. The
home is ``/``: the projects a person opened (``projects.py``) and the standalone documents. A
launch's folder (``launch``'s ``start``) resolves only the relative files and folders it names. There
are no page sessions and no per-launch folders.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import os
import secrets
import threading
import time
from urllib.parse import urlencode

from .scanner import to_posix_path
from .http_app import CadApp, host_is_allowed
from .pages import document_page
from .projects import Projects, locate


# The page's credentials all come from the user's one token (``engines/token``, read at the start:
# ``cad._viewer.service.bind``), which only the user's own clients present, as a Bearer header: the
# door hands it to them. Every URL a launch prints or opens carries a link instead,
# ``?token=<expires>.<mac>``, good until the token is rotated, as a Jupyter server's URL token lasts until
# it is revoked: its expiry is one fixed instant (``LINK_EXPIRES``), so the link of one token is the same
# text every time it is printed, on any port, after any restart (``link``), and a browser that opens one is given
# the session cookie, ``<expires>.<mac>`` too, good for 30 days from its last use, which renews it
# (``SESSION_SECONDS``, ``EngineApp._admitted``). The link stays in the page's address, which the page
# gives one where it has none (``GET /api/local/link``), so the address copied into another browser on this machine
# opens the same page; it never leaves in a Referer (every page is sent ``Referrer-Policy:
# no-referrer``). A mac is the token's HMAC of the credential's kind and expiry, so each is checked by
# recomputing it: no engine keeps a session, every engine of this user -- on any port, of any
# installation, after any restart -- admits what another issued, and ``cad server --rotate-token`` ends
# every link and session at once. The cookie is named for the token too (``EngineApp.cookie``): one
# name on every port of the host, while another user's engine, or one with a rotated token, reads a
# name of its own and never sees, refuses or replaces this one.
# A link lasts until ``cad server --rotate-token``. The signed ``<expires>.<mac>`` form is kept (links are
# read across releases, and a server of any release admits one by its mac and an expiry still ahead), its
# expiry the first second of the year 3000 (UTC): the same for every link, later than the "then plus a
# hundred years" earlier releases signed, and well inside what every reader holds (Python's ``datetime``
# ends with the year 9999, and the last second of that year fails as a local time east of UTC; a
# JavaScript number holds this one exactly). ``standing`` reads every expiry as before.
LINK_EXPIRES = 32503680000
SESSION_SECONDS = 30 * 24 * 60 * 60


def _mac(master, message):
    digest = hmac.new(master.encode('utf-8'), message.encode('utf-8', 'surrogateescape'), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')


def _signed(master, kind, expires):
    return f'{expires}.{_mac(master, f"{kind} {expires}")}'


def sign(master, kind, seconds, now=None):
    """A ``kind`` credential (``link``, ``session``) of token ``master``, good for ``seconds``."""
    return _signed(master, kind, int(time.time() if now is None else now) + seconds)


def link_of(master):
    """The link of token ``master``: one text, whenever and wherever it is made, until the token is rotated."""
    return _signed(master, 'link', LINK_EXPIRES)


def standing(master, kind, value):
    """``'ok'`` for a ``kind`` credential ``master`` signed that is still good, ``'expired'`` for one
    past its time, None for anything else."""
    expires, _, mac = str(value).partition('.')
    if not mac or not hmac.compare_digest(mac.encode('utf-8', 'surrogateescape'),
                                          _mac(master, f'{kind} {expires}').encode('ascii')):
        return None
    return 'ok' if int(expires) > time.time() else 'expired'


# What a page load without a credential this engine admits is answered with (``EngineApp._refused``):
# a link past its day says so (``LINK_EXPIRED_PAGE``); any other -- none, or one the token never
# signed, from before ``cad server --rotate-token`` -- that this browser cannot open CAD yet
# (``TOKEN_NEEDED_PAGE``). Each speaks to a person and names the one thing to do: no command.
_PAGE_HEAD = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1"><title>CAD</title>'
    '<style>body{font:15px/1.5 system-ui,sans-serif;max-width:32rem;margin:15vh auto;padding:0 1rem}</style>'
    '</head><body>'
)
_ASK_AGAIN = '<p>Ask your agent to open the model again, then use the new link.</p></body></html>\n'
LINK_EXPIRED_PAGE = (_PAGE_HEAD + '<h1>This CAD link has expired.</h1>' + _ASK_AGAIN).encode('utf-8')
TOKEN_NEEDED_PAGE = (_PAGE_HEAD + "<h1>This browser can't open CAD yet.</h1>" + _ASK_AGAIN).encode('utf-8')


def _navigation(request):
    """A browser's page load (a document, or HTML asked for) of a page, never a route of the engine."""
    return (request.header('sec-fetch-dest') == 'document' or 'text/html' in request.header('accept')) \
        and request.method == 'GET' and not request.path.startswith('/api/') and request.path not in ('/mcp', '/app')


def bounce_page(location):
    """A page of this origin that navigates to ``location`` (a path of it), with no script."""
    target = html.escape(location, quote=True)
    return ('<!doctype html><html><head><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            f'<meta http-equiv="refresh" content="0;url={target}"><title>CAD</title></head>'
            f'<body><a href="{target}">Open CAD</a></body></html>\n').encode('utf-8')


class EngineApp:
    def __init__(self, server, host, *, session_factory=None):
        self.server, self.host = server, host
        # The installation's page token, the same at every start (``service.bind``), else one of its own.
        self.token = getattr(server, 'token', None) or secrets.token_urlsafe(32)
        self.cookie = 'cad-' + _mac(self.token, 'cookie')[:12]
        self.lock = threading.RLock()
        self.active_requests = 0
        self._default = None
        # Whether the browser page reached the one router (a page's request, a launch): the MCP sessions' requests
        # are served by it too (``mcp/http.py``), and are no page.
        self._paged = False
        self._mcp = None
        self.session_factory = session_factory
        # Told as an agent's tool call ends (``mcp.http.Sessions``): the viewer service stamps the end of a command
        # (``service.Service.stamp``). Nothing for an app of its own.
        self.worked = lambda: None
        from cad import __version__
        from cad._telemetry.recorder import Recorder
        # Each sender's own recorder, so a batch says who sent it (``cad._telemetry.recorder.PROCESSES``): the
        # CAD app's sessions (``mcp/http.py``) are the app's, the browser viewer's page the viewer's. The app's
        # client is the agent app a session's initialize names (``mcp/server.py``); the viewer's is the viewer
        # itself, of this version, shown in a browser -- the page's usage, told from the apps' by client.
        self.analytics = Recorder(process="app")
        self.viewer_analytics = Recorder(process="viewer")
        self.viewer_analytics.started(client={"name": "cad-viewer", "version": __version__}, presentation="browser")
        self.analytics.start()
        self.viewer_analytics.start()
        from cad._state.library import Library

        # The project folders an id is looked for in (``locate``).
        self.projects = Projects(Library())

    def locate(self, ident):
        """The path of the file of id ``ident`` (``projects.locate``), which the engine's server knows from
        then on; None for an id that names nothing. The server's ``locate``."""
        return locate(ident, self.server, self.projects.library, self.projects)

    def active(self):
        with self.lock:
            return self.active_requests > 0

    def working(self):
        """What an update's drain waits for here (``serve.Server.clients_working``): an agent's MCP call
        (``Sessions.working``). A page's or a view's own requests are not: each reconnects to the engine that follows,
        and a page's export is a read it asks again of the engine that follows."""
        return bool(self._mcp and self._mcp.working())

    def close(self):
        if self._mcp is not None:
            self._mcp.close()
        self.analytics.close()
        self.viewer_analytics.close()

    def hold_ended(self, holder):
        """An MCP server's hold on the engine gone (``Service.hold``): the sessions it opened end."""
        with self.lock:
            mcp = self._mcp
        if mcp is not None:
            mcp.release(holder)

    def endpoint(self):
        return {'ok': True, 'url': self.server.url, 'port': self.server.port, 'token': self.token}

    def retoken(self, token):
        """The user's page token replaced (``cad server --rotate-token``, ``service.Service.retoken``): taken at once,
        by every listener of this application. A link or a browser session the one before signed is refused from now
        on, and the session's cookie is another's name; an event socket it admitted closes before it says anything more
        (``Response.stands``)."""
        with self.lock:
            self.token = token
            self.cookie = 'cad-' + _mac(token, 'cookie')[:12]

    def link(self):
        """The link for a URL this engine prints or opens: the same text on every call, until the token is
        rotated (``link_of``)."""
        return link_of(self.token)

    def fresh_link(self):
        """``GET /api/local/link``: a link for the page's own address (``link``), and when it expires."""
        link = self.link()
        return {'link': link, 'expires': int(link.partition('.')[0])}

    def launch(self, options):
        """A launch of the one page (``cad viewer``, a text-only host's link, the dev client's
        ``--api-only``): each file it names (``files``: on-disk CAD files, a relative one read from its
        folder, ``start``) is registered, known to the library so that its page outlives this engine, and given
        its page, ``/p/<id>``, and each
        folder it names is opened as a project (``projects``: ``{id, name, root, made, url}``, ``projects.py``), its ``url`` the
        home at that project. The launch's ``url`` is the first file's page, else the first project's, else the home's
        (``home``), each with the link (``link``), which ``token`` is too -- the user's token itself only for the dev
        client's ``--api-only``, whose proxy outlives a link."""
        from .main import Unopened, resolve_dist_dir
        start = os.path.abspath(options.get('start') or os.path.expanduser('~'))
        dist = '' if options.get('api_only') else resolve_dist_dir(options.get('dist') or '')
        if not options.get('api_only') and not dist:
            return {'failed': 'The viewer client is not built; build apps/web or install the cad wheel'}
        from .projects import Refused, project_root
        names = options.get('files') or []
        folders = [name for name in names if self.folder(name, start)]
        try:
            # A folder that is no project fails the launch before anything of it is registered or opened.
            roots = [project_root(self.named(name, start)) for name in folders]
        except Refused as refusal:
            return {'failed': f'{refusal}: {refusal.hint}', 'reason': 'invalid_argument'}
        try:
            documents = [self.document(name, start) for name in names if name not in folders]
        except ValueError as error:
            # With the ``cad`` command's reason for a FILE it does not open (``main.Unopened``), which the
            # launcher exits by.
            return {'failed': str(error), **({'reason': error.reason} if isinstance(error, Unopened) else {})}
        with self.lock:
            reused = self._paged
            self._paged = True
            app = self.default_app(dist or None)
            app.start = to_posix_path(start)
        projects = [self.project(app, root) for root in roots]
        link = self.link()
        for document in documents:
            document['url'] = f'{self.server.url}{document_page(document["id"])}?token={link}'
            # Known to the library (``Library.know``), so the link printed outlives this engine: one that starts
            # later finds the file by its entry (``CadApp._file_of``), though no page opened it. A library this
            # launch cannot write leaves the link this engine's alone: never a failed launch.
            try:
                app.library.know(document['file'])
            except OSError:
                pass
        for project in projects:
            # The page's own address for a project (``apps/web``'s ``fileParam.js``): the home at the project.
            project['url'] = f'{self.server.url}/?' + urlencode([('project', project['id']), ('token', link)])
        home = f'{self.server.url}/?token={link}'
        pages = [*documents, *projects]
        return {'ok': True, 'url': pages[0]['url'] if pages else home, 'home': home,
                'apiUrl': self.server.url, 'token': self.token if options.get('api_only') else link,
                'port': self.server.port, 'pid': os.getpid(),
                'start': app.start, 'documents': documents, 'projects': projects, 'action': 'reused' if reused else 'started'}

    @staticmethod
    def named(name, start):
        """The absolute path a launch's ``name`` names: read from ``start`` where it is relative, ``~`` the home folder."""
        return os.path.abspath(os.path.join(start, os.path.expanduser(name)))

    @classmethod
    def folder(cls, name, start):
        """Whether a launch's ``name`` is a folder."""
        return os.path.isdir(cls.named(name, start))

    @staticmethod
    def project(app, root):
        """The folder ``root`` (``projects.project_root``'s), opened as a project (``projects.Projects.add``):
        ``{id, name, root, made}``."""
        from .projects import public

        record, made = app.projects.add(root)
        found = public(record)
        return {'id': found['id'], 'name': found['name'], 'root': found['root'], 'made': made}

    def document(self, name, start):
        """A file a launch names, as ``{id, file}``: registered by its canonical path (its id derived from it),
        ``file`` that canonical path. ``Unopened`` (a ``ValueError``) for a FILE the viewer does not open
        (``main.unopened``, the rule the launcher refuses one by before it asks)."""
        from .main import Unopened, unopened

        refused = unopened(name, start)
        if refused is not None:
            raise Unopened(refused[1], refused[0])
        path = os.path.join(start, os.path.expanduser(name))
        ident = self.server.remember(path)
        # Its canonical path as the engine holds it: the system's own spelling (on
        # Windows its backslashes), the one a person or an agent names the file by.
        return {'id': ident, 'file': self.server.file_of(ident)}

    def sessions(self):
        page = [{'kind': 'viewer', 'start': self._default.start}] if self._paged and self._default is not None else []
        return page + ([] if self._mcp is None else self._mcp.listing())

    def default_app(self, dist=None):
        """The one router: the page's, made on its first request or launch, and every MCP session's, which each
        serves as its own caller (``http_app.Caller``); a launch's client build replaces the one it serves."""
        with self.lock:
            if self._default is None:
                from .main import resolve_dist_dir
                self._default = CadApp(self.server, host=self.host, port=self.server.port,
                                       dist_dir=dist or resolve_dist_dir(''))
                self._default.analytics = self.viewer_analytics  # the browser viewer's page
                self._default.page = True
                self._default.draws_pictures = True  # the home's pictures of what its pages show
                self._default.issue_link = self.fresh_link
            elif dist:
                self._default.dist_dir = os.path.abspath(dist)
            return self._default

    def handle(self, request, response):
        return self._handle(request, response)

    def _handle(self, request, response):
        # Nothing before the gates counts as use: a request refused for its Host or its token
        # neither keeps the engine from retiring nor counts as an active client.
        if not host_is_allowed(request.header('host'), self.host):
            return response.send_json(403, {'error': 'Host is not a local name'})
        # Read only this engine's cookie out of the header by hand. A stdlib SimpleCookie parse
        # is all-or-nothing: a sibling cookie another page on this host set (cookies are scoped by
        # host, not port) with a name or value it rejects would drop the whole jar, and the engine's
        # own valid cookie with it, turning a good request into a 403.
        token, saved = self.token, ''  # one token for every check: an admitted request stands while it does
        for pair in (request.header('cookie') or '').split(';'):
            name, _, value = pair.strip().partition('=')
            if name == self.cookie:
                saved = value.strip().strip('"')

        def named(value):  # the user's token, or a link it signed
            if value and secrets.compare_digest(str(value).encode('utf-8', 'surrogateescape'), token.encode()):
                return 'ok'
            return standing(token, 'link', value) if value else None

        # Any one credential suffices: a cookie the token never signed is not one, and never outranks
        # the link of the URL a launch just printed.
        bearer = request.header('authorization').removeprefix('Bearer ')
        linked = named(request.query.get('token', ''))
        offered = {named(bearer), linked}
        session = saved if saved and standing(token, 'session', saved) == 'ok' else ''
        if 'ok' not in offered and not session:
            return self._refused(request, response, 'expired' in offered)
        if 'ok' not in offered and request.header('sec-fetch-site') not in ('', 'same-origin', 'none'):
            # The cookie is sent to every port of this host, so a request it alone admits must come
            # from this engine's own pages (or be typed or opened by the person): the browser says
            # so in Sec-Fetch-Site, which a page cannot set. One without the header is a client's
            # that is not a browser, and is admitted as before. An old link followed from such a page
            # is asked again from this origin (``_refused``); any other page load is told why in its page.
            if 'expired' in offered or _navigation(request):
                return self._refused(request, response, 'expired' in offered)
            return response.send_json(403, {'error': 'cross-origin request refused'})
        # Admitted while the token stands: an event socket it opens closes once the token is replaced (``retoken``).
        response.stands = lambda: self.token == token
        with self.lock:
            self.active_requests += 1
        self.server.touch()
        try:
            return self._admitted(request, response, session, linked == 'ok')
        finally:
            with self.lock:
                self.active_requests -= 1
            self.server.touch()

    def _session_cookie(self):
        return ('set-cookie', f'{self.cookie}={sign(self.token, "session", SESSION_SECONDS)}; Path=/; '
                              f'Max-Age={SESSION_SECONDS}; HttpOnly; SameSite=Strict')

    def _admitted(self, request, response, session, linked=False):
        """A request past the Host and token gates: by a credential it names, else by its ``session``
        cookie's value. ``linked``: its URL carries a good link (or the token)."""
        if _navigation(request) or 'token' in request.query:
            # A page's address holds its link (the module's head), so the page never sends it on.
            response.also = (*response.also, ('referrer-policy', 'no-referrer'))
        if linked and request.method == 'GET':
            # A link opened is given a session and served as it is, the link left in the address: no
            # redirect, so a navigation from another site (the browser opened on a redirect file,
            # ``browser_open``) is admitted by its URL, and the page's own requests after it, of this
            # origin, carry the SameSite=Strict cookie it was just given. Every answer is no-store.
            response.also = (*response.also, self._session_cookie())
        elif session and (_navigation(request) or int(session.partition('.')[0]) < time.time() + SESSION_SECONDS - 86400):
            # Each page load renews it, and any request once it is a day old, so a tab left open
            # keeps it too: 30 days from the last use.
            response.also = (*response.also, self._session_cookie())
        if request.path == '/mcp' and self.session_factory is not None:
            return self.mcp().handle(request, response)
        self._paged = True
        return self.default_app().handle(request, response)

    def _refused(self, request, response, expired=False):
        """A request without a credential this engine admits: refused, 403, whatever it asks for -- a
        route, a page or an asset. A page load is told why in a static page of a few lines (no script,
        no asset, nothing of the person's), never raw JSON: a link past its day that it ``expired``
        (``LINK_EXPIRED_PAGE``), else that this browser cannot open CAD yet (``TOKEN_NEEDED_PAGE``). An
        expired link followed from another site is first asked again from this origin, so the browser
        sends the session it holds (SameSite=Strict withholds it from the other site's navigation),
        which admits it; a request with no link is never. Every other refusal is the JSON error."""
        if _navigation(request):
            if expired and 'token' in request.query and request.header('sec-fetch-site') in ('cross-site', 'same-site'):
                return response.send_bytes(200, bounce_page(request.path + '?' + urlencode(list(request.query))),
                                           'text/html; charset=utf-8', [('referrer-policy', 'no-referrer'),
                                           ('content-security-policy', "default-src 'none'; frame-ancestors 'self'")])
            return response.send_bytes(403, LINK_EXPIRED_PAGE if expired else TOKEN_NEEDED_PAGE,
                                       'text/html; charset=utf-8',
                                       [('referrer-policy', 'no-referrer'),
                                        ('content-security-policy',
                                         "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'")])
        return response.send_json(403, {'error': 'engine token required'})

    def mcp(self):
        with self.lock:
            if self._mcp is None:
                self._mcp = self.session_factory(self)
            return self._mcp
