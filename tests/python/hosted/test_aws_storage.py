"""The hosted service's storage (apps/hosted/aws/service/cad_fun/storage.py): bytes by digest, a document's versions
committed with their change numbered in the account's feed, over the stand-ins for S3 and DynamoDB."""

from __future__ import annotations

import hashlib
import unittest

from tests.python.hosted.aws_service import BUCKET, TABLES, Service

from cad._engine.ids import is_id
from cad._viewer.document_files import together
from cad_fun.storage import Conflict, Missing, blob_key, item

STEP = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class BytesTest(unittest.TestCase):
    def test_bytes_are_kept_once_an_account_by_their_digest(self) -> None:
        service = Service()
        self.assertEqual(service.store.put_blob("alice", STEP), sha(STEP))
        self.assertEqual(service.store.put_blob("alice", STEP), sha(STEP))  # held already: not written again
        self.assertEqual(service.s3.puts, 1)
        self.assertIn((BUCKET, blob_key("alice", sha(STEP))), service.s3.objects)
        self.assertEqual(service.store.held("alice", sha(STEP)), len(STEP))
        self.assertIsNone(service.store.held("bob", sha(STEP)))  # nothing is shared between accounts
        self.assertEqual(service.store.missing("bob", [sha(STEP), sha(b"x"), sha(STEP)]), [sha(STEP), sha(b"x")])

    def test_a_link_reads_the_bytes_as_the_type_asked(self) -> None:
        service = Service()
        service.store.put_blob("alice", STEP)
        link = service.store.link("alice", sha(STEP), "model/step")
        self.assertEqual(service.s3.fetch(link), (STEP, "model/step"))
        with self.assertRaises(ValueError):
            service.store.link("alice", "../other", "model/step")


