"""Local audio playback adapter for countdown completion."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import QSoundEffect

from kairivum.infrastructure.resources import find_optional_asset


class AudioPlayer(Protocol):
    """Testable audio playback interface."""

    def play_completion_chime(self) -> bool:
        """Request single-shot playback of the completion chime; returns True if started."""
        ...


class QtAudioPlayer:
    """Non-blocking single-shot local WAV player backed by Qt Multimedia."""

    DEFAULT_FILENAME = "chime.wav"
    DEFAULT_VOLUME = 0.55

    def __init__(self, sound_path: Path | None = None, volume: float = DEFAULT_VOLUME) -> None:
        self._sound_path = (
            sound_path
            if sound_path is not None
            else find_optional_asset("sounds", self.DEFAULT_FILENAME)
        )
        self._volume = max(0.0, min(1.0, volume))
        self._effect: QSoundEffect | None = None

    @property
    def sound_path(self) -> Path | None:
        return self._sound_path

    def play_completion_chime(self) -> bool:
        if self._sound_path is None or not self._sound_path.is_file():
            return False

        try:
            if self._effect is None:
                effect = QSoundEffect()
                effect.setSource(QUrl.fromLocalFile(str(self._sound_path)))
                effect.setLoopCount(1)
                effect.setVolume(self._volume)
                self._effect = effect

            if self._effect.status() == QSoundEffect.Status.Error:
                return False

            self._effect.play()
            return True
        except Exception:
            return False
