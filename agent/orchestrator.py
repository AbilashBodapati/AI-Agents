"""Main agent orchestrator — ties all modules together into the full pipeline."""

import json
import logging
from datetime import datetime
from pathlib import Path

from .config import Config
from .content_generator import ContentGenerator, ShortScript
from .video_creator import VideoCreator
from .youtube_fetcher import VideoInfo, YouTubeFetcher
from .youtube_uploader import YouTubeUploader

logger = logging.getLogger(__name__)


class YouTubeShortsAgent:
    """Orchestrates the full pipeline: fetch trends → generate script → create video → upload."""

    def __init__(self, config: Config):
        self.config = config
        self.fetcher = YouTubeFetcher(config.youtube_api_key, config.youtube_region_code)
        self.generator = ContentGenerator(config.anthropic_api_key, config.content_niche)
        self.creator = VideoCreator(config)  # Pass full config for AI images, TTS, music settings
        self.uploader = YouTubeUploader(config.youtube_oauth_client_secrets)

    def run(
        self,
        topic: str = None,
        upload: bool = False,
        privacy_status: str = "private",
        category_id: str = None,
    ) -> dict:
        """Execute the full agent pipeline.

        Args:
            topic: Optional topic hint to guide content creation.
            upload: Whether to upload the generated video to YouTube.
            privacy_status: Privacy setting for the upload ("private", "unlisted", "public").
            category_id: YouTube video category ID to filter trending videos.

        Returns:
            dict with pipeline results and metadata.
        """
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        logger.info(f"=== Agent Run {run_id} started ===")
        results = {"run_id": run_id, "steps": {}}

        # --- Step 1: Fetch trending videos ---
        logger.info("Step 1: Fetching trending content")
        trending_videos = self.fetcher.fetch_trending(
            max_results=self.config.trending_fetch_count,
            category_id=category_id,
        )
        trending_shorts = self.fetcher.search_trending_shorts(
            max_results=self.config.trending_fetch_count,
            query=f"trending shorts {topic}" if topic else "trending shorts",
        )
        all_videos = trending_videos + trending_shorts
        results["steps"]["fetch"] = {
            "trending_videos": len(trending_videos),
            "trending_shorts": len(trending_shorts),
            "total": len(all_videos),
        }
        logger.info(
            f"Fetched {len(trending_videos)} trending videos + "
            f"{len(trending_shorts)} trending Shorts"
        )

        if not all_videos:
            raise RuntimeError("No trending videos found. Check your API key and quota.")

        # --- Step 2: Analyze trends ---
        logger.info("Step 2: Analyzing trends with AI")
        trend_analysis = self.generator.analyze_trends(all_videos)
        results["steps"]["analysis"] = trend_analysis
        logger.info(f"Identified themes: {trend_analysis.get('top_themes', [])}")

        # --- Step 3: Generate script ---
        logger.info("Step 3: Generating Short script")
        script = self.generator.generate_short_script(
            trend_analysis=trend_analysis,
            reference_videos=all_videos,
            topic_hint=topic,
            max_duration=self.config.short_max_duration,
        )
        results["steps"]["script"] = {
            "title": script.title,
            "scenes": len(script.scenes),
            "estimated_duration": script.estimated_duration,
            "source_inspiration": script.source_inspiration,
        }
        logger.info(f"Script generated: '{script.title}' ({script.estimated_duration}s)")

        # Save script to disk
        script_path = Path(self.config.output_dir) / f"{run_id}_script.json"
        with open(script_path, "w") as f:
            json.dump(
                {
                    "title": script.title,
                    "description": script.description,
                    "tags": script.tags,
                    "hook": script.hook,
                    "scenes": script.scenes,
                    "call_to_action": script.call_to_action,
                    "estimated_duration": script.estimated_duration,
                    "full_narration": script.full_narration,
                },
                f,
                indent=2,
            )
        logger.info(f"Script saved: {script_path}")

        # --- Step 4: Generate visual prompts for AI images ---
        visual_prompts = None
        if self.config.enable_ai_images and self.config.stability_api_key:
            logger.info("Step 4a: Generating visual prompts for AI scene images")
            visual_prompts = self.generator.generate_visual_prompts(script)
            results["steps"]["visual_prompts"] = {
                "count": len(visual_prompts),
                "sample": visual_prompts[0][:100] if visual_prompts else None,
            }
            logger.info(f"Generated {len(visual_prompts)} visual prompts")

        # --- Step 4b: Create video ---
        logger.info("Step 4b: Creating animated video")
        video_path = self.creator.create_short(script, video_id=run_id, visual_prompts=visual_prompts)
        results["steps"]["video"] = {
            "path": video_path,
            "ai_images": bool(visual_prompts),
            "ken_burns": self.config.enable_ken_burns,
            "tts_engine": "elevenlabs" if self.config.elevenlabs_api_key else "gtts",
            "background_music": bool(self.config.background_music_path),
        }
        logger.info(f"Video created: {video_path}")

        # --- Step 5: Upload (optional) ---
        if upload:
            logger.info("Step 5: Uploading to YouTube")
            self.uploader.authenticate()
            upload_result = self.uploader.upload_short(
                video_path=video_path,
                title=script.title,
                description=script.description,
                tags=script.tags,
                privacy_status=privacy_status,
            )
            results["steps"]["upload"] = upload_result
            logger.info(f"Uploaded: {upload_result['url']}")
        else:
            results["steps"]["upload"] = {"skipped": True, "reason": "upload=False"}
            logger.info("Step 5: Upload skipped (set upload=True to enable)")

        logger.info(f"=== Agent Run {run_id} complete ===")
        return results

    def fetch_only(self, category_id: str = None) -> list[VideoInfo]:
        """Only fetch trending videos (for preview/debugging)."""
        videos = self.fetcher.fetch_trending(
            max_results=self.config.trending_fetch_count,
            category_id=category_id,
        )
        shorts = self.fetcher.search_trending_shorts(
            max_results=self.config.trending_fetch_count,
        )
        return videos + shorts

    def generate_only(self, topic: str = None) -> ShortScript:
        """Fetch + analyze + generate script without creating a video."""
        all_videos = self.fetch_only()
        analysis = self.generator.analyze_trends(all_videos)
        return self.generator.generate_short_script(
            trend_analysis=analysis,
            reference_videos=all_videos,
            topic_hint=topic,
            max_duration=self.config.short_max_duration,
        )
