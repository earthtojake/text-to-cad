"""A reading process that dies must not disable reads until restart: a document's reader that goes before it answers
is started again (``readers.ask``)."""

from __future__ import annotations

import unittest
from unittest import mock

from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them


class ReaderGoneTest(unittest.TestCase):
    """A document's reader that goes before it answers costs the request nothing: a reader is started again and asked
    once more, and where that one goes too, the caller reads the file itself (``readers.ask`` answers None)."""

    def lost_then(self, *answers):
        """``readers.reach`` handing out a reader that is lost mid-request, then one answering each of ``answers``."""
        from cad._engine.workers import WorkerLost

        class Reader:
            def __init__(self, answer):
                self.answer = answer

            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False

            def request(self, _message, _on_progress):
                if self.answer is None:
                    raise WorkerLost("the reader's door closed", "exited")
                return self.answer, b""

        made = iter([Reader(None), *(Reader(answer) for answer in answers)])
        return mock.patch("cad._engine.readers.reach", side_effect=lambda _path: next(made))

    def test_a_reader_lost_mid_request_is_replaced_and_asked_again(self):
        from cad._engine import readers

        with self.lost_then({"done": {"answered": True}}) as reach:
            self.assertEqual(readers.ask("model.xbf", {"op": "state"}), ({"done": {"answered": True}}, b""))
        self.assertEqual(reach.call_count, 2)

    def test_two_readers_lost_leave_the_read_to_the_caller(self):
        from cad._engine import readers

        with self.lost_then(None):
            self.assertIsNone(readers.ask("model.xbf", {"op": "state"}))
        self.assertIn("the reader went before it answered", readers.last_reason)


if __name__ == "__main__":
    unittest.main()
