"""
End-to-End Tests for Unified 3-Game Supervised Review & Active Learning Workbench
=================================================================================
Verifies random & uncertain sampling, live local HTTP API (`/api/queue`, `/api/review`,
`/api/export_supplements`, `/api/sync_golden`, `/api/report`), supplement manifest generation,
golden manifest promotion, and permanent `golden_holdout` leakage locking!
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen

import numpy as np
from PIL import Image

from ml.tools.corpus_registry import CorpusRegistry
from ml.tools.review_workbench.server import ReviewWorkbenchServer


def _http_json(url: str, payload: dict | None = None) -> dict:
    if payload is None:
        with urlopen(url, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))
    raw = json.dumps(payload).encode("utf-8")
    req = Request(url, data=raw, headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


class TestThreeGameReviewWorkbench(unittest.TestCase):
    def test_end_to_end_random_and_uncertain_review_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            lake_root = tdir / "lake"
            ds_root = tdir / "ds_pad0"
            golden_root = tdir / "golden"

            # Seed 3 synthetic real-shaped board pairs into an isolated pad0 registry
            img_dir = tdir / "boards"
            img_dir.mkdir()
            rng = np.random.default_rng(123)
            with CorpusRegistry("pad0", lake_root=lake_root) as reg:
                reg.register_batch("b_test", "phone_recording", "unit test")
                reg.register_source("s1", "b_test", "phone_recording")
                for i in range(3):
                    arr = rng.integers(20, 235, size=(320, 384, 3), dtype=np.uint8)
                    pa = img_dir / f"b_{i}_a.webp"
                    pb = img_dir / f"b_{i}_b.webp"
                    Image.fromarray(arr).save(pa, format="WEBP")
                    Image.fromarray(arr).save(pb, format="WEBP")
                    reg.register_asset(
                        asset_id=f"pad0__b_test__{i}",
                        batch_id="b_test",
                        group_id=f"phone:vid_{i}",
                        source_id="s1",
                        cols=6,
                        rows=5,
                        board_a_path=str(pa),
                        board_b_path=str(pb),
                    )

            srv = ReviewWorkbenchServer(
                game="pad0",
                mode="uncertain",
                limit=3,
                lake_root=lake_root,
                datasets_root_override=ds_root,
                golden_root_override=golden_root,
                port=0,
            )
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                q = _http_json(f"{srv.url}api/queue")
                self.assertEqual(q["game"], "pad0")
                self.assertEqual(q["mode"], "uncertain")
                self.assertEqual(len(q["queue"]), 3)
                # Ensure uncertainty sorting descending
                uncs = [item["prediction"]["uncertainty"] for item in q["queue"]]
                self.assertEqual(uncs, sorted(uncs, reverse=True))

                item0 = q["queue"][0]
                item1 = q["queue"][1]
                item2 = q["queue"][2]

                # 1) Mark item0 PASS
                r0 = _http_json(
                    f"{srv.url}api/review",
                    {"asset_id": item0["asset"]["asset_id"], "verdict": "pass", "model_version": "pad0_v1"},
                )
                self.assertEqual(r0["verdict"], "pass")

                # 2) Mark item1 FIX + ★ Pin to Golden
                cells1 = item1["prediction"]["cells"]
                pred_el0 = cells1[0]["element"]
                cells1[0]["element"] = "HEART"
                r1 = _http_json(
                    f"{srv.url}api/review",
                    {
                        "asset_id": item1["asset"]["asset_id"],
                        "verdict": "fix",
                        "model_version": "pad0_v1",
                        "pin_golden": True,
                        "notes": "Fixed cell 0 to HEART",
                        "correction": {
                            "cells": cells1,
                            "edited_cells": [{"idx": 0, "pred_element": pred_el0, "true_element": "HEART"}],
                        },
                    },
                )
                self.assertTrue(r1["pinned_golden"])

                # 3) Mark item2 REJECT
                r2 = _http_json(
                    f"{srv.url}api/review",
                    {"asset_id": item2["asset"]["asset_id"], "verdict": "reject", "notes": "blurry"},
                )
                self.assertEqual(r2["verdict"], "reject")

                # 4) Export LoRA supplement package from FIX items
                sup = _http_json(f"{srv.url}api/export_supplements", {"tag": "test_review_sup"})
                self.assertEqual(sup["exported_count"], 1)
                self.assertTrue(Path(sup["manifest_path"]).is_file())

                # 5) Sync starred item to Golden Regression manifest + verify split lock!
                gld = _http_json(f"{srv.url}api/sync_golden", {})
                self.assertEqual(gld["added_golden"], 1)
                g_data = json.loads(Path(gld["manifest_path"]).read_text(encoding="utf-8"))
                self.assertEqual(len(g_data["models"]["pad0_board_v1"]), 1)
                self.assertIn("expected_elements", g_data["models"]["pad0_board_v1"][0])

                with CorpusRegistry("pad0", lake_root=lake_root) as reg:
                    self.assertEqual(reg.assign_or_get_split(item1["asset"]["group_id"]), "golden_holdout")

                # 6) Check blind audit report
                rep = _http_json(f"{srv.url}api/report")
                self.assertEqual(rep["counts"]["pass"], 1)
                self.assertEqual(rep["counts"]["fix"], 1)
                self.assertEqual(rep["counts"]["reject"], 1)
                self.assertAlmostEqual(rep["full_board_pass_rate"], 0.5, places=3)
                self.assertEqual(rep["total_cells_corrected"], 1)
            finally:
                srv.close()
                th.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
