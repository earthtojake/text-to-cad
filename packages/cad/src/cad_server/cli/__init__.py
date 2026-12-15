"""``python -m cad_server.cli.<type> <operation> ...`` (and ``python -m cad_server.cli ...``): how 0.11 and earlier
ran a command as a module, gone. Run so, this package says in one line what runs it now, as ``cad`` answers the same
spelling (``cad._cli._earlier``), and exits 2, running nothing; imported any other way, it holds nothing."""
import sys

PACKAGE = "cad_server.cli"


def answer(argv: list[str], rest: list[str]) -> int:
    """``python -m cad_server.cli[.<name>] <rest>`` answered (``argv``: the interpreter's own command line,
    ``sys.orig_argv``): the one line naming the command that does it now, and exit 2."""
    from cad._cli import _COMMANDS, _earlier, _hint

    module = next((word[2:] or (argv[at + 1] if at + 1 < len(argv) else "") for at, word in enumerate(argv)
                   if word.startswith("-m")), "")
    module = module if module.startswith(PACKAGE) else PACKAGE
    name = module[len(PACKAGE):].lstrip(".")
    words = [name, *rest] if name and name != "__main__" else list(rest)
    said = f"'python -m {module}' is gone"
    hint = _hint(words) if words else None
    if hint is not None:
        return _earlier(f"{said}, and {hint}", rest)
    if words and words[0] in _COMMANDS:
        return _earlier(f"{said}: it is 'cad {words[0]}' now; 'cad {words[0]} --help' says its options", rest)
    return _earlier(f"{said}: run the cad command; 'cad --help' lists the commands", rest)


# While Python looks for the module ``-m`` names, it has imported its packages and set ``sys.argv[0]`` to ``-m``.
if sys.argv[:1] == ["-m"]:
    sys.exit(answer(sys.orig_argv, sys.argv[1:]))
