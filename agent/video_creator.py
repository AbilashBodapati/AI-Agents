"""Video generation module — assembles Shorts from scenes, TTS audio, and visuals."""

import logging
import os
import textwrap
from pathlib import Path

from gtts import gTTS
from moviepy.editor import (
    AudioFileClip,
    ColorClip,
    CompositeVideoClip,
    ImageClip,
    TextClip,
    concatenate_videoclips,
)
from PIL import Image, ImageDraw, ImageFont

from .content_generator import ShortScript

logger = logging.getLogger(__name__)

# YouTube Shorts dimensions (9:16 vertical)
SHORT_WIDTH = 1080
SHORT_HEIGHT = 1920
FPS = 30


class VideoCreator:
    """Creates YouTube Shorts videos from generated scripts."""

    def __init__(self, output_dir: str):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir = self.output_dir / "temp"
        self.temp_dir.mkdir(exist_ok=True)

    def create_short(self, script: ShortScript, video_id: str = None) -> str:
        """Create a complete YouTube Short video from a script.

        Returns the path to the generated MP4 file.
        """
        video_id = video_id or script.title[:30].replace(" ", "_").lower()
        video_id = "".join(c for c in video_id if c.isalnum() or c == "_")
        logger.info(f"Creating Short video: {video_id}")

        # Step 1: Generate TTS audio for each scene
        audio_paths = self._generate_audio(script, video_id)

        # Step 2: Create visual backgrounds for each scene
        scene_clips = self._build_scene_clips(script, audio_paths)

        # Step 3: Combine all scenes into final video
        output_path = self._assemble_video(scene_clips, video_id)

        # Cleanup temp files
        self._cleanup_temp(video_id)

        logger.info(f"Short created: {output_path}")
        return str(output_path)

    def _generate_audio(self, script: ShortScript, video_id: str) -> list[str]:
        """Generate TTS audio files for hook + each scene + CTA."""
        audio_paths = []

        # Hook audio
        hook_path = str(self.temp_dir / f"{video_id}_hook.mp3")
        self._text_to_speech(script.hook, hook_path)
        audio_paths.append(hook_path)

        # Scene audio
        for i, scene in enumerate(script.scenes):
            scene_path = str(self.temp_dir / f"{video_id}_scene_{i}.mp3")
            self._text_to_speech(scene["narration"], scene_path)
            audio_paths.append(scene_path)

        # CTA audio
        cta_path = str(self.temp_dir / f"{video_id}_cta.mp3")
        self._text_to_speech(script.call_to_action, cta_path)
        audio_paths.append(cta_path)

        return audio_paths

    def _text_to_speech(self, text: str, output_path: str) -> str:
        """Convert text to speech using gTTS."""
        tts = gTTS(text=text, lang="en", slow=False)
        tts.save(output_path)
        return output_path

    def _build_scene_clips(
        self, script: ShortScript, audio_paths: list[str]
    ) -> list[CompositeVideoClip]:
        """Build individual scene video clips with backgrounds and text overlays."""
        clips = []

        # Color palette for backgrounds
        colors = [
            (15, 15, 35),     # Deep navy
            (35, 15, 45),     # Dark purple
            (15, 35, 35),     # Dark teal
            (45, 15, 15),     # Dark red
            (25, 25, 45),     # Slate blue
            (35, 25, 15),     # Dark amber
        ]

        all_parts = [
            {"text": script.hook, "type": "hook"},
            *[{"text": s["narration"], "visual": s["visual_description"], "type": "scene"} for s in script.scenes],
            {"text": script.call_to_action, "type": "cta"},
        ]

        for i, (part, audio_path) in enumerate(zip(all_parts, audio_paths)):
            audio_clip = AudioFileClip(audio_path)
            duration = audio_clip.duration + 0.5  # Add a small buffer

            bg_color = colors[i % len(colors)]

            # Create background
            bg = ColorClip(
                size=(SHORT_WIDTH, SHORT_HEIGHT),
                color=bg_color,
                duration=duration,
            )

            # Create text overlay image for reliable rendering
            text_image_path = str(self.temp_dir / f"text_overlay_{i}.png")
            self._create_text_overlay(
                text=part["text"],
                output_path=text_image_path,
                is_hook=(part["type"] == "hook"),
                is_cta=(part["type"] == "cta"),
            )

            text_overlay = (
                ImageClip(text_image_path)
                .set_duration(duration)
                .set_position("center")
            )

            # Compose scene
            scene_clip = CompositeVideoClip(
                [bg, text_overlay],
                size=(SHORT_WIDTH, SHORT_HEIGHT),
            )
            scene_clip = scene_clip.set_audio(audio_clip)
            scene_clip = scene_clip.set_duration(duration)

            clips.append(scene_clip)

        return clips

    def _create_text_overlay(
        self, text: str, output_path: str, is_hook: bool = False, is_cta: bool = False
    ):
        """Create a text overlay image using Pillow (avoids ImageMagick dependency)."""
        img = Image.new("RGBA", (SHORT_WIDTH, SHORT_HEIGHT), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        # Try to use a nice font, fall back to default
        font_size = 64 if is_hook else (52 if is_cta else 48)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", font_size)
        except (OSError, IOError):
            try:
                font = ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", font_size)
            except (OSError, IOError):
                font = ImageFont.load_default()

        # Word wrap
        max_chars = 25 if is_hook else 30
        wrapped = textwrap.fill(text, width=max_chars)

        # Calculate text position (centered)
        bbox = draw.textbbox((0, 0), wrapped, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]
        x = (SHORT_WIDTH - text_width) // 2
        y = (SHORT_HEIGHT - text_height) // 2

        # Draw text shadow
        shadow_offset = 3
        draw.multiline_text(
            (x + shadow_offset, y + shadow_offset),
            wrapped,
            font=font,
            fill=(0, 0, 0, 180),
            align="center",
        )

        # Draw main text
        text_color = (255, 255, 100, 255) if is_hook else (255, 255, 255, 255)
        if is_cta:
            text_color = (100, 255, 100, 255)

        draw.multiline_text(
            (x, y),
            wrapped,
            font=font,
            fill=text_color,
            align="center",
        )

        img.save(output_path)

    def _assemble_video(self, scene_clips: list, video_id: str) -> Path:
        """Concatenate scene clips into the final Short video."""
        final = concatenate_videoclips(scene_clips, method="compose")

        output_path = self.output_dir / f"{video_id}.mp4"
        final.write_videofile(
            str(output_path),
            fps=FPS,
            codec="libx264",
            audio_codec="aac",
            preset="medium",
            threads=4,
            logger=None,  # Suppress moviepy progress bars
        )

        # Close clips to free resources
        final.close()
        for clip in scene_clips:
            clip.close()

        return output_path

    def _cleanup_temp(self, video_id: str):
        """Remove temporary files for a given video."""
        for f in self.temp_dir.iterdir():
            if f.stem.startswith(video_id) or f.stem.startswith("text_overlay"):
                try:
                    f.unlink()
                except OSError:
                    pass
