#!/usr/bin/env python3
"""Unit tests for bridge.py. No network and no worker: python3 -m unittest"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import bridge

WORKER = {"model": "opus", "allowed_models": ["opus", "sonnet", "fable"]}


def block(kind, text, **extra):
    return {"id": "b", "type": kind, kind: {"rich_text": [{"plain_text": text}]}, **extra}


class PickModel(unittest.TestCase):
    def test_default_without_a_line(self):
        self.assertEqual(bridge.pick_model(WORKER, "Fix the data model: add a field.", ""), ("opus", ""))

    def test_allowed_model_in_any_case(self):
        self.assertEqual(bridge.pick_model(WORKER, "Do it.\n- MODEL: Sonnet.\n", ""), ("sonnet", ""))
        self.assertEqual(bridge.pick_model(WORKER, "**Model:** fable", ""), ("fable", ""))

    def test_notes_property_and_first_match(self):
        self.assertEqual(bridge.pick_model(WORKER, "no line here", "Model: fable"), ("fable", ""))
        self.assertEqual(bridge.pick_model(WORKER, "Model: sonnet\nModel: fable", "Model: opus"), ("sonnet", ""))

    def test_model_not_on_the_list(self):
        model, note = bridge.pick_model(WORKER, "model: haiku", "")
        self.assertEqual(model, "opus")
        self.assertIn("haiku", note)
        self.assertNotIn("\n", note)

    def test_only_the_default_without_a_list(self):
        model, note = bridge.pick_model({"model": "opus"}, "Model: sonnet")
        self.assertEqual(model, "opus")
        self.assertTrue(note)


class BodyText(unittest.TestCase):
    def test_own_notes_can_be_left_out(self):
        notion = bridge.Notion("token", {})
        blocks = [block("callout", f"{bridge.NOTE_PREFIX} report\nModel: fable"),
                  block("paragraph", "Model: sonnet")]
        notion.call = lambda method, path, body=None: {"results": blocks, "has_more": False}
        self.assertIn("fable", notion.body_text("page"))
        self.assertEqual(notion.body_text("page", skip_notes=True), "Model: sonnet")


class LongText(unittest.TestCase):
    def test_pieces_join_back_and_break_between_words(self):
        text = ("word " * 30 + "\n\n") * 40 + "x" * 5000
        pieces = bridge.split_text(text)
        self.assertEqual("".join(pieces), text)
        self.assertLessEqual(max(map(len, pieces)), bridge.CHUNK)
        self.assertTrue(pieces[0].endswith("\n\n"))
        self.assertEqual(bridge.split_text(""), [])

    def test_clip_says_where_the_rest_is(self):
        self.assertEqual(bridge.clip("short", 100, "/log"), "short")
        cut = bridge.clip("line of text\n" * 9000, bridge.REPORT_CAP, "/state/task.log")
        self.assertLessEqual(len(cut), bridge.REPORT_CAP)
        self.assertIn("Report cut here", cut)
        self.assertIn("/state/task.log", cut)

    def test_pull_request_body_fits_github(self):
        body = bridge.pr_text("h" * 4000, "r" * 90000, "t" * 3100, "/log")
        self.assertLessEqual(len(body), bridge.GITHUB_BODY_CAP)
        self.assertTrue(body.endswith("t" * 3100))

    def test_the_whole_report_reaches_the_page(self):
        report = "line of text\n" * 4000  # 52,000 characters
        for can_comment in (True, False):
            notion = bridge.Notion("token", {})
            notion._can_comment = can_comment
            sent = []
            notion.call = lambda method, path, body=None: sent.append(body)
            notion.comment("page", report)
            if can_comment:
                items = [item for body in sent for item in body["rich_text"]]
            else:
                items = [item for body in sent for b in body["children"] for item in b["callout"]["rich_text"]]
            written = "".join(item["text"]["content"] for item in items)
            self.assertTrue(written.endswith(report))
            self.assertLessEqual(max(len(item["text"]["content"]) for item in items), 2000)

    def test_many_pieces_become_many_blocks_and_calls(self):
        notion = bridge.Notion("token", {})
        notion._can_comment = False
        sent = []
        notion.call = lambda method, path, body=None: sent.append(body["children"])
        with mock.patch.object(bridge, "BATCH", 2):
            notion.comment("page", "a" * (bridge.CHUNK * 9))
        self.assertEqual([len(blocks) for blocks in sent], [2, 2, 1])
        for block_sent in (b for blocks in sent for b in blocks):
            self.assertTrue(block_sent["callout"]["rich_text"][0]["text"]["content"].startswith(bridge.NOTE_PREFIX))


class Reviews(unittest.TestCase):
    PAGE = {"id": "task", "url": "https://notion.so/task",
            "properties": {"Name": {"type": "title", "title": [{"plain_text": "Compare hosts"}]}}}
    RESEARCH = {"reviews": {"designer": "the costs", "Claude": "again"}, "commits": 0,
                "pr_url": "", "preview_url": "", "how_to_test": ""}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(bridge, "STATE", Path(folder.name))
        patch.start()
        self.addCleanup(patch.stop)

    def notion(self):
        owners = {"type": "select", "select": {"options": [{"name": "designer"}, {"name": "Claude"}]}}
        cfg = {"assignee_property": "Owner", "assignee_value": "Claude", "status_property": "Status",
               "status_todo": "To do", "database_id": "db", "maintainer": "Maintainer"}
        notion = bridge.Notion("token", cfg)
        notion._schema = {"Name": {"type": "title"}, "Owner": owners, "Status": {"type": "status"}}
        self.sent = []
        notion.call = lambda method, path, body=None: self.sent.append(body) or {"id": "review"}
        return notion

    def test_research_task_asks_without_pull_request(self):
        self.assertTrue(bridge.wants_reviews("task", self.RESEARCH))
        self.assertEqual(bridge.request_reviews(self.notion(), self.PAGE, self.RESEARCH), ["designer"])
        text = str(self.sent[0]["children"])
        self.assertIn("no pull request and no preview", text)
        self.assertIn("https://notion.so/task", text)
        self.assertNotIn("(none)", text)

    def test_review_task_without_commits_opens_nothing(self):
        bridge.save_state(bridge.REVIEW_STATE, {"task": {"designer": "review"}})
        self.assertFalse(bridge.wants_reviews("review", self.RESEARCH))
        self.assertTrue(bridge.wants_reviews("review", {**self.RESEARCH, "commits": 1}))
        self.assertFalse(bridge.wants_reviews("task", {**self.RESEARCH, "reviews": {}}))


if __name__ == "__main__":
    unittest.main()
