"""Speech output threading and engine lifecycle tests."""

import logging
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from genie_assistant.tts.provider import Pyttsx3TextToSpeechProvider
from genie_assistant.tts.speaker import AssistantSpeaker


class SpeakerTests(unittest.TestCase):
    def test_manual_reading_does_not_queue_behind_other_speech(self):
        entered=threading.Event();release=threading.Event();calls=[]
        class Provider:
            provider_name='test'
            def speak(self,text,*,language):
                calls.append(text);entered.set();release.wait(2)
        speaker=AssistantSpeaker(Provider(),logger=logging.getLogger('tts-test'))
        worker=threading.Thread(target=speaker.speak,args=('Assistant reply',),kwargs={'language':'en'})
        worker.start()
        try:
            self.assertTrue(entered.wait(1))
            started=time.monotonic()
            self.assertFalse(speaker.speak_if_idle('Review',language='en'))
            self.assertLess(time.monotonic()-started,.2)
            self.assertEqual(calls,['Assistant reply'])
        finally:
            release.set();worker.join(2)

    def test_calls_from_different_threads_use_one_provider_thread(self):
        class Provider:
            provider_name = "test"

            def __init__(self):
                self.calls = []

            def speak(self, text, *, language):
                self.calls.append((text, language, threading.get_ident()))

        provider = Provider()
        speaker = AssistantSpeaker(provider, logger=logging.getLogger("tts-test"))
        callers = [threading.Thread(target=speaker.speak, args=(text,), kwargs={"language": "en"})
                   for text in ("First message", "Second message")]
        for caller in callers:
            caller.start()
        for caller in callers:
            caller.join(timeout=2)
            self.assertFalse(caller.is_alive())
        self.assertEqual(len(provider.calls), 2)
        self.assertEqual(len({call[2] for call in provider.calls}), 1)

    def test_windows_speaks_consecutive_replies_with_separate_engines(self):
        engines = []

        class Engine:
            def __init__(self):
                self.messages = []
                self.events = {}
                engines.append(self)

            def connect(self, event, callback):
                self.events[event] = callback

            def getProperty(self, name):
                return [] if name == "voices" else None

            def say(self, text):
                self.messages.append(text)

            def runAndWait(self):
                if len(engines) == 1 and len(self.messages) > 1:
                    return  # Reused SAPI engines can silently skip the next reply.
                self.events["started-word"]("utterance", 0, 4)

        module = SimpleNamespace(engine=SimpleNamespace(Engine=Engine))
        with patch("genie_assistant.tts.provider.sys.platform", "win32"), patch(
            "genie_assistant.tts.provider.importlib.import_module", return_value=module
        ):
            provider = Pyttsx3TextToSpeechProvider(logger=logging.getLogger("tts-test"))
            levels = []
            provider.set_activity_callback(levels.append)
            speaker = AssistantSpeaker(provider, logger=logging.getLogger("tts-test"))
            speaker.speak("First reply", language="en")
            speaker.speak("Second reply", language="en")

        self.assertEqual([engine.messages for engine in engines], [["First reply"], ["Second reply"]])
        self.assertEqual(len(levels), 4)

    def test_non_windows_engine_is_reused(self):
        engines = []

        class Engine:
            def __init__(self):
                engines.append(self)

            def connect(self, event, callback):
                pass

            def getProperty(self, name):
                return []

            def say(self, text):
                pass

            def runAndWait(self):
                pass

        module = SimpleNamespace(init=Engine)
        with patch("genie_assistant.tts.provider.sys.platform", "linux"), patch(
            "genie_assistant.tts.provider.importlib.import_module", return_value=module
        ):
            provider = Pyttsx3TextToSpeechProvider(logger=logging.getLogger("tts-test"))
            provider.speak("First", language="en")
            provider.speak("Second", language="en")

        self.assertEqual(len(engines), 1)


if __name__ == "__main__":
    unittest.main()
