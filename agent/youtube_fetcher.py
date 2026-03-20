"""Fetch trending YouTube videos and Shorts using the YouTube Data API v3."""

import logging
from dataclasses import dataclass
from googleapiclient.discovery import build

logger = logging.getLogger(__name__)


@dataclass
class VideoInfo:
    """Represents a fetched YouTube video's metadata."""
    video_id: str
    title: str
    description: str
    channel_title: str
    tags: list[str]
    view_count: int
    like_count: int
    comment_count: int
    duration: str
    category_id: str
    thumbnail_url: str
    is_short: bool

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video_id}"

    @property
    def engagement_score(self) -> float:
        """Simple engagement metric: (likes + comments) / views."""
        if self.view_count == 0:
            return 0.0
        return (self.like_count + self.comment_count) / self.view_count


class YouTubeFetcher:
    """Fetches trending videos and Shorts from YouTube."""

    def __init__(self, api_key: str, region_code: str = "US"):
        self.api_key = api_key
        self.region_code = region_code
        self.youtube = build("youtube", "v3", developerKey=api_key)

    def fetch_trending(self, max_results: int = 10, category_id: str = None) -> list[VideoInfo]:
        """Fetch currently trending videos."""
        logger.info(f"Fetching top {max_results} trending videos (region={self.region_code})")

        request_params = {
            "part": "snippet,statistics,contentDetails",
            "chart": "mostPopular",
            "regionCode": self.region_code,
            "maxResults": max_results,
        }
        if category_id:
            request_params["videoCategoryId"] = category_id

        response = self.youtube.videos().list(**request_params).execute()
        videos = [self._parse_video(item) for item in response.get("items", [])]
        logger.info(f"Fetched {len(videos)} trending videos")
        return videos

    def search_trending_shorts(self, max_results: int = 10, query: str = "trending shorts") -> list[VideoInfo]:
        """Search for popular Shorts (short-form vertical videos under 60s)."""
        logger.info(f"Searching for trending Shorts: '{query}'")

        search_response = self.youtube.search().list(
            part="id",
            q=query,
            type="video",
            videoDuration="short",  # Under 4 minutes; we filter further below
            order="viewCount",
            regionCode=self.region_code,
            maxResults=max_results * 2,  # Fetch extra to filter
        ).execute()

        video_ids = [
            item["id"]["videoId"]
            for item in search_response.get("items", [])
            if item["id"].get("videoId")
        ]

        if not video_ids:
            logger.warning("No Shorts found for query")
            return []

        # Get full details
        details_response = self.youtube.videos().list(
            part="snippet,statistics,contentDetails",
            id=",".join(video_ids),
        ).execute()

        videos = []
        for item in details_response.get("items", []):
            video = self._parse_video(item)
            # Filter to true Shorts (<=60 seconds)
            if video.is_short:
                videos.append(video)

        videos.sort(key=lambda v: v.view_count, reverse=True)
        logger.info(f"Found {len(videos)} Shorts")
        return videos[:max_results]

    def get_video_comments(self, video_id: str, max_results: int = 20) -> list[str]:
        """Fetch top comments for a video (useful for understanding audience sentiment)."""
        try:
            response = self.youtube.commentThreads().list(
                part="snippet",
                videoId=video_id,
                maxResults=max_results,
                order="relevance",
            ).execute()

            comments = []
            for item in response.get("items", []):
                comment_text = item["snippet"]["topLevelComment"]["snippet"]["textDisplay"]
                comments.append(comment_text)
            return comments
        except Exception as e:
            logger.warning(f"Could not fetch comments for {video_id}: {e}")
            return []

    def _parse_video(self, item: dict) -> VideoInfo:
        """Parse a YouTube API video resource into a VideoInfo."""
        snippet = item.get("snippet", {})
        stats = item.get("statistics", {})
        content = item.get("contentDetails", {})
        duration = content.get("duration", "PT0S")

        thumbnails = snippet.get("thumbnails", {})
        thumbnail_url = (
            thumbnails.get("maxres", {}).get("url")
            or thumbnails.get("high", {}).get("url")
            or thumbnails.get("default", {}).get("url", "")
        )

        return VideoInfo(
            video_id=item["id"] if isinstance(item["id"], str) else item["id"]["videoId"],
            title=snippet.get("title", ""),
            description=snippet.get("description", ""),
            channel_title=snippet.get("channelTitle", ""),
            tags=snippet.get("tags", []),
            view_count=int(stats.get("viewCount", 0)),
            like_count=int(stats.get("likeCount", 0)),
            comment_count=int(stats.get("commentCount", 0)),
            duration=duration,
            category_id=snippet.get("categoryId", ""),
            thumbnail_url=thumbnail_url,
            is_short=self._is_short_duration(duration),
        )

    @staticmethod
    def _is_short_duration(duration: str) -> bool:
        """Check if an ISO 8601 duration is 60 seconds or less."""
        # Parse PT#M#S format
        import re
        match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", duration)
        if not match:
            return False
        hours = int(match.group(1) or 0)
        minutes = int(match.group(2) or 0)
        seconds = int(match.group(3) or 0)
        total_seconds = hours * 3600 + minutes * 60 + seconds
        return 0 < total_seconds <= 60
