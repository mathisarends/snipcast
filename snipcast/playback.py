from sonosify import SpeakerClient

from .models import Episode


async def play_episode(
    speaker: SpeakerClient, episode: Episode, offset_ms: int
) -> None:
    if episode.audio is None:
        raise ValueError(
            f"No audio for {episode.title!r}. Configure the RSS feed for {episode.show_id} and sync again."
        )
    await speaker.play_uri(str(episode.audio.url), title=episode.title)
    if seconds := offset_ms // 1000:
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        await speaker.seek(f"{hours}:{minutes:02}:{seconds:02}")
