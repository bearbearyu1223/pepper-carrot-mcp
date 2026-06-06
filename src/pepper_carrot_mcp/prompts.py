"""The one MCP prompt — `reading_companion`.

Encodes the spoiler-safe mode/position contract so a connector user doesn't have
to: page mode (with the reader's position) for story questions, wiki mode for
universe lore. This is the single thing a naive caller gets wrong.
"""

from __future__ import annotations


def reading_companion(episode_slug: str, page: int) -> str:
    """Prime a spoiler-safe Pepper & Carrot reading session at a given page."""
    return (
        f"I'm reading Pepper & Carrot episode '{episode_slug}', currently on page {page}.\n\n"
        "When you answer my questions, use the available tools:\n"
        f"- For questions about the story or what's happening, use page mode and set "
        f"current_episode/current_page to my position so nothing past page {page} is spoiled.\n"
        "- For questions about the universe (characters, witch schools, places, lore), use "
        "wiki mode.\n"
        "- Use `search` to inspect the grounding chunks, and `ask` to get a full companion answer.\n\n"
        "Keep your tone warm and a little whimsical — Pepper & Carrot is a playful world — and "
        "never reveal anything from pages I haven't reached yet."
    )
