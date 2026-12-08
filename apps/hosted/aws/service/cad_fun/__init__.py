"""cad-fun on AWS: the hosted service, the local viewer service's API over S3, DynamoDB and Lambda.

``app`` is the route table (the local service's routes, answered from the account's documents), ``storage`` what an
account holds and every change to it, ``who`` who is asking, ``auth`` signing in and the account (its routes go
before the route table's), and ``function`` the Lambda function that adapts an HTTP API's request (payload 2.0) into
the route table's and its answer back. ``docs/design/hosted.md`` says what
is built.
"""
