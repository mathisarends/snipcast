from contextlib import AbstractAsyncContextManager
from pathlib import Path

from snipcast.features.playback.application.ports import PlaybackAdapters

from .groups import Groups, open_groups
from .local import LocalOutput, open_local_output
from .sonos import SonosOutput, open_sonos_output


class Outputs(PlaybackAdapters):
    def open_local(
        self, directory: Path, *, launch: bool
    ) -> AbstractAsyncContextManager[LocalOutput]:
        return open_local_output(directory, launch=launch)

    def open_sonos(
        self, kind: str, name: str
    ) -> AbstractAsyncContextManager[SonosOutput]:
        return open_sonos_output(kind, name)

    def discover_groups(self) -> AbstractAsyncContextManager[Groups]:
        return open_groups()
