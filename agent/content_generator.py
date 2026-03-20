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

    # Hindu Vedas / mythology topics for content rotation
    HINDU_STORY_TOPICS = [
        "Lord Krishna's childhood leelas (butter stealing, Govardhan lifting)",
        "Lord Rama and the Ramayana stories for children",
        "Lord Ganesha's origin and wisdom stories",
        "Lord Hanuman's devotion and strength stories",
        "Goddess Durga and her victory over evil",
        "Wisdom from the Bhagavad Gita explained simply",
        "Stories from the Mahabharata for kids",
        "The Dashavatar — 10 avatars of Lord Vishnu",
        "Teachings from the Upanishads made simple",
        "Stories of Prahlad and devotion to Lord Vishnu",
        "Lessons from the Panchatantra for children",
        "The story of Savitri and Satyavan — power of love",
        "Lord Shiva's cosmic dance — Nataraja explained",
        "The churning of the ocean — Samudra Manthan",
        "Wisdom of Guru Dronacharya and Arjuna",
    ]

    def __init__(self, api_key: str, content_niche: str = "hindu_vedas"):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.content_niche = content_niche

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

        # Build niche-specific system prompt
        if self.content_niche == "hindu_vedas":
            niche_instructions = self._get_hindu_vedas_instructions()
        else:
            niche_instructions = ""

        prompt = f"""You are a viral YouTube Shorts content creator. Generate an original Short script.
{niche_instructions}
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
- Each scene should have a clear visual description for AI IMAGE GENERATION
  (describe characters, setting, colors, mood — NOT text to display)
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
      "visual_description": "Detailed image prompt: characters, setting, colors, mood, art style",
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

        # Niche-specific style direction
        if self.content_niche == "hindu_vedas":
            style_guide = (
                "Style: Traditional Indian mythology illustration, vibrant warm colors "
                "(saffron, gold, deep blue, emerald green), divine glow and light rays, "
                "detailed but child-friendly characters, inspired by Amar Chitra Katha "
                "and Raja Ravi Varma paintings. Characters should look warm and approachable. "
                "NO scary or violent imagery. NO text or watermarks in the image."
            )
        else:
            style_guide = (
                "Style: Bold, eye-catching colors, modern digital art, clean composition."
            )

        prompt = f"""Generate image-generation prompts for a YouTube Short video.

Title: {script.title}
Hook visual: Something attention-grabbing related to "{script.hook}"

Scenes:
{scene_descriptions}

{style_guide}

For each scene (plus an opening hook scene and a closing CTA scene), create a detailed
image prompt suitable for an AI image generator (Stable Diffusion / DALL-E).

Requirements:
- Vertical 9:16 aspect ratio composition
- Consistent visual style and character design across ALL scenes
- Clean composition with space for text overlay (leave center area open)
- Child-friendly, family-safe imagery
- Describe characters, setting, lighting, colors, mood in detail

Return a JSON array of prompt strings — one for the hook, one per scene, one for CTA:
["prompt for hook scene", "prompt for scene 1", ..., "prompt for CTA scene"]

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
            prompts.append(f"Warm, inviting scene: {script.call_to_action}")
            return prompts

    def _get_hindu_vedas_instructions(self) -> str:
        """Return niche-specific prompt instructions for Hindu Vedas storytelling content."""
        import random
        suggested_topic = random.choice(self.HINDU_STORY_TOPICS)

        return f"""
CONTENT NICHE: Hindu Vedas, Scriptures & Mythology Storytelling
You are creating animated storytelling Shorts about Hindu mythology, Vedic wisdom,
and sacred stories — designed for BOTH children AND adults.

STORYTELLING GUIDELINES:
- Tell stories from the Vedas, Upanishads, Mahabharata, Ramayana, Puranas, Bhagavad Gita,
  or Panchatantra in a captivating, age-appropriate way
- Use simple, vivid language that children (ages 6+) can understand but adults still enjoy
- Each Short should teach ONE clear moral lesson or piece of wisdom
- Make the narration warm and dramatic — like a beloved grandparent telling a bedtime story
- Use respectful, reverent tone when referring to deities and sacred texts
- Include the Sanskrit/Hindi name of stories or concepts when appropriate

VISUAL DESCRIPTIONS (CRITICAL — these will be used for AI image generation):
- Describe each scene as an illustration: characters, setting, colors, lighting, mood
- Think "animated Indian art style" — vibrant saffron, gold, deep blue, emerald green
- Characters should be depicted respectfully with traditional attire and divine attributes
- Example: "Young Lord Krishna with blue skin, peacock feather crown, playing flute by
  the banks of river Yamuna at sunset, golden light, lotus flowers floating"

SUGGESTED TOPIC (if no specific topic given): {suggested_topic}

HASHTAG STRATEGY: Include tags like #HinduMythology #Vedas #Krishna #Ramayana
  #IndianStories #SanatanDharma #BhagavadGita #Shorts
"""
