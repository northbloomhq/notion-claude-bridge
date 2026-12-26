#!/usr/bin/env python3
"""Unit tests for bridge.py. No network and no worker: python3 -m unittest"""
import unittest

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


if __name__ == "__main__":
    unittest.main()
