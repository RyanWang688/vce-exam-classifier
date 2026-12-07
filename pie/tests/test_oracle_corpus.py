from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from vce_pie.oracle.corpus import DevCorpus, TITAN_COMMIT
from vce_pie.oracle.study import discover


class OracleCorpusTests(TestCase):
    def test_only_vcaa_dev_identity_is_opened(self):
        with TemporaryDirectory() as private:
            root=Path(private)
            rows=[]
            for i,(split,owner,role) in enumerate((
                ("dev","vcaa","vce"),("holdout","vcaa","vce"),("val","vcaa","vce"),
                ("blind_vcaa","vcaa","vce"),("dev","private","vce"),("dev","vcaa","non_exam:report"),
            ),1):
                rows.append({"sha":str(i)*64,"family":str(i),"year":2025,"exam":"1",
                             "subject_hint":"Mathematical Methods","publisher":owner,"set":split,"input_type":role})
            split_path=root/"split.json"
            split_path.write_text(json.dumps({"papers":rows}),encoding="utf-8")
            digest=sha256(split_path.read_bytes()).hexdigest()
            (root/"_run.json").write_text(json.dumps({"served_commit":TITAN_COMMIT,
                "split_sha256":digest,"integrity":"ok"}),encoding="utf-8")
            allowed=rows[0]["sha"]
            asset_id="figure-linked"
            asset_name=allowed[:12]+"-review.png"
            (root/asset_name).write_bytes(b"synthetic pilot asset")
            bank={
                "paper":{"paper_id":allowed,"year":2025,"subject":"Mathematical Methods","publisher":"VCAA",
                         "info":{"sitting":"main"}},
                "questions":[{"source_id":"local-id","question_number":1,"marks":2,"text":"Find a result.",
                              "sub_parts":[{"label":"a","text":"State a condition.","marks":1},
                                           {"label":"b","text":"Using part a. explain the result.","marks":1}],
                              "snapshot_asset":asset_id,"topic":"unknown"}],
                "assets":[{"id":asset_id,"file":asset_name,"owner":"local-id"}],
            }
            (root/(allowed[:12]+".bank.json")).write_text(json.dumps(bank),encoding="utf-8")
            # The disallowed entries intentionally have no readable bank file.
            with patch("vce_pie.oracle.corpus.SPLIT_SHA",digest):
                corpus=DevCorpus(split_path,root)
                self.assertEqual(tuple(corpus.allowed),(allowed,))
                metrics,raw=discover(corpus)
                self.assertEqual(metrics["funnel"]["structure_candidates"],1)
                self.assertEqual(metrics["funnel"]["condition_screen_candidates"],0)
                self.assertEqual(metrics["source"]["old_dev_reports_metadata_only"],1)
                self.assertEqual(raw[0].subquestion_dependencies,(("b","a"),))
                with self.assertRaises(ValueError):
                    corpus.path(corpus.entries[-1],rows[-1]["sha"][:12]+".bank.json")
                with self.assertRaises(ValueError):
                    corpus.path(corpus.allowed[allowed],allowed[:12]+"/../other.json")

    def test_manifest_hash_precedes_bank_access(self):
        with TemporaryDirectory() as private:
            p=Path(private)/"not-v4.json"
            p.write_text("{}",encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"frozen Split v4"):
                DevCorpus(p,Path(private)/"missing")
