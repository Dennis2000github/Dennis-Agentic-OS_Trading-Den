"""Tests for SCRIBE artifact → script section parsing.

Regression coverage for the live failure "The SCRIBE formatted script has no
parsable sections": models vary the markdown shape (level-1/3 headings, bold
timestamped beats); the parser must handle all of them and never fail while a
validated artifact exists.

Run:  python3 -m unittest tests.test_script_sections
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.youtube_script_projects import (  # noqa: E402
    _artifact_section,
    _parse_script_sections,
)

# The exact shape observed live (level-1 title, level-3 meta sections, bold
# timestamped beats) — previously produced zero parsable sections.
LIVE_FORMAT = """# Formatted Script

**Title:** How Much Should a Self-Employed Owner Save for Retirement?
**Style:** Rick Clips (2D Stickman / 3D Painted World)
**Estimated Duration:** 12 Minutes

---

### Narration

**[00:00 - 01:30] The Hook**
Most retirement advice is written for W-2 employees with a steady paycheck. If you're self-employed, that advice isn't just useless—it's dangerous.

**[01:30 - 04:00] The Problem: The Fixed-Amount Trap**
Why does the "save $500 a month" advice fail the entrepreneur? Because your business isn't a salary. It's a series of peaks and valleys.

**[04:00 - 07:30] The Framework: The Percentage-of-Profit Model**
Instead of a fixed number, we use a percentage of net profit. This creates a "buffer system."

**[07:30 - 10:00] The Mechanics: A Numerical Example**
Let's look at a simple scenario. Imagine your target is to save 15% of net profit.

**[10:00 - 11:30] Common Pitfalls**
The biggest mistake? Treating retirement accounts like business emergency funds.

**[11:30 - 12:00] Conclusion & Disclaimer**
This content is for educational purposes only.

---

### Visuals

*   **[00:00]** 2D stickman juggling two balls labeled "Business Growth" and "Retirement".
*   **[01:30]** Split screen: A W-2 employee with a flat line vs a stickman entrepreneur.

---

### Delivery Notes

Calm, confident narration pace. Pause after each percentage figure.
"""

DRAFT_FORMAT = """# Narrative Draft

## Script

### Hook

Your shot pulls fast because of one small flaw in the puck.

### The Body

Water always finds the path of least resistance through the coffee puck.
"""


class ParseScriptSectionsTests(unittest.TestCase):
    def test_live_bold_timestamped_beats_parse(self):
        sections = _parse_script_sections(LIVE_FORMAT)
        self.assertGreaterEqual(len(sections), 5)
        self.assertEqual(sections[0]["heading"], "[00:00 - 01:30] The Hook")
        self.assertIn("W-2 employees", sections[0]["narration"])
        self.assertIn("Percentage-of-Profit", sections[2]["heading"])
        # Meta sections (Visuals / Delivery Notes) are not narration beats.
        self.assertFalse(any("Delivery Notes" in s["heading"] for s in sections))
        self.assertFalse(any(s["heading"] == "Title" for s in sections))
        for section in sections:
            self.assertTrue(section["narration"].strip())

    def test_plain_markdown_beats_parse(self):
        formatted = (
            "## Formatted Script\n\n"
            "## [00:00] Opening\n\nNarration one.\n\n"
            "## [01:00] The Problem\n\nNarration two.\n"
        )
        sections = _parse_script_sections(formatted)
        self.assertEqual(len(sections), 2)
        self.assertEqual(sections[0]["heading"], "[00:00] Opening")
        self.assertEqual(sections[1]["narration"], "Narration two.")

    def test_heading_level_variants_parse(self):
        formatted = (
            "# Formatted Script\n\n"
            "### Beat One\n\nNarration one.\n\n"
            "### Beat Two\n\nNarration two.\n"
        )
        sections = _parse_script_sections(formatted)
        self.assertEqual([s["heading"] for s in sections], ["Beat One", "Beat Two"])

    def test_no_headings_falls_back_to_whole_artifact(self):
        formatted = "Just one continuous narration block with no markdown structure at all. " * 3
        sections = _parse_script_sections(formatted)
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0]["heading"], "Full Script")
        self.assertIn("continuous narration", sections[0]["narration"])

    def test_narrative_draft_fallback_when_formatted_is_empty(self):
        sections = _parse_script_sections("", DRAFT_FORMAT)
        self.assertEqual([s["heading"] for s in sections], ["Hook", "The Body"])
        self.assertIn("path of least resistance", sections[1]["narration"])

    def test_both_empty_yields_nothing(self):
        self.assertEqual(_parse_script_sections("", ""), [])

    def test_artifact_section_matches_any_heading_level(self):
        text = "# Selected Hook\n\nThe winning hook lives here.\n\n## Next Section\n\nOther."
        self.assertEqual(_artifact_section(text, "Selected Hook"), "The winning hook lives here.")
        text3 = "### Selected Hook\n\nLevel three works too.\n"
        self.assertEqual(_artifact_section(text3, "Selected Hook"), "Level three works too.")
        self.assertEqual(_artifact_section("", "Selected Hook"), "")


if __name__ == "__main__":
    unittest.main()
