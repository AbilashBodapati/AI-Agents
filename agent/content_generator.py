"""AI-powered content analysis and script generation using Claude."""

import json
import logging
from dataclasses import dataclass

import anthropic

from .youtube_fetcher import VideoInfo

logger = logging.getLogger(__name__)


@dataclass
class ShortScript:
    """A generated script for a YouTube Short."""
    title: str
    description: str
    tags: list[str]
    hook: str  # Opening line (first 1-3 seconds)
    scenes: list[dict]  # [{narration, visual_description, duration_seconds}]
    call_to_action: str
    estimated_duration: int  # total seconds
    source_inspiration: str  # which trending video inspired this

    @property
    def full_narration(self) -> str:
        """Combine all scene narrations into a single script."""
        parts = [self.hook]
        parts.extend(scene["narration"] for scene in self.scenes)
        parts.append(self.call_to_action)
        return " ".join(parts)


class ContentGenerator:
    """Analyzes trending videos and generates original Short scripts using Claude."""

    MODEL = "claude-sonnet-4-20250514"

    def __init__(self, api_key: str):
        self.client = anthropic.Anthropic(api_key=api_key)

    def analyze_trends(self, videos: list[VideoInfo]) -> dict:
        """Analyze a set of trending videos to identify patterns and themes."""
        logger.info(f"Analyzing trends across {len(videos)} videos")

        video_summaries = []
        for v in videos:
            video_summaries.append(
                f"- \"{v.title}\" by {v.channel_title} "
                f"({v.view_count:,} views, {v.like_count:,} likes) "
                f"Tags: {', '.join(v.tags[:10]) if v.tags else 'none'}"
            )

        prompt = f"""Analyze these trending YouTube videos/Shorts and identify patterns:

{chr(10).join(video_summaries)}

Provide a JSON analysis with:
{{
  "top_themes": ["theme1", "theme2", ...],
  "popular_formats": ["format1", "format2", ...],
  "audience_hooks": ["hook_style1", "hook_style2", ...],
  "content_gaps": ["opportunity1", "opportunity2", ...],
  "recommended_topics": ["topic1", "topic2", ...]
}}

Focus on what makes these videos successful and what new Shorts could capitalize on these trends.
Return ONLY the JSON, no other text."""

        response = self.client.messages.create(
            model=self.MODEL,
            max_tokens=1024,
            messages=[{"role": "user", "content": prompt}],
        )

        try:
            return json.loads(response.content[0].text)
        except json.JSONDecodeError:
            logger.error("Failed to parse trend analysis JSON")
            return {
                "top_themes": [],
                "popular_formats": [],
                "audience_hooks": [],
                "content_gaps": [],
                "recommended_topics": [],
            }

    def generate_short_script(
        self,
        trend_analysis: dict,
        reference_videos: list[VideoInfo],
        topic_hint: str = None,
        max_duration: int = 59,
    ) -> ShortScript:
        """Generate an original YouTube Short script based on trend analysis."""
        logger.info("Generating Short script")

        ref_context = "\n".join(
            f"- \"{v.title}\" ({v.view_count:,} views): {v.description[:200]}"
            for v in reference_videos[:5]
        )

        topic_instruction = ""
        if topic_hint:
            topic_instruction = f"\nSpecific topic focus: {topic_hint}"

        prompt = f"""You are a viral YouTube Shorts content creator. Generate an original Short script.

TREND ANALYSIS:
- Top themes: {', '.join(trend_analysis.get('top_themes', []))}
- Popular formats: {', '.join(trend_analysis.get('popular_formats', []))}
- Effective hooks: {', '.join(trend_analysis.get('audience_hooks', []))}
- Content opportunities: {', '.join(trend_analysis.get('content_gaps', []))}

REFERENCE VIDEOS (for inspiration, do NOT copy):
{ref_context}
{topic_instruction}

REQUIREMENTS:
- Total duration MUST be under {max_duration} seconds
- Start with a powerful hook (first 1-3 seconds) that stops scrolling
- Use short, punchy sentences for narration
- Each scene should have a clear visual description for video generation
- End with a compelling call-to-action
- Content must be 100% original — inspired by trends, not copied

Return ONLY valid JSON:
{{
  "title": "Catchy YouTube Short title (max 100 chars)",
  "description": "YouTube description with keywords (2-3 sentences)",
  "tags": ["tag1", "tag2", "tag3", "tag4", "tag5"],
  "hook": "Opening line that grabs attention immediately",
  "scenes": [
    {{
      "narration": "What the voiceover says",
      "visual_description": "What the viewer sees on screen",
      "duration_seconds": 8
    }}
  ],
  "call_to_action": "Follow for more! Like if you agree.",
  "estimated_duration": 45,
  "source_inspiration": "Brief note on which trend inspired this"
}}"""

        response = self.client.messages.create(
            model=self.MODEL,
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
        )

        try:
            data = json.loads(response.content[0].text)
        except json.JSONDecodeError:
            # Try to extract JSON from the response
            text = response.content[0].text
            start = text.find("{")
            end = text.rfind("}") + 1
            if start != -1 and end > start:
                data = json.loads(text[start:end])
            else:
                raise ValueError("Could not parse script from AI response")

        return ShortScript(
            title=data["title"],
            description=data["description"],
            tags=data.get("tags", []),
            hook=data["hook"],
            scenes=data["scenes"],
            call_to_action=data.get("call_to_action", "Like and subscribe!"),
            estimated_duration=data.get("estimated_duration", 45),
            source_inspiration=data.get("source_inspiration", "trending content"),
        )

    def generate_visual_prompts(self, script: ShortScript) -> list[str]:
        """Generate detailed image-generation prompts for each scene."""
        logger.info(f"Generating visual prompts for {len(script.scenes)} scenes")

        scene_descriptions = "\n".join(
            f"Scene {i+1} ({s['duration_seconds']}s): {s['visual_description']}"
            for i, s in enumerate(script.scenes)
        )

        prompt = f"""Generate image-generation prompts for a YouTube Short video.

Title: {script.title}
Hook visual: Something attention-grabbing related to "{script.hook}"

Scenes:
{scene_descriptions}

For each scene (plus an opening hook scene), create a detailed image prompt suitable
for an AI image generator. The style should be consistent across all scenes.

Requirements:
- Vertical 9:16 aspect ratio
- Bold, eye-catching colors
- Clean composition with space for text overlay
- Consistent visual style throughout

Return a JSON array of prompt strings, one per scene (including hook as first):
["prompt for hook scene", "prompt for scene 1", "prompt for scene 2", ...]

Return ONLY the JSON array."""

        response = self.client.messages.create(
            model=self.MODEL,
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
        )

        try:
            return json.loads(response.content[0].text)
        except json.JSONDecodeError:
            # Fallback: use the visual descriptions directly
            prompts = [f"Eye-catching visual: {script.hook}"]
            prompts.extend(
                scene["visual_description"] for scene in script.scenes
            )
            return prompts
