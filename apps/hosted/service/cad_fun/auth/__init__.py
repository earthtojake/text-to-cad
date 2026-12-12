"""Signing in, and the account: sign-in's routes and their wire, over DynamoDB.

``routes.Auth`` is the whole of it: its routes (``Auth.answers``), who is asking (``Auth.ask``, the three ways of
``who.Credentials``), and the session's renewal as each answer goes out (``Auth.renewal``). Its parts: ``accounts``
(an account, the identities that sign in to it, its name and its username; ``usernames`` says what a username is), ``sessions`` (the browser's cookie), ``signin`` (GitHub, Google
and email codes), ``device`` (the device flow ``cad login`` uses), ``tokens`` (personal tokens), ``provider`` (the
OAuth authorization server), ``pages`` (the pages it shows), ``frame`` (the site's frame those pages wear, written
by the site's build), ``store`` (its tables), ``settings`` (its secrets, from SSM, its mailer and its client of other
sites) and ``basics`` (what all of them share).
"""
