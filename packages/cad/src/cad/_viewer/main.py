"""Open the viewer's page: the home, or each file named. It starts the viewer where none runs (one that cannot start
is said in one line).

The page is the viewer's one page. Each FILE (an on-disk CAD file, a relative one read from this folder, or a
link to a page of this viewer, the file it shows) is registered and printed as its page, ``/p/<id>``. A folder is
opened as a project, shown a folder at a time on the home, whose page is printed. Nothing is written to the folder.

A document's link (``https://cad.fun/p/<id>``) is a page of the remote's, not a file of this computer's: it is
printed and opened in the browser as it is (``_remote_pages``), and this computer's viewer is started only where a
file is named beside it, or nothing is."""
# A FILE that is not there, or that the viewer does not open -- a model's script among them -- is the
# command line's (the ``cad`` command's failure contract, ``cad._cli.errors``): refused
# here, before the engine is asked, as the engine refuses it (``unopened``).
from __future__ import annotations

import json
import os
import sys
import webbrowser

from cad._viewer import assets

DEFAULT_PROG = 'cad viewer'


def resolve_dist_dir(explicit: str) -> str:
    for candidate in (explicit, str(assets.viewer_dist_dir())):
        if candidate and os.path.isfile(os.path.join(candidate, 'index.html')):
            return os.path.abspath(candidate)
    return ''


class Unopened(ValueError):
    """A FILE a launch names that the viewer does not open (``unopened``), with the ``cad`` command's failure
    reason for it, which the engine's launch answers beside its words."""

    def __init__(self, words, reason):
        super().__init__(words)
        self.reason = reason


def unopened(name, start):
    """Why a launch's FILE ``name`` -- read from ``start`` when it is relative, as the engine reads it -- is no
    file the viewer opens, as ``(reason, words)`` (``cad._cli.errors.REASONS``), or None for one
    it opens, or a folder (a project's): a model's script (``part.py``, ``part.py::fn``), whose run makes its
    documents and prints each one's ``.xbf``, ``wrong_type``; a path that is not there, ``not_found``; a file of no
    type the viewer opens, ``wrong_type``. Which folder is no project (``projects.Refused``) is the engine's to
    say."""
    import shlex

    from .content_types import extension_of
    from .scanner import VIEWER_EXTENSIONS

    script = name.partition('::')[0]
    if script.lower().endswith('.py'):
        model = name if '::' in name else f'{script}::MODEL'
        return 'wrong_type', (f"{name} is a model's script, not a CAD file: `cad build {shlex.quote(model)}` builds "
                              "the model and prints its .xbf, and `cad viewer FILE.xbf` opens it")
    path = os.path.join(start, os.path.expanduser(name))
    if not os.path.exists(path):
        return 'not_found', f'no such file: {name}'
    if os.path.isdir(path):
        return None
    if extension_of(path) not in VIEWER_EXTENSIONS or not os.path.isfile(path):
        return 'wrong_type', f'no CAD file at {os.path.abspath(path)}'
    return None


def _here():
    """The folder this process runs in, or None once it has been deleted (a shell left in a folder removed under it):
    then a launch's relative FILE is read from nowhere, and the page's explorer starts at home."""
    try:
        return os.getcwd()
    except FileNotFoundError:
        return None


def _files_opened(parsed):
    """The check of a launch's FILEs before the engine is asked (``unopened``), each read from this folder; a link to
    a page of this computer's viewer is the file it shows from then on (``engine_verbs.linked``); a document's link
    is no file, and is set aside as the remote's page it is (``links``); a relative one where that folder has been
    deleted is not there (``not_found``), said so."""
    from cad._cli import remote
    from cad._cli.errors import Failure
    from cad._cli.engine_verbs import linked
    from cad._share import sharing

    parsed.links = [sharing.document_link(name)[0] for name in parsed.files if remote.names(name)]
    parsed.files = [linked(name) for name in parsed.files if not remote.names(name)]
    here = _here()
    for name in parsed.files:
        if here is None and not os.path.isabs(os.path.expanduser(name)):
            raise Failure(f'no such file: {name} (the current folder no longer exists)', 'not_found')
        refused = unopened(name, here or os.sep)
        if refused is not None:
            raise Failure(refused[1], refused[0])


