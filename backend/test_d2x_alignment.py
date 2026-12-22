import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import d2x_alignment as alignment


class D2XRuntimeTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.file=self.root/"data/corpus/alignment/x_profile.json"
        self.file.parent.mkdir(parents=True)
        self.p={"schema":1,"features":{"posts":100,"median_chars":38,
                    "rates":{k:0.25 for k in alignment.RATE_KEYS}},
                "contexts":{},"ignored":"INJECTED RAW TEXT"}
        self.file.write_text(json.dumps(self.p))

    def test_opt_in_and_mode_and_budget(self):
        with patch.dict(os.environ,{"D2X_ALIGNMENT_ENABLED":"false"}):
            self.assertEqual(alignment.augment("baseline","conversation",self.root,10000),"baseline")
        with patch.dict(os.environ,{"D2X_ALIGNMENT_ENABLED":"true"}):
            text=alignment.augment("baseline","conversation",self.root,10000)
            self.assertIn("25.0",text)
            self.assertTrue(text.startswith("baseline"))
            self.assertNotIn("INJECTED RAW TEXT",text)
            self.assertEqual(alignment.augment("baseline","assistant",self.root,10000),"baseline")
            self.assertEqual(alignment.augment("baseline","conversation",self.root,9),"baseline")

    def test_fail_closed(self):
        with patch.dict(os.environ,{"D2X_ALIGNMENT_ENABLED":"true"}):
            for invalid in ({"schema":1}, {"schema":2}, {"schema":1,"features":{"posts":1}},
                            {"schema":1,"features":{**self.p["features"],"rates":{k:float("nan") for k in alignment.RATE_KEYS}}}):
                self.file.write_text(json.dumps(invalid))
                self.assertEqual(alignment.block(self.root),"")
            self.file.unlink()
            self.assertEqual(alignment.block(self.root),"")
