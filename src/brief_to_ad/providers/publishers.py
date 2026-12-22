import json
import shutil
from pathlib import Path
from typing import Protocol

from brief_to_ad.config import Settings
from brief_to_ad.models import JobSpec, Script

YOUTUBE_SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


class Publisher(Protocol):
    def publish(self, video: Path, name: str, spec: JobSpec, script: Script) -> str:
        """Put the video online and return where it is."""


def get_publisher(settings: Settings) -> Publisher:
    if settings.publisher == "youtube":
        return YouTube(settings.youtube_token)
    return Folder(settings.runs_dir / "published")


def description(spec: JobSpec, script: Script) -> str:
    parts = [script.caption, str(spec.landing_url or ""), " ".join(_tags(script))]
    return "\n\n".join(part for part in parts if part)


def _tags(script: Script) -> list[str]:
    return ["#" + tag.lstrip("#").replace(" ", "") for tag in script.hashtags]


class Folder:
    """Copies the video next to a JSON file with its post text, for uploading by hand."""

    def __init__(self, folder: Path):
        self.folder = folder

    def publish(self, video: Path, name: str, spec: JobSpec, script: Script) -> str:
        self.folder.mkdir(parents=True, exist_ok=True)
        target = self.folder / f"{spec.id}-{name}.mp4"
        shutil.copyfile(video, target)
        post = {"title": spec.product_name, "description": description(spec, script)}
        target.with_suffix(".json").write_text(json.dumps(post, indent=2), encoding="utf-8")
        return str(target)


class YouTube:
    """Uploads as private. Flip it to public in YouTube Studio once someone has seen it there."""

    def __init__(self, token: Path, service=None):
        self.token = token
        self.service = service

    def publish(self, video: Path, name: str, spec: JobSpec, script: Script) -> str:
        from googleapiclient.http import MediaFileUpload

        service = self.service or self.connect()
        request = service.videos().insert(
            part="snippet,status",
            body={
                "snippet": {
                    "title": f"{spec.product_name}: {spec.key_message}"[:100],
                    "description": description(spec, script),
                    "tags": [tag.lstrip("#") for tag in script.hashtags],
                },
                "status": {
                    "privacyStatus": "private",
                    "selfDeclaredMadeForKids": False,
                    "containsSyntheticMedia": True,
                },
            },
            media_body=MediaFileUpload(str(video), mimetype="video/mp4", resumable=True),
        )
        response = None
        while response is None:
            _, response = request.next_chunk(num_retries=3)
        return f"https://youtu.be/{response['id']}"

    def connect(self):
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        if not self.token.exists():
            raise RuntimeError("Run `brief-to-ad youtube-login client_secret.json` first")
        credentials = Credentials.from_authorized_user_file(str(self.token), YOUTUBE_SCOPES)
        if not credentials.valid:
            credentials.refresh(Request())
            self.token.write_text(credentials.to_json())
        return build("youtube", "v3", credentials=credentials)


def youtube_login(client_secret: Path, token: Path) -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(str(client_secret), YOUTUBE_SCOPES)
    credentials = flow.run_local_server(port=0)
    token.touch(mode=0o600)
    token.write_text(credentials.to_json())
