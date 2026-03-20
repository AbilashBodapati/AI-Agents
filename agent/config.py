"""Configuration management for the YouTube Shorts AI Agent."""

import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


@dataclass
class Config:
    """Central configuration for the agent."""

    # YouTube API
    youtube_api_key: str = field(
        default_factory=lambda: os.getenv("YOUTUBE_API_KEY", "")
    )
    youtube_oauth_client_secrets: str = field(
        default_factory=lambda: os.getenv("YOUTUBE_OAUTH_CLIENT_SECRETS", "client_secrets.json")
    )
    youtube_region_code: str = field(
        default_factory=lambda: os.getenv("YOUTUBE_REGION_CODE", "US")
    )

    # Anthropic
    anthropic_api_key: str = field(
        default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", "")
    )

    # Stability AI (optional — for AI scene image generation)
    stability_api_key: str = field(
        default_factory=lambda: os.getenv("STABILITY_API_KEY", "")
    )

    # ElevenLabs (optional — for expressive TTS narration)
    elevenlabs_api_key: str = field(
        default_factory=lambda: os.getenv("ELEVENLABS_API_KEY", "")
    )
    elevenlabs_voice_id: str = field(
        default_factory=lambda: os.getenv("ELEVENLABS_VOICE_ID", "pNInz6obpgDQGcFmaJgB")  # "Adam" warm male voice
    )

    # Video style
    enable_ai_images: bool = field(
        default_factory=lambda: os.getenv("ENABLE_AI_IMAGES", "true").lower() == "true"
    )
    enable_ken_burns: bool = field(
        default_factory=lambda: os.getenv("ENABLE_KEN_BURNS", "true").lower() == "true"
    )
    background_music_path: str = field(
        default_factory=lambda: os.getenv("BACKGROUND_MUSIC_PATH", "")
    )
    background_music_volume: float = field(
        default_factory=lambda: float(os.getenv("BACKGROUND_MUSIC_VOLUME", "0.15"))
    )

    # Content niche
    content_niche: str = field(
        default_factory=lambda: os.getenv("CONTENT_NICHE", "hindu_vedas")
    )

    # Agent settings
    trending_fetch_count: int = field(
        default_factory=lambda: int(os.getenv("TRENDING_FETCH_COUNT", "10"))
    )
    short_max_duration: int = field(
        default_factory=lambda: int(os.getenv("SHORT_MAX_DURATION", "59"))
    )
    output_dir: str = field(
        default_factory=lambda: os.getenv("OUTPUT_DIR", "./output")
    )

    def validate(self):
        """Validate that required configuration is present."""
        errors = []
        if not self.youtube_api_key:
            errors.append("YOUTUBE_API_KEY is required")
        if not self.anthropic_api_key:
            errors.append("ANTHROPIC_API_KEY is required")
        if errors:
            raise ValueError(
                "Missing required configuration:\n" + "\n".join(f"  - {e}" for e in errors)
            )
        os.makedirs(self.output_dir, exist_ok=True)
        return self
