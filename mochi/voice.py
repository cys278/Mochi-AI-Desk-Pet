"""Push-to-talk voice input using Apple's on-device speech recognition.

Design choice: push-to-talk (click the mic) instead of an always-listening "Hey Mochi" wake word.
An always-on mic in an app that also watches your screen is a privacy and battery cost we don't
want, and on-device recognition means audio never leaves your Mac either.
"""
from __future__ import annotations

import plistlib
from pathlib import Path

from PySide6.QtCore import QObject, Signal

APP_PLIST = Path.home() / "Applications" / "Mochi.app" / "Contents" / "Info.plist"
_AUTHORIZED, _NOT_DETERMINED = 3, 0


def supported() -> tuple[bool, str]:
    """(ok, reason). macOS kills apps that use the mic without a usage description, so check first."""
    try:
        import AVFoundation  # noqa: F401
        import Speech  # noqa: F401
    except Exception:
        return False, "Voice needs an update: run ./setup.sh again."
    try:
        info = plistlib.loads(APP_PLIST.read_bytes())
        if APP_PLIST.exists() and not ("NSMicrophoneUsageDescription" in info
                                       and "NSSpeechRecognitionUsageDescription" in info):
            return False, "Voice needs a one-time app update: run ./setup.sh again."
    except (OSError, plistlib.InvalidFileException):
        pass
    return True, ""


class VoiceInput(QObject):
    partial = Signal(str)       # live transcript while you talk
    final = Signal(str)         # what you said
    failed = Signal(str)
    listening = Signal(bool)
    _authorized = Signal(int)

    def __init__(self):
        super().__init__()
        self._engine = self._request = self._task = None
        self._last = ""
        self._done = True
        self._authorized.connect(self._on_auth)

    def start(self):
        import Speech
        status = Speech.SFSpeechRecognizer.authorizationStatus()
        if status == _NOT_DETERMINED:
            Speech.SFSpeechRecognizer.requestAuthorization_(lambda st: self._authorized.emit(int(st)))
        elif status == _AUTHORIZED:
            self._begin()
        else:
            self.failed.emit("Speech recognition is turned off for Mochi. Turn it on in System Settings → "
                             "Privacy & Security → Speech Recognition.")

    def _on_auth(self, status: int):
        if status == _AUTHORIZED:
            self._begin()
        else:
            self.failed.emit("No problem, voice stays off. You can still type to me 🍡")

    def _begin(self):
        try:
            import AVFoundation
            import Speech
            from Foundation import NSLocale
            rec = Speech.SFSpeechRecognizer.alloc().initWithLocale_(NSLocale.localeWithLocaleIdentifier_("en-US"))
            if rec is None or not rec.isAvailable():
                self.failed.emit("Speech recognition isn't available right now.")
                return
            req = Speech.SFSpeechAudioBufferRecognitionRequest.alloc().init()
            req.setShouldReportPartialResults_(True)
            if rec.supportsOnDeviceRecognition():
                req.setRequiresOnDeviceRecognition_(True)  # audio never leaves the Mac
            engine = AVFoundation.AVAudioEngine.alloc().init()
            node = engine.inputNode()
            fmt = node.outputFormatForBus_(0)

            def tap(buffer, when):
                req.appendAudioPCMBuffer_(buffer)
            node.installTapOnBus_bufferSize_format_block_(0, 1024, fmt, tap)
            engine.prepare()
            ok, err = engine.startAndReturnError_(None)
            if not ok:
                self.failed.emit("I couldn't open the microphone. Allow Mochi under Privacy & Security → Microphone.")
                return

            def handler(result, error):
                if result is not None:
                    self._last = str(result.bestTranscription().formattedString())
                    self.partial.emit(self._last)
                    if result.isFinal():
                        self._finish()
                elif error is not None:
                    self._finish()
            self._engine, self._request, self._rec = engine, req, rec
            self._last, self._done = "", False
            self._task = rec.recognitionTaskWithRequest_resultHandler_(req, handler)
            self.listening.emit(True)
        except Exception as e:  # never let voice take Mochi down
            self.failed.emit(f"Voice input hit a snag: {e}")

    def stop(self):
        """Stop listening; the final transcript arrives through `final`."""
        if self._engine is None:
            return
        try:
            self._engine.stop()
            self._engine.inputNode().removeTapOnBus_(0)
            self._request.endAudio()
        except Exception:
            self._finish()

    def _finish(self):
        if self._done:
            return
        self._done = True
        try:
            if self._engine is not None and self._engine.isRunning():
                self._engine.stop()
                self._engine.inputNode().removeTapOnBus_(0)
        except Exception:
            pass
        self._engine = self._request = self._task = None
        self.listening.emit(False)
        self.final.emit(self._last.strip())

    @property
    def active(self) -> bool:
        return not self._done
