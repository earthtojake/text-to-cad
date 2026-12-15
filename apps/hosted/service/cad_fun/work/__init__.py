"""The CAD functions: what runs a task (``tasks``) -- a build of a model from its code, and the command's verbs on a
document -- in the one container image that holds the ``cad`` package and what a model imports.

``function`` is the two Lambda entries (``build`` and ``read``: the same image, each its own memory and time), ``build``
a build and ``read`` a verb, ``runs`` the scratch folder a run works in and every process it starts (marked, so a run
that is stopped leaves none), and ``build_program`` the program a build runs where the installed ``cad`` has no
``cad build`` yet. Each function serves one account for its instance's whole life (the stack isolates it by tenant,
the account), in a network with no route out but to the stack's bucket and tables.
"""
