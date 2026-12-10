from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from genie_assistant.audio.voice_debug import VoiceDebugStore


class VoiceDebugStoreTests(unittest.TestCase):
    def test_retention_removes_old_pairs_and_keeps_newest(self):
        with TemporaryDirectory() as directory:
            store = VoiceDebugStore(Path(directory), retention=2)
            for index in range(3):
                name = store.new_recording()
                store.save_raw(name, np.full(160, index / 10, dtype=np.float32), 16000)
                store.save_prepared(name, store.latest("raw").read_bytes())
            self.assertEqual(len(list((Path(directory) / "raw").glob("*.wav"))), 2)
            self.assertEqual(len(list((Path(directory) / "prepared").glob("*.wav"))), 2)
