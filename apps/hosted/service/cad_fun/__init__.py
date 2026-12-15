"""cad-fun on AWS: the hosted service, the API a viewer's page speaks over S3, DynamoDB and Lambda.

``app`` is the service's app (the API's one route table, cad's, answered from the account's documents by
``backend``, this service's backend, with who is asking and the page's addresses), ``storage`` what an
account holds and every change to it, ``who`` who is asking, ``auth`` signing in and the account (its routes go
before the route table's), and ``function`` the Lambda function that adapts an HTTP API's request (payload 2.0) into
the route table's and its answer back. ``events`` reads what changed of what a reader names from the account's feed,
``event_socket`` is ``/api/events`` as a WebSocket (the function an API Gateway WebSocket API calls) and
``publisher`` the function the feed's stream calls, which says each change to the sockets that watch it.
``docs/design/hosted.md`` says what is built.
"""
