"""Video generation module — assembles animated Shorts from AI scene images, expressive TTS, and background music."""

import io
import logging
import os
import textwrap
from pathlib import Path

import requests
from gtts import gTTS
from moviepy.editor import (
    AudioFileClip,
    ColorClip,
    CompositeAudioClip,
    CompositeVideoClip,
    ImageClip,
    concatenate_videoclips,
    vfx,
)
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .content_generator import ShortScript

logger = logging.getLogger(__name__)

# YouTube Shorts dimensions (9:16 vertical)
SHORT_WIDTH = 1080
SHORT_HEIGHT = 1920
FPS = 30


class VideoCreator:
    """Creates animated YouTube Shorts videos from generated scripts.

    Supports:
    - AI-generated scene illustrations (Stability AI)
    - Ken Burns pan/zoom animation on images
    - ElevenLabs expressive TTS narration
    - Background music mixing under narration
    - Fallback to gTTS + colored backgrounds when optional APIs unavailable
    """

    def __init__(self, config):
        """Initialize with full config object for access to all settings.

        Args:
            config: Config object with output_dir, API keys, and feature flags.
        """
        self.config = config
        self.output_dir = Path(config.output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir = self.output_dir / "temp"
        self.temp_dir.mkdir(exist_ok=True)

    def create_short(self, script: ShortScript, video_id: str = None, visual_prompts: list[str] = None) -> str:
        """Create a complete YouTube Short video from a script.

        Args:
            script: The generated script with scenes, narration, and visual descriptions.
            video_id: Unique identifier for this video (auto-generated from title if None).
            visual_prompts: Optional list of AI image prompts for each scene.

        Returns:
            Path to the generated MP4 file.
        """
        video_id = video_id or script.title[:30].replace(" ", "_").lower()
        video_id = "".join(c for c in video_id if c.isalnum() or c == "_")
        logger.info(f"Creating Short video: {video_id}")

        try:
            # Step 1: Generate TTS audio for each scene
            logger.info("Video Step 1/4: Generating TTS audio...")
            audio_paths = self._generate_audio(script, video_id)
            logger.info(f"Generated {len(audio_paths)} audio clips")

            # Step 2: Generate AI scene images (or fall back to colored backgrounds)
            logger.info("Video Step 2/4: Generating scene images...")
            scene_images = self._generate_scene_images(script, video_id, visual_prompts)
            logger.info(f"Generated {len(scene_images)} scene images")

            if len(audio_paths) != len(scene_images):
                logger.error(
                    f"Mismatch: {len(audio_paths)} audio clips vs {len(scene_images)} images. "
                    "Some scenes may be skipped."
                )

            # Step 3: Build scene clips with images, Ken Burns animation, and text overlays
            logger.info("Video Step 3/4: Building scene clips...")
            scene_clips = self._build_scene_clips(script, audio_paths, scene_images)
            logger.info(f"Built {len(scene_clips)} scene clips")

            # Step 4: Assemble final video with background music
            logger.info("Video Step 4/4: Assembling final video...")
            output_path = self._assemble_video(scene_clips, video_id)
            logger.info(f"Short created: {output_path}")
            return str(output_path)

        except Exception as e:
            logger.error(f"Video creation failed: {e}", exc_info=True)
            raise RuntimeError(f"Failed to create video: {e}") from e

        finally:
            self._cleanup_temp(video_id)

    # -------------------------------------------------------------------------
    # TTS — ElevenLabs (expressive) with gTTS fallback
    # -------------------------------------------------------------------------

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
        """Convert text to speech — ElevenLabs if available, else gTTS fallback."""
        if self.config.elevenlabs_api_key:
            try:
                return self._elevenlabs_tts(text, output_path)
            except Exception as e:
                logger.warning(f"ElevenLabs TTS failed, falling back to gTTS: {e}")

        # Fallback: gTTS (free, robotic but works)
        tts = gTTS(text=text, lang="en", slow=False)
        tts.save(output_path)
        return output_path

    def _elevenlabs_tts(self, text: str, output_path: str) -> str:
        """Generate expressive speech using ElevenLabs API."""
        logger.debug(f"ElevenLabs TTS: {text[:60]}...")

        url = f"https://api.elevenlabs.io/v1/text-to-speech/{self.config.elevenlabs_voice_id}"
        headers = {
            "xi-api-key": self.config.elevenlabs_api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {
                "stability": 0.5,
                "similarity_boost": 0.75,
                "style": 0.4,  # Expressive storytelling style
                "use_speaker_boost": True,
            },
        }
        response = requests.post(url, json=payload, headers=headers, timeout=30)
        response.raise_for_status()

        with open(output_path, "wb") as f:
            f.write(response.content)

        return output_path

    # -------------------------------------------------------------------------
    # AI Scene Image Generation — Stability AI with fallback
    # -------------------------------------------------------------------------

    def _generate_scene_images(
        self, script: ShortScript, video_id: str, visual_prompts: list[str] = None
    ) -> list[str]:
        """Generate AI images for each scene or fall back to gradient backgrounds."""
        all_parts = self._get_scene_parts(script)
        image_paths = []

        for i, part in enumerate(all_parts):
            image_path = str(self.temp_dir / f"{video_id}_scene_img_{i}.png")

            if self.config.enable_ai_images and self.config.stability_api_key:
                prompt = (visual_prompts[i] if visual_prompts and i < len(visual_prompts)
                          else self._build_image_prompt(part))
                try:
                    self._generate_stability_image(prompt, image_path)
                    image_paths.append(image_path)
                    continue
                except Exception as e:
                    logger.warning(f"AI image generation failed for scene {i}, using gradient: {e}")

            # Fallback: create a rich gradient background
            self._create_gradient_background(i, image_path)
            image_paths.append(image_path)

        return image_paths

    def _build_image_prompt(self, part: dict) -> str:
        """Build an image generation prompt for a scene, tailored for Hindu mythology."""
        visual_desc = part.get("visual", part["text"])
        scene_type = part["type"]

        base_style = (
            "Indian mythology illustration style, vibrant warm colors, "
            "detailed traditional art, golden accents, divine glow, "
            "vertical 9:16 composition, clean composition with space for text overlay, "
            "child-friendly, family-friendly, no text in image"
        )

        if scene_type == "hook":
            return f"Captivating opening scene: {visual_desc}. {base_style}, dramatic lighting, attention-grabbing"
        elif scene_type == "cta":
            return f"Warm inspiring scene: {visual_desc}. {base_style}, soft golden light, inviting atmosphere"
        else:
            return f"{visual_desc}. {base_style}"

    def _generate_stability_image(self, prompt: str, output_path: str):
        """Generate an image using Stability AI REST API."""
        logger.debug(f"Generating AI image: {prompt[:80]}...")

        url = "https://api.stability.ai/v1/generation/stable-diffusion-xl-1024-v1-0/text-to-image"
        headers = {
            "Authorization": f"Bearer {self.config.stability_api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload = {
            "text_prompts": [
                {"text": prompt, "weight": 1.0},
                {"text": "blurry, low quality, text, watermark, nsfw, violence, scary", "weight": -1.0},
            ],
            "cfg_scale": 7,
            "width": 768,
            "height": 1344,  # Close to 9:16 ratio
            "samples": 1,
            "steps": 30,
        }

        response = requests.post(url, json=payload, headers=headers, timeout=60)
        response.raise_for_status()
        data = response.json()

        import base64
        image_data = base64.b64decode(data["artifacts"][0]["base64"])
        img = Image.open(io.BytesIO(image_data))

        # Resize to exact Shorts dimensions
        img = img.resize((SHORT_WIDTH, SHORT_HEIGHT), Image.LANCZOS)
        img.save(output_path)

    def _create_gradient_background(self, scene_index: int, output_path: str):
        """Create a rich gradient background as fallback (better than solid color)."""
        # Hindu mythology inspired color palettes
        palettes = [
            [(25, 10, 60), (120, 30, 90)],     # Deep purple → magenta (cosmic/divine)
            [(15, 20, 70), (30, 100, 120)],     # Deep blue → teal (ocean/sky)
            [(60, 15, 10), (180, 80, 20)],      # Deep red → gold (fire/power)
            [(10, 40, 30), (40, 120, 80)],      # Forest green → emerald (nature)
            [(50, 20, 60), (150, 60, 30)],      # Plum → copper (sacred)
            [(20, 15, 50), (100, 50, 100)],     # Midnight → violet (mystical)
        ]
        top_color, bottom_color = palettes[scene_index % len(palettes)]

        img = Image.new("RGB", (SHORT_WIDTH, SHORT_HEIGHT))
        draw = ImageDraw.Draw(img)

        for y in range(SHORT_HEIGHT):
            ratio = y / SHORT_HEIGHT
            r = int(top_color[0] + (bottom_color[0] - top_color[0]) * ratio)
            g = int(top_color[1] + (bottom_color[1] - top_color[1]) * ratio)
            b = int(top_color[2] + (bottom_color[2] - top_color[2]) * ratio)
            draw.line([(0, y), (SHORT_WIDTH, y)], fill=(r, g, b))

        # Add subtle vignette for depth
        vignette = Image.new("RGBA", (SHORT_WIDTH, SHORT_HEIGHT), (0, 0, 0, 0))
        vdraw = ImageDraw.Draw(vignette)
        for i in range(40):
            alpha = int(80 * (1 - i / 40))
            vdraw.rectangle(
                [i * 10, i * 18, SHORT_WIDTH - i * 10, SHORT_HEIGHT - i * 18],
                outline=(0, 0, 0, alpha),
            )
        img = Image.alpha_composite(img.convert("RGBA"), vignette).convert("RGB")

        img.save(output_path)

    # -------------------------------------------------------------------------
    # Scene Clip Assembly — Ken Burns + Text Overlays
    # -------------------------------------------------------------------------

    def _build_scene_clips(
        self, script: ShortScript, audio_paths: list[str], scene_images: list[str]
    ) -> list[CompositeVideoClip]:
        """Build scene clips with Ken Burns animation, text overlays, and audio."""
        clips = []
        all_parts = self._get_scene_parts(script)

        for i, (part, audio_path, image_path) in enumerate(zip(all_parts, audio_paths, scene_images)):
            audio_clip = AudioFileClip(audio_path)
            duration = audio_clip.duration + 0.5

            # Create background from scene image
            if self.config.enable_ken_burns:
                bg_clip = self._apply_ken_burns(image_path, duration, i)
            else:
                bg_clip = (
                    ImageClip(image_path)
                    .set_duration(duration)
                    .resize((SHORT_WIDTH, SHORT_HEIGHT))
                )

            # Add a semi-transparent dark overlay for text readability
            dark_overlay = ColorClip(
                size=(SHORT_WIDTH, SHORT_HEIGHT),
                color=(0, 0, 0),
                duration=duration,
            ).set_opacity(0.35)

            # Create text overlay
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
                [bg_clip, dark_overlay, text_overlay],
                size=(SHORT_WIDTH, SHORT_HEIGHT),
            )
            scene_clip = scene_clip.set_audio(audio_clip)
            scene_clip = scene_clip.set_duration(duration)

            clips.append(scene_clip)

        return clips

    def _apply_ken_burns(self, image_path: str, duration: float, scene_index: int) -> ImageClip:
        """Apply Ken Burns (pan + zoom) effect to a still image for animation feel.

        Alternates between zoom-in, zoom-out, and pan patterns per scene.
        """
        # Load image slightly larger to allow for pan/zoom without black borders
        img = Image.open(image_path)
        # Scale up by 20% so we have room to zoom/pan
        padded_w = int(SHORT_WIDTH * 1.2)
        padded_h = int(SHORT_HEIGHT * 1.2)
        img = img.resize((padded_w, padded_h), Image.LANCZOS)
        padded_path = image_path.replace(".png", "_padded.png")
        img.save(padded_path)

        base_clip = ImageClip(padded_path).set_duration(duration)

        # Alternate zoom/pan patterns
        pattern = scene_index % 3

        if pattern == 0:
            # Slow zoom in (1.0x → 1.15x)
            def zoom_in(get_frame, t):
                scale = 1.0 + 0.15 * (t / duration)
                return self._crop_center(get_frame(t), scale)
            clip = base_clip.fl(zoom_in)

        elif pattern == 1:
            # Slow zoom out (1.15x → 1.0x)
            def zoom_out(get_frame, t):
                scale = 1.15 - 0.15 * (t / duration)
                return self._crop_center(get_frame(t), scale)
            clip = base_clip.fl(zoom_out)

        else:
            # Slow pan (left → right)
            def pan_right(get_frame, t):
                frame = get_frame(t)
                h, w = frame.shape[:2]
                crop_w, crop_h = SHORT_WIDTH, SHORT_HEIGHT
                max_offset = w - crop_w
                x_offset = int(max_offset * (t / duration))
                y_offset = (h - crop_h) // 2
                return frame[y_offset:y_offset + crop_h, x_offset:x_offset + crop_w]
            clip = base_clip.fl(pan_right)

        return clip.set_duration(duration)

    @staticmethod
    def _crop_center(frame, scale: float):
        """Crop frame from center at given scale factor."""
        import numpy as np
        h, w = frame.shape[:2]
        crop_h = int(SHORT_HEIGHT)
        crop_w = int(SHORT_WIDTH)

        # Scale determines how much of the source image we use
        src_h = int(crop_h / scale)
        src_w = int(crop_w / scale)

        y1 = (h - src_h) // 2
        x1 = (w - src_w) // 2
        cropped = frame[max(0, y1):y1 + src_h, max(0, x1):x1 + src_w]

        # Resize back to target dimensions
        from PIL import Image
        pil_img = Image.fromarray(cropped)
        pil_img = pil_img.resize((crop_w, crop_h), Image.LANCZOS)
        return np.array(pil_img)

    # -------------------------------------------------------------------------
    # Text Overlays
    # -------------------------------------------------------------------------

    def _create_text_overlay(
        self, text: str, output_path: str, is_hook: bool = False, is_cta: bool = False
    ):
        """Create a styled text overlay image using Pillow."""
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

        # Draw text glow/shadow for readability over images
        shadow_offset = 3
        for dx in range(-shadow_offset, shadow_offset + 1):
            for dy in range(-shadow_offset, shadow_offset + 1):
                if dx == 0 and dy == 0:
                    continue
                draw.multiline_text(
                    (x + dx, y + dy),
                    wrapped,
                    font=font,
                    fill=(0, 0, 0, 200),
                    align="center",
                )

        # Draw main text
        if is_hook:
            text_color = (255, 215, 50, 255)   # Gold (sacred/attention-grabbing)
        elif is_cta:
            text_color = (100, 255, 150, 255)   # Bright green (action)
        else:
            text_color = (255, 255, 255, 255)   # White (clean readability)

        draw.multiline_text(
            (x, y),
            wrapped,
            font=font,
            fill=text_color,
            align="center",
        )

        img.save(output_path)

    # -------------------------------------------------------------------------
    # Final Assembly — Concatenation + Background Music
    # -------------------------------------------------------------------------

    def _assemble_video(self, scene_clips: list, video_id: str) -> Path:
        """Concatenate scene clips and mix in background music."""
        if not scene_clips:
            raise RuntimeError("No scene clips to assemble — audio or image generation may have failed.")

        logger.info(f"Concatenating {len(scene_clips)} clips...")
        final = concatenate_videoclips(scene_clips, method="compose")
        logger.info(f"Total video duration: {final.duration:.1f}s")

        # Mix in background music if provided
        if self.config.background_music_path and os.path.isfile(self.config.background_music_path):
            try:
                final = self._mix_background_music(final)
            except Exception as e:
                logger.warning(f"Failed to mix background music, continuing without: {e}")

        output_path = self.output_dir / f"{video_id}.mp4"
        try:
            logger.info(f"Encoding video to {output_path}...")
            final.write_videofile(
                str(output_path),
                fps=FPS,
                codec="libx264",
                audio_codec="aac",
                preset="medium",
                threads=4,
                logger="bar",
            )
        finally:
            # Close clips to free resources
            final.close()
            for clip in scene_clips:
                clip.close()

        if not output_path.exists():
            raise RuntimeError(f"Video file was not created at {output_path}")

        logger.info(f"Video saved: {output_path} ({output_path.stat().st_size / 1024 / 1024:.1f} MB)")
        return output_path

    def _mix_background_music(self, video_clip):
        """Mix background music under the narration audio at a low volume."""
        music = AudioFileClip(self.config.background_music_path)

        # Loop music if shorter than video
        video_duration = video_clip.duration
        if music.duration < video_duration:
            loops_needed = int(video_duration / music.duration) + 1
            from moviepy.editor import concatenate_audioclips
            music = concatenate_audioclips([music] * loops_needed)

        # Trim music to video length and reduce volume
        music = music.subclip(0, video_duration)
        music = music.volumex(self.config.background_music_volume)

        # Mix narration + music
        if video_clip.audio:
            mixed_audio = CompositeAudioClip([video_clip.audio, music])
            return video_clip.set_audio(mixed_audio)
        else:
            return video_clip.set_audio(music)

    # -------------------------------------------------------------------------
    # Utilities
    # -------------------------------------------------------------------------

    def _get_scene_parts(self, script: ShortScript) -> list[dict]:
        """Extract all scene parts (hook + scenes + CTA) as a flat list."""
        return [
            {"text": script.hook, "type": "hook"},
            *[
                {"text": s["narration"], "visual": s["visual_description"], "type": "scene"}
                for s in script.scenes
            ],
            {"text": script.call_to_action, "type": "cta"},
        ]

    def _cleanup_temp(self, video_id: str):
        """Remove temporary files for a given video."""
        for f in self.temp_dir.iterdir():
            if f.stem.startswith(video_id) or f.stem.startswith("text_overlay"):
                try:
                    f.unlink()
                except OSError:
                    pass