def build_parser(prog=DEFAULT_PROG):
    """The parser of ``cad viewer``: its options, as the command reads them (``parse_args`` adds the check of
    its FILEs)."""
    from cad._cli.engine_verbs import _OWN_PAGE
    from cad._cli.parser import parser as command_parser

    parser = command_parser(prog=prog, description=__doc__)
    parser.add_argument('files', nargs='*', metavar='FILE',
                        help='a CAD file to open, its page /p/<id>' + _OWN_PAGE + "; or a document's link "
                             '(https://cad.fun/p/<id>): its page on cad.fun, opened in the browser as it is; a '
                             'folder opens as a project, on the home')
    parser.add_argument('--host', default=None, help='Pin the viewer\'s bind address; default loopback.')
    parser.add_argument('--port', type=int, default=None, help='Pin this installation’s viewer HTTP port.')
    parser.add_argument('--json', action='store_true', help='Print launch information without opening a browser.')
    parser.add_argument('--no-open', action='store_true', help='Print the URL without opening a browser.')
    parser.add_argument('--dist', default='', help='Built viewer client directory.')
    parser.add_argument('--api-only', action='store_true', help='Announce the viewer for a Vite frontend, without its client build.')
    return parser


def parse_args(argv=None, *, prog=DEFAULT_PROG):
    parser = build_parser(prog)
    parser.checks.append(_files_opened)
    options = vars(parser.parse_args(argv))
    if options['port'] is not None and not 0 <= options['port'] <= 65535:
        parser.error('--port must be between 0 and 65535')
    return options


def _remote_pages(links, options, prog):
    """Each document's link of a launch, a page of the remote's: printed (unless the launch's JSON says it) and
    opened in the browser, as a page of this viewer is."""
    for link in links:
        if not options['json']:
            print(link.view, flush=True)
        if not options['json'] and not options['no_open'] and not options['api_only']:
            from .browser_open import CannotOpen, open_page

            try:
                open_page(link.view, opener=webbrowser.open)
            except CannotOpen as error:
                print(f'{prog}: could not open a browser ({error}); open the URL above', file=sys.stderr)


def main(argv=None, *, prog=DEFAULT_PROG):
    from cad._engine.client import request, start
    options = parse_args(argv, prog=prog)
    links = options.pop('links', [])
    pages = [{'url': link.view, 'id': link.id, 'remote': link.origin} for link in links]
    if links and not options['files']:
        # Only pages of the remote's: nothing of this computer's is opened, and no viewer started for them.
        if options['json']:
            print(json.dumps({'ok': True, 'url': links[0].view, 'documents': pages}), flush=True)
        _remote_pages(links, options, prog)
        return 0
    options['start'] = _here()  # None: the engine's launch starts the explorer at home
    # The viewer first: started where none runs (``client.start``); one that cannot start (a sandbox's) is the one
    # line said, whether or not this computer has the viewer's client built.
    try:
        # this release's viewer: joined where it runs, another release's made way for (``make_way``); one started
        # here takes ``--port`` and ``--host`` as it starts, never first the bind its last run served pages on
        # (``service.main``)
        start(options['port'], options['host'])
    except OSError as error:
        return _failed(options, prog, error)
    if not options['api_only']:
        options['dist'] = resolve_dist_dir(options['dist'])
        if not options['dist']:
            return _failed(options, prog, ValueError('The viewer client is not built; build apps/web or install the '
                                                     'cad wheel'))
    from cad._cli.errors import REASONS, Failure

    try:
        answer = request({'op': 'viewer', **options})
        if not answer or 'failed' in answer:
            # The engine's refusal, with its reason where it gave one (a FILE it does not open: ``unopened``).
            reason = (answer or {}).get('reason')
            raise Failure(str((answer or {}).get('failed', 'the viewer did not answer')),
                          reason if reason in REASONS else 'failed')
    except (OSError, ValueError, Failure) as error:
        return _failed(options, prog, error)
    if options['json']:
        print(json.dumps({**answer, 'documents': [*(answer.get('documents') or []), *pages]} if pages else answer),
              flush=True)
    else:
        # The page of each file named, then of each folder opened as a project, a line each; the home's where
        # nothing was named.
        pages = [named['url'] for named in [*(answer.get('documents') or []), *(answer.get('projects') or [])]]
        for url in pages or [answer.get('home') or answer['url']]:
            print(url, flush=True)
    if not options['json'] and not options['no_open'] and not options['api_only']:
        from .browser_open import CannotOpen, open_page

        try:
            open_page(answer['url'], opener=webbrowser.open)  # a file of a redirect: no token in argv
        except CannotOpen as error:
            print(f'cad viewer: could not open a browser ({error}); open the URL above', file=sys.stderr)
    _remote_pages(links, options, prog)
    return 0


def _failed(options, prog, error):
    """A launch that failed, by the ``cad`` command's contract (``cad._cli.errors``): its
    words on stderr, or under ``--json`` its one JSON document on stdout; the exit status of its class either
    way (2 for a document the engine does not hold, 1 for a launch that failed)."""
    from cad._cli.errors import classify, write

    failure = classify(error)
    if options['json']:
        return write(failure, prog=prog, as_json=True)
    print(f'cad viewer: {failure}', file=sys.stderr)
    return failure.status
