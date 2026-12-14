"""Tests for running_style.py — parsing running styles from HKJC comments."""
from __future__ import annotations

import pytest
from src.hkjc_agent.running_style import parse_running_style


class TestParseRunningStyle:
    """Test extraction of running style from HKJC running comments."""

    def test_leader_led(self):
        assert parse_running_style("Led, won easily") == "放头"
        assert parse_running_style("LED all the way") == "放头"

    def test_leader_made_all(self):
        assert parse_running_style("Made all, never challenged") == "放头"

    def test_leader_took_along(self):
        assert parse_running_style("Took them along, controlled pace") == "放头"

    def test_leader_showed_speed(self):
        assert parse_running_style("Showed good speed to lead") == "放头"

    def test_leader_sent_forward(self):
        assert parse_running_style("Sent forward from wide draw") == "放头"

    def test_prominent_raced_2nd(self):
        assert parse_running_style("Raced in 2nd, tracked leader") == "跟前"
        assert parse_running_style("Raced in third, nice position") == "跟前"
        assert parse_running_style("Raced in 4th on rail") == "跟前"

    def test_prominent_settled_behind(self):
        assert parse_running_style("Settled just behind the leader") == "跟前"
        assert parse_running_style("Settled behind leaders") == "跟前"

    def test_prominent_keywords(self):
        assert parse_running_style("Prominent throughout") == "跟前"
        assert parse_running_style("On pace early") == "跟前"
        assert parse_running_style("Tracked leader well") == "跟前"
        assert parse_running_style("Sat in 2nd position") == "跟前"

    def test_midfield(self):
        assert parse_running_style("Settled in midfield, good run") == "中置"
        assert parse_running_style("Raced in midfield throughout") == "中置"
        assert parse_running_style("Midfield early, moved up late") == "中置"
        assert parse_running_style("In midfield, ran on well") == "中置"
        assert parse_running_style("Behind midfield, made ground") == "中置"

    def test_rear(self):
        assert parse_running_style("At rear, finished strongly") == "留后"
        assert parse_running_style("Taken back from wide gate") == "留后"
        assert parse_running_style("From the rear, flashed home") == "留后"
        assert parse_running_style("Slowly away, got back") == "留后"
        assert parse_running_style("Slow to begin, settled") == "留后"
        assert parse_running_style("Raced at the tail early") == "留后"
        assert parse_running_style("Settled near the back") == "留后"
        assert parse_running_style("Towards the rear, ran on") == "留后"

    def test_none_comment(self):
        assert parse_running_style(None) is None
        assert parse_running_style("") is None

    def test_unmatched_comment(self):
        """Unknown pattern returns None."""
        assert parse_running_style("Ran well, but had issues") is None
        assert parse_running_style("Began awkwardly") is None

    def test_case_insensitive(self):
        assert parse_running_style("LED early") == "放头"
        assert parse_running_style("held up in midfield") == "中置"
        assert parse_running_style("At Rear, made run") == "留后"

    def test_priority_order(self):
        """Earlier patterns take priority. Led should win over prominent."""
        comment = "Led, then settled in midfield"
        # "Led" matches first (index 0 in STYLE_PATTERNS), "midfield" matches later
        assert parse_running_style(comment) == "放头"