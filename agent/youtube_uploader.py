"""Upload YouTube Shorts via the YouTube Data API v3 with OAuth 2.0."""

import logging
import os
import time
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

logger = logging.getLogger(__name__)

# Required OAuth scopes for uploading
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

# Retry configuration for resumable uploads
MAX_RETRIES = 5
RETRY_BACKOFF_FACTOR = 2


class YouTubeUploader:
    """Handles OAuth authentication and video uploads to YouTube."""

    def __init__(self, client_secrets_path: str, token_path: str = "token.json"):
        self.client_secrets_path = client_secrets_path
        self.token_path = token_path
        self.youtube = None

    def authenticate(self):
        """Authenticate with YouTube using OAuth 2.0.

        On first run, opens a browser for user consent. Subsequent runs
        use the cached token.
        """
        creds = None

        # Load existing token
        if os.path.exists(self.token_path):
            creds = Credentials.from_authorized_user_file(self.token_path, SCOPES)

        # Refresh or get new credentials
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                logger.info("Refreshing expired OAuth token")
                creds.refresh(Request())
            else:
                if not os.path.exists(self.client_secrets_path):
                    raise FileNotFoundError(
                        f"OAuth client secrets not found: {self.client_secrets_path}\n"
                        "Download from Google Cloud Console > APIs & Credentials > "
                        "OAuth 2.0 Client IDs > Download JSON"
                    )
                logger.info("Starting OAuth flow — a browser window will open")
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.client_secrets_path, SCOPES
                )
                creds = flow.run_local_server(port=0)

            # Save token for future runs
            with open(self.token_path, "w") as token_file:
                token_file.write(creds.to_json())
            logger.info("OAuth token saved")

        self.youtube = build("youtube", "v3", credentials=creds)
        logger.info("YouTube upload client authenticated")
        return self

    def upload_short(
        self,
        video_path: str,
        title: str,
        description: str,
        tags: list[str] = None,
        category_id: str = "22",  # "People & Blogs"
        privacy_status: str = "private",  # Start as private for safety
    ) -> dict:
        """Upload a video as a YouTube Short.

        Args:
            video_path: Path to the MP4 file.
            title: Video title (max 100 chars recommended).
            description: Video description.
            tags: List of tags.
            category_id: YouTube category ID.
            privacy_status: "private", "unlisted", or "public".

        Returns:
            dict with video_id and url of the uploaded video.
        """
        if not self.youtube:
            raise RuntimeError("Not authenticated. Call authenticate() first.")

        video_path = Path(video_path)
        if not video_path.exists():
            raise FileNotFoundError(f"Video file not found: {video_path}")

        # Add #Shorts to title/description to signal YouTube this is a Short
        if "#Shorts" not in title and "#shorts" not in title.lower():
            title = f"{title} #Shorts"

        if "#Shorts" not in description:
            description = f"{description}\n\n#Shorts"

        logger.info(f"Uploading Short: '{title}' ({privacy_status})")

        body = {
            "snippet": {
                "title": title[:100],
                "description": description[:5000],
                "tags": (tags or [])[:30],
                "categoryId": category_id,
            },
            "status": {
                "privacyStatus": privacy_status,
                "selfDeclaredMadeForKids": False,
            },
        }

        media = MediaFileUpload(
            str(video_path),
            mimetype="video/mp4",
            resumable=True,
            chunksize=1024 * 1024,  # 1 MB chunks
        )

        request = self.youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
        )

        # Execute resumable upload with retries
        response = self._execute_upload(request)

        video_id = response["id"]
        result = {
            "video_id": video_id,
            "url": f"https://www.youtube.com/shorts/{video_id}",
            "title": title,
            "privacy_status": privacy_status,
        }

        logger.info(f"Upload complete: {result['url']}")
        return result

    def _execute_upload(self, request) -> dict:
        """Execute a resumable upload with exponential backoff retries."""
        response = None
        retries = 0

        while response is None:
            try:
                status, response = request.next_chunk()
                if status:
                    progress = int(status.progress() * 100)
                    logger.info(f"Upload progress: {progress}%")
            except Exception as e:
                retries += 1
                if retries > MAX_RETRIES:
                    raise RuntimeError(
                        f"Upload failed after {MAX_RETRIES} retries: {e}"
                    ) from e
                wait_time = RETRY_BACKOFF_FACTOR ** retries
                logger.warning(
                    f"Upload error (retry {retries}/{MAX_RETRIES}), "
                    f"waiting {wait_time}s: {e}"
                )
                time.sleep(wait_time)

        return response

    def update_video_status(self, video_id: str, privacy_status: str) -> dict:
        """Update the privacy status of an uploaded video."""
        if not self.youtube:
            raise RuntimeError("Not authenticated. Call authenticate() first.")

        response = self.youtube.videos().update(
            part="status",
            body={
                "id": video_id,
                "status": {"privacyStatus": privacy_status},
            },
        ).execute()

        logger.info(f"Video {video_id} status updated to {privacy_status}")
        return response
