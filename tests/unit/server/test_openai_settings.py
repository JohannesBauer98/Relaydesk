import os
import unittest
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet

from server.integrations.openai.settings import fingerprint, initialize


class OpenAIUpgrade(unittest.TestCase):
    def test_import_once_and_detect_wrong_storage_key(self):
        storage = Fernet.generate_key()
        db = Mock()
        db.execute.return_value.fetchall.return_value = []
        with patch.dict(
            os.environ,
            OPENAI_STORAGE_KEY=storage.decode(),
            OPENAI_MODEL="legacy-model",
            OPENAI_API_KEY="sample-secret",
        ):
            initialize(db)
            model, encrypted, tag = db.execute.call_args_list[1].args[1]
            self.assertEqual(model, "legacy-model")
            self.assertEqual(Fernet(storage).decrypt(encrypted), b"sample-secret")
            self.assertEqual(tag, fingerprint(b"sample-secret"))
            db.reset_mock()
            db.execute.return_value.fetchall.return_value = [(1, encrypted, None), (2, None, None)]
            os.environ["OPENAI_API_KEY"] = "different-secret"
            initialize(db)
            self.assertEqual(db.execute.call_args_list[1].args[1], (tag, 1))
            self.assertEqual(db.execute.call_count, 3)
            db.execute.return_value.fetchall.return_value = [(1, None, None), (2, encrypted, tag)]
            os.environ["OPENAI_STORAGE_KEY"] = Fernet.generate_key().decode()
            with self.assertRaisesRegex(RuntimeError, "Restore"):
                initialize(db)
