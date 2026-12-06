"""Local audio playback adapter for countdown completion and mechanical Start/Stop ticks."""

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

    def play_button_click(self, *, is_start: bool = True) -> bool:
        """Request mechanical watch tick (Start) or tock (Stop); returns True if started."""
        ...


class QtAudioPlayer:
    """Non-blocking single-shot local WAV player backed by Qt Multimedia."""

    DEFAULT_FILENAME = "chime.wav"
    TICK_FILENAME = "tick.wav"
    TOCK_FILENAME = "tock.wav"
    DEFAULT_VOLUME = 0.55
    TICK_VOLUME = 0.22

    def __init__(
        self,
        sound_path: Path | None = None,
        volume: float = DEFAULT_VOLUME,
        *,
        tick_path: Path | None = None,
        tock_path: Path | None = None,
        tick_volume: float = TICK_VOLUME,
    ) -> None:
        self._sound_path = (
            sound_path
            if sound_path is not None
            else find_optional_asset("sounds", self.DEFAULT_FILENAME)
        )
        self._tick_path = (
            tick_path
            if tick_path is not None
            else find_optional_asset("sounds", self.TICK_FILENAME)
        )
        self._tock_path = (
            tock_path
            if tock_path is not None
            else find_optional_asset("sounds", self.TOCK_FILENAME)
        )
        self._volume = max(0.0, min(1.0, volume))
        self._tick_volume = max(0.0, min(1.0, tick_volume))
        self._effect: QSoundEffect | None = None
        self._tick_effect: QSoundEffect | None = None
        self._tock_effect: QSoundEffect | None = None

    @property
    def sound_path(self) -> Path | None:
        return self._sound_path

    @property
    def tick_path(self) -> Path | None:
        return self._tick_path

    @property
    def tock_path(self) -> Path | None:
        return self._tock_path

    def play_completion_chime(self) -> bool:
        effect, started = self._play_single_shot(
            self._effect, self._sound_path, self._volume
        )
        self._effect = effect
        return started

    def play_button_click(self, *, is_start: bool = True) -> bool:
        if is_start:
            effect, started = self._play_single_shot(
                self._tick_effect, self._tick_path, self._tick_volume
            )
            self._tick_effect = effect
            return started
        effect, started = self._play_single_shot(
            self._tock_effect, self._tock_path, self._tick_volume
        )
        self._tock_effect = effect
        return started

    @staticmethod
    def _play_single_shot(
        existing: QSoundEffect | None,
        path: Path | None,
        volume: float,
    ) -> tuple[QSoundEffect | None, bool]:
        if path is None or not path.is_file():
            return existing, False

        try:
            effect = existing
            if effect is None:
                effect = QSoundEffect()
                effect.setSource(QUrl.fromLocalFile(str(path)))
                effect.setLoopCount(1)
                effect.setVolume(volume)

            if effect.status() == QSoundEffect.Status.Error:
                return effect, False

            effect.play()
            return effect, True
        except Exception:
            return existing, False