class CommitTest(unittest.TestCase):
    def test_a_new_document_is_its_files_and_their_version(self) -> None:
        service = Service()
        record = service.document("alice", {"parts/bracket.step": STEP})
        self.assertTrue(is_id(record["id"]))
        self.assertEqual((record["kind"], record["name"], record["account"]), ("step", "bracket.step", "alice"))
        self.assertEqual(record["files"], [{"name": "parts/bracket.step", "size": len(STEP), "version": sha(STEP)}])
        # The local service's formula: a digest of the files' names and versions.
        self.assertEqual(record["version"], together([("parts/bracket.step", None, sha(STEP))]))
        self.assertEqual(service.store.document(record["id"]), record)
        self.assertEqual((record["seq"], record["created"]), (1, record["updated"]))

    def test_every_change_is_numbered_in_the_accounts_feed(self) -> None:
        service = Service()
        first = service.document("alice", {"a.step": STEP})
        second = service.document("alice", {"b.stl": b"solid b\nendsolid b\n"})
        changed = service.document("alice", {"a.step": STEP + b"\n"}, document=first["id"], expect=first["version"])
        service.document("bob", {"c.step": STEP})
        self.assertEqual(changed["id"], first["id"])
        self.assertEqual(changed["created"], first["created"])
        self.assertNotEqual(changed["version"], first["version"])
        feed = service.store.changes("alice", 0)
        self.assertEqual([(each["seq"], each["document"], each["version"]) for each in feed],
                         [(1, first["id"], first["version"]), (2, second["id"], second["version"]),
                          (3, first["id"], changed["version"])])
        self.assertTrue(all(each["places"] == ["recents"] for each in feed))
        self.assertEqual([each["seq"] for each in service.store.changes("alice", 2)], [3])
        self.assertEqual(service.store.changes("alice", 3), [])
        self.assertEqual(service.store.feed("alice")["seq"], 3)
        self.assertEqual(service.store.feed("bob")["seq"], 1)
        self.assertNotEqual(service.store.feed("alice")["epoch"], service.store.feed("bob")["epoch"])
        self.assertEqual(service.store.feed("carol"), {"epoch": None, "seq": 0})
        # Kept FEED_DAYS: the table's TTL.
        self.assertEqual(feed[0]["expires"], int(feed[0]["at"]) + 30 * 86400)

    def test_an_accounts_documents_are_listed_the_last_changed_first(self) -> None:
        service = Service()
        made = [service.document("alice", {f"part-{index}.step": STEP + bytes([index])}) for index in range(5)]
        service.document("bob", {"other.step": STEP})
        service.document("alice", {"part-1.step": STEP}, document=made[1]["id"])
        listed, more = service.store.documents("alice", 3)
        self.assertEqual([each["id"] for each in listed], [made[1]["id"], made[4]["id"], made[3]["id"]])
        self.assertTrue(more)
        listed, more = service.store.documents("alice", 5)
        self.assertEqual(len(listed), 5)
        self.assertFalse(more)

    def test_a_commit_names_bytes_held_and_files_of_a_document(self) -> None:
        service = Service()
        held = service.store.put_blob("alice", STEP)
        with self.assertRaises(Missing) as missing:
            service.store.commit("alice", [("a.step", held), ("b.step", sha(b"b")), ("c.step", sha(b"b"))])
        self.assertEqual(missing.exception.shas, [sha(b"b")])
        for files, refused in (([], "at least one file"), ([("a.step", held), ("a.step", held)], "once"),
                               ([("notes.txt", held)], "no document"), ([("../a.step", held)], "no file's name"),
                               ([("/a.step", held)], "no file's name"), ([("-a.step", held)], "no file's name"),
                               ([("a.step", "ABC")], "no SHA-256")):
            with self.subTest(files=files), self.assertRaisesRegex(ValueError, refused):
                service.store.commit("alice", files)
        self.assertEqual(service.store.feed("alice")["seq"], 0)  # nothing refused was written

    def test_a_version_of_a_document_changed_since_or_of_another_account_is_refused(self) -> None:
        service = Service()
        record = service.document("alice", {"a.step": STEP})
        held = service.store.put_blob("alice", STEP + b"2")
        with self.assertRaises(Conflict):
            service.store.commit("alice", [("a.step", held)], document=record["id"], expect="0" * 16)
        service.store.put_blob("bob", STEP)
        with self.assertRaises(LookupError):
            service.store.commit("bob", [("a.step", sha(STEP))], document=record["id"])

        # Another version committed between this commit's read and its write.
        def meanwhile(_items) -> None:
            service.document("alice", {"a.step": STEP + b"3"}, document=record["id"])

        service.dynamodb.before_transaction = meanwhile
        with self.assertRaises(Conflict):
            service.store.commit("alice", [("a.step", held)], document=record["id"])
        self.assertEqual(service.store.feed("alice")["seq"], 2)

    def test_two_commits_of_one_account_take_turns(self) -> None:
        service = Service()
        service.document("alice", {"a.step": STEP})

        def meanwhile(_items) -> None:  # another document of the account, which takes the next number first
            service.document("alice", {"b.step": STEP + b"b"})

        service.dynamodb.before_transaction = meanwhile
        third = service.document("alice", {"c.step": STEP + b"c"})
        self.assertEqual(third["seq"], 3)
        self.assertEqual([each["seq"] for each in service.store.changes("alice", 0)], [1, 2, 3])

    def test_two_first_commits_of_one_name_make_one_document(self) -> None:
        service = Service()
        held = service.store.put_blob("alice", STEP)
        made = []

        def meanwhile(_items) -> None:  # another commit of the name, which claims it first
            made.append(service.store.commit("alice", [("a.step", held)], location="parts/a.step"))

        service.dynamodb.before_transaction = meanwhile
        second = service.document("alice", {"a.step": STEP + b"2"}, location="parts/a.step")
        self.assertEqual(second["id"], made[0]["id"])
        self.assertEqual(second["location"], "parts/a.step")
        self.assertEqual(service.store.claimed("alice", "parts/a.step"), second["id"])
        self.assertIsNone(service.store.claimed("bob", "parts/a.step"))
        found, _more = service.store.documents("alice", 10)
        self.assertEqual([each["id"] for each in found], [second["id"]])  # the name's claim is never listed

    def test_a_change_and_a_delete_are_numbered_and_a_deleted_documents_name_is_free(self) -> None:
        service = Service()
        record = service.document("alice", {"a.step": STEP}, location="a.step")
        changed = service.store.change("alice", record["id"], {"shared": True}, ["recents"])
        self.assertEqual((changed["shared"], changed["version"], changed["seq"]), (True, record["version"], 2))
        with self.assertRaises(LookupError):
            service.store.change("bob", record["id"], {"shared": False}, ["recents"])
        service.store.delete("alice", record["id"])
        self.assertIsNone(service.store.document(record["id"]))
        self.assertIsNone(service.store.claimed("alice", "a.step"))
        gone = service.store.changes("alice", 0)[-1]
        self.assertEqual((gone["seq"], gone["document"], gone.get("version")), (3, record["id"], None))
        with self.assertRaises(LookupError):
            service.store.delete("alice", record["id"])
        again = service.document("alice", {"b.step": STEP}, location="a.step")
        self.assertNotEqual(again["id"], record["id"])
        self.assertEqual(service.store.claimed("alice", "a.step"), again["id"])

    def test_a_starred_document_moves_both_places(self) -> None:
        service = Service()
        record = service.document("alice", {"a.step": STEP})
        stored = service.dynamodb.items[TABLES.documents]
        key = next(iter(stored))
        stored[key] = {**stored[key], **item({"starred": True})}
        service.document("alice", {"a.step": STEP + b"\n"}, document=record["id"])
        self.assertEqual(service.store.changes("alice", 1)[0]["places"], ["recents", "starred"])
        self.assertTrue(service.store.document(record["id"])["starred"])


if __name__ == "__main__":
    unittest.main()
