"""
Multithreaded zero-dependency HTTP/JSON REST server for `ml.tools.v3_annotator`.

Serves the 4-View HTML5 Canvas Workbench (`static/index.html`) and exposes fast JSON endpoints
for browsing Green/Amber/Red active-learning queues, saving/linting annotations, Undo/Redo,
same-video race propagation, Mode 2 thumbnail-wall batch assignment, and V3 golden export.
"""

from __future__ import annotations

import functools
import importlib
import io
import json
import mimetypes
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from PIL import Image

import ml.tools.v3_annotator.db as _db_mod
import ml.tools.v3_annotator.enemy_skill_tips as _tips_mod
import ml.tools.v3_annotator.ref_atlas as _ref_atlas_mod
import ml.tools.v3_annotator.schema_v3 as _schema_v3_mod
from ml.tools.v3_annotator.db import AnnotatorDB
from ml.tools.v3_annotator.exporter import (
    crop_cell_patch_64,
    export_v3_golden_dataset,
    export_verified_v4_dataset,
)
from ml.tools.v3_annotator.ref_atlas import ReferenceIconAtlas
from ml.tools.v3_annotator.schema_v3 import get_ui_schema_bundle, preview_parse_popup_lines

STATIC_DIR = Path(__file__).resolve().parent / "static"
REPO_ROOT = Path(__file__).resolve().parents[3]
_HOT_MTIMES: dict[str, float] = {
    "schema": Path(_schema_v3_mod.__file__).stat().st_mtime,
    "atlas": Path(_ref_atlas_mod.__file__).stat().st_mtime,
    "tips": Path(_tips_mod.__file__).stat().st_mtime,
}


def _maybe_hot_reload_atlas_and_schema(handler: Any) -> None:
    """Automatically reloads `schema_v3`, `enemy_skill_tips` & `ref_atlas` when edited on disk — zero manual restarts!"""
    s_mt = Path(_schema_v3_mod.__file__).stat().st_mtime
    a_mt = Path(_ref_atlas_mod.__file__).stat().st_mtime
    t_mt = Path(_tips_mod.__file__).stat().st_mtime
    if s_mt != _HOT_MTIMES["schema"]:
        _HOT_MTIMES["schema"] = s_mt
        importlib.reload(_schema_v3_mod)
        # Rebind reloaded lint & normalizer functions into `db` module so live saves accept new schema items without server restart!
        _db_mod.lint_and_normalize_board = _schema_v3_mod.lint_and_normalize_board
        _db_mod.lint_and_normalize_raw_scene = _schema_v3_mod.lint_and_normalize_raw_scene
        _db_mod.lint_and_normalize_source_crop = _schema_v3_mod.lint_and_normalize_source_crop
        _db_mod.lint_and_normalize_strip = _schema_v3_mod.lint_and_normalize_strip
        _db_mod.make_default_board_annotation = _schema_v3_mod.make_default_board_annotation
        _db_mod.preview_parse_popup_lines = _schema_v3_mod.preview_parse_popup_lines
    if t_mt != _HOT_MTIMES["tips"] or a_mt != _HOT_MTIMES["atlas"]:
        _HOT_MTIMES["tips"] = t_mt
        _HOT_MTIMES["atlas"] = a_mt
        importlib.reload(_tips_mod)
        importlib.reload(_ref_atlas_mod)
        type(handler).atlas = _ref_atlas_mod.ReferenceIconAtlas(
            repo_root=REPO_ROOT, cache_dir=handler.db.db_path.parent / "ref_icons"
        )


@functools.lru_cache(maxsize=2048)
def _render_cached_cell_png(media_path: str, cols: int, rows: int, cell_idx: int, mode: str) -> bytes:
    img = Image.open(media_path).convert("RGB")
    patch = crop_cell_patch_64(img, cols, rows, cell_idx, mode=mode)
    buf = io.BytesIO()
    patch.save(buf, format="WEBP", quality=90)
    return buf.getvalue()


class AnnotatorRequestHandler(BaseHTTPRequestHandler):
    db: AnnotatorDB
    atlas: ReferenceIconAtlas
    export_dir: Path
    v4_export_dir: Path
    allowed_media_roots: tuple[Path, ...]
    _v4_prelabeler: Any = None

    @classmethod
    def _get_v4_prelabeler(cls) -> Any:
        if cls._v4_prelabeler is None:
            from ml.tools.v3_annotator.prelabel_engine import V4OnnxPrelabeler
            cls._v4_prelabeler = V4OnnxPrelabeler(REPO_ROOT)
        return cls._v4_prelabeler

    def log_message(self, format: str, *args: Any) -> None:
        return  # Keep console clean during high-frequency patch thumbnail fetches

    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(self, data: bytes, content_type: str, cache_sec: int = 3600) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if cache_sec <= 0:
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self.send_header("Pragma", "no-cache")
        else:
            self.send_header("Cache-Control", f"public, max-age={cache_sec}")
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _is_safe_media_path(self, p: Path) -> bool:
        try:
            rp = p.resolve()
        except Exception:
            return False
        return any(rp == root or root in rp.parents for root in self.allowed_media_roots)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if route in ("/", "/index.html"):
                data = (STATIC_DIR / "index.html").read_bytes()
                return self._send_bytes(data, "text/html; charset=utf-8", cache_sec=0)

            if route in ("/dossier", "/dossier/", "/dossier/index.html"):
                _maybe_hot_reload_atlas_and_schema(self)
                dossier_html = REPO_ROOT / "backups" / "tos_enemy_skill_dossier" / "index.html"
                src_files = (
                    Path(_schema_v3_mod.__file__),
                    Path(_tips_mod.__file__),
                    Path(__file__).resolve().parent / "enemy_skill_dossier_data.py",
                    Path(__file__).resolve().parent / "build_enemy_skill_dossier.py",
                )
                latest_src = max((p.stat().st_mtime for p in src_files if p.is_file()), default=0.0)
                if (not dossier_html.is_file()) or (dossier_html.stat().st_mtime < latest_src):
                    from ml.tools.v3_annotator.build_enemy_skill_dossier import build_all_dossier_artifacts
                    build_all_dossier_artifacts(repo_root=REPO_ROOT, verify_code_symbols=False)
                return self._send_bytes(dossier_html.read_bytes(), "text/html; charset=utf-8", cache_sec=0)

            if route == "/dossier/json":
                from ml.tools.v3_annotator.enemy_skill_dossier_data import build_dossier_records
                return self._send_json(build_dossier_records())

            if route.startswith("/static/"):
                rel = route[len("/static/"):]
                fp = (STATIC_DIR / rel).resolve()
                if STATIC_DIR.resolve() not in fp.parents or not fp.is_file():
                    return self._send_json({"error": "Not found"}, 404)
                ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
                return self._send_bytes(fp.read_bytes(), f"{ctype}; charset=utf-8", cache_sec=0)

            if route == "/api/schema":
                _maybe_hot_reload_atlas_and_schema(self)
                return self._send_json(_schema_v3_mod.get_ui_schema_bundle())

            if route == "/api/ref_icon":
                _maybe_hot_reload_atlas_and_schema(self)
                grp = qs.get("group", ["ELEMENT"])[0].strip().upper()
                iid = qs.get("id", ["WATER"])[0].strip()
                if not grp or not iid or len(grp) > 24 or len(iid) > 64:
                    return self._send_json({"error": "Invalid icon params"}, 400)
                webp_bytes = self.atlas.get_icon_webp(grp, iid)
                return self._send_bytes(webp_bytes, "image/webp", cache_sec=86400)

            if route == "/api/stats":
                return self._send_json(self.db.get_dashboard_stats())

            if route == "/api/samples":
                kind_q = qs.get("kind", ["BOARD_PAIR"])[0]
                game_q = qs.get("game", ["tos"])[0]
                crop_only = (kind_q not in ("RAW_SCENE", "SOURCE_CROP")) and (qs.get("crop_verified_only", ["1"])[0] != "0")
                res = self.db.list_samples(
                    kind=kind_q,
                    game=game_q,
                    triage_tier=qs.get("triage", ["ALL"])[0],
                    status=qs.get("status", ["ALL"])[0],
                    mechanic=qs.get("mechanic", [""])[0],
                    video_id=qs.get("video_id", [""])[0],
                    search=qs.get("q", [""])[0],
                    crop_verified_only=crop_only,
                    limit=int(qs.get("limit", ["120"])[0]),
                    offset=int(qs.get("offset", ["0"])[0]),
                )
                return self._send_json(res)

            if route == "/api/team_bar_crop":
                sid = qs.get("sample_id", [""])[0].strip()
                s = self.db.get_sample(sid) if sid else None
                if s is None:
                    return self._send_json({"error": "Sample not found"}, 404)
                ext_p = Path(s.get("extra_media_path") or "") if s.get("extra_media_path") else None
                if ext_p and ext_p.is_file() and "team" in ext_p.stem.lower() and self._is_safe_media_path(ext_p):
                    ctype = mimetypes.guess_type(str(ext_p))[0] or "image/png"
                    return self._send_bytes(ext_p.read_bytes(), ctype, cache_sec=3600)
                # Fallback: slice 6-slot team portrait bar dynamically from parent RAW_SCENE if available
                p_raw_id = s.get("parent_raw_id") or ""
                raw_s = self.db.get_sample(p_raw_id) if p_raw_id else None
                if raw_s is not None:
                    rpa = Path(raw_s.get("media_a_path") or "")
                    tb = (raw_s.get("annotation") or {}).get("team_bar_box_norm", [0, 0, 0, 0])
                    if rpa.is_file() and self._is_safe_media_path(rpa) and len(tb) == 4 and (tb[2] - tb[0]) >= 0.15:
                        im = Image.open(rpa).convert("RGB")
                        w, h = im.size
                        crop = im.crop((
                            max(0, int(round(tb[0] * w))),
                            max(0, int(round(tb[1] * h))),
                            min(w, int(round(tb[2] * w))),
                            min(h, int(round(tb[3] * h))),
                        ))
                        buf = io.BytesIO()
                        crop.save(buf, format="WEBP", quality=92)
                        return self._send_bytes(buf.getvalue(), "image/webp", cache_sec=3600)
                return self._send_json({"error": "No team bar crop available"}, 404)

            if route.startswith("/api/sample/"):
                sid = urllib.parse.unquote(route[len("/api/sample/"):])
                s = self.db.get_sample(sid)
                if s is None:
                    return self._send_json({"error": "Sample not found"}, 404)
                return self._send_json(s)

            if route == "/api/clusters":
                cid_raw = qs.get("cluster_id", [""])[0]
                cid = int(cid_raw) if cid_raw not in ("", "ALL") else None
                game_q = qs.get("game", ["tos"])[0]
                grp_q = qs.get("group", ["RACE"])[0]
                crop_only = qs.get("crop_verified_only", ["1"])[0] != "0"
                res = self.db.list_patch_clusters(
                    target_group=grp_q,
                    game=game_q,
                    crop_verified_only=crop_only,
                    cluster_id=cid,
                    unassigned_only=(qs.get("unassigned", ["0"])[0] == "1"),
                    limit=int(qs.get("limit", ["80"])[0]),
                    offset=int(qs.get("offset", ["0"])[0]),
                )
                if crop_only and res["total"] == 0 and cid is None and game_q in ("tos", "pad0", "pad_classic"):
                    # Auto-index verified boards once if patches haven't been built for verified boards yet
                    rb = self.db.rebuild_verified_patch_clusters(game=game_q)
                    if rb.get("indexed_patches", 0) > 0:
                        res = self.db.list_patch_clusters(
                            target_group=grp_q,
                            game=game_q,
                            crop_verified_only=True,
                            cluster_id=None,
                            unassigned_only=(qs.get("unassigned", ["0"])[0] == "1"),
                            limit=int(qs.get("limit", ["80"])[0]),
                            offset=int(qs.get("offset", ["0"])[0]),
                        )
                return self._send_json(res)

            if route == "/api/patch_crop":
                mpath = Path(qs.get("path", [""])[0])
                if not mpath.is_file() or not self._is_safe_media_path(mpath):
                    return self._send_json({"error": "Invalid media path"}, 403)
                cols = int(qs.get("cols", ["6"])[0])
                rows = int(qs.get("rows", ["5"])[0])
                cidx = int(qs.get("cell", ["0"])[0])
                mode = qs.get("mode", ["FULL"])[0]
                webp_bytes = _render_cached_cell_png(str(mpath.resolve()), cols, rows, cidx, mode)
                return self._send_bytes(webp_bytes, "image/webp", cache_sec=3600)

            if route == "/api/media":
                mpath = Path(qs.get("path", [""])[0])
                if not mpath.is_file() or not self._is_safe_media_path(mpath):
                    return self._send_json({"error": "Forbidden or missing file"}, 403)
                ctype = mimetypes.guess_type(str(mpath))[0] or "image/webp"
                return self._send_bytes(mpath.read_bytes(), ctype, cache_sec=3600)

            return self._send_json({"error": f"Unknown GET endpoint: {route}"}, 404)
        except Exception as exc:
            return self._send_json({"ok": False, "error": str(exc)}, 500)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        try:
            body = self._read_json_body()

            if route.startswith("/api/sample/") and route.endswith("/save"):
                sid = urllib.parse.unquote(route[len("/api/sample/"):-len("/save")])
                res = self.db.save_sample_annotation(
                    sample_id=sid,
                    annotation=body.get("annotation", {}),
                    status=body.get("status", "REVIEWED"),
                )
                return self._send_json(res, status=200 if res["ok"] else 400)

            if route.startswith("/api/sample/") and route.endswith("/undo"):
                sid = urllib.parse.unquote(route[len("/api/sample/"):-len("/undo")])
                return self._send_json(self.db.undo_or_redo(sid, "UNDO"))

            if route.startswith("/api/sample/") and route.endswith("/redo"):
                sid = urllib.parse.unquote(route[len("/api/sample/"):-len("/redo")])
                return self._send_json(self.db.undo_or_redo(sid, "REDO"))

            if route.startswith("/api/sample/") and route.endswith("/propagate_race"):
                sid = urllib.parse.unquote(route[len("/api/sample/"):-len("/propagate_race")])
                race = str(body.get("race", "NONE"))
                return self._send_json(self.db.propagate_video_race(sid, race))

            if route == "/api/popup/preview_chips":
                chips = preview_parse_popup_lines(body.get("lines", []))
                return self._send_json({"ok": True, "chips": chips})

            if route.startswith("/api/popup/") and route.endswith("/auto_ocr"):
                sid = urllib.parse.unquote(route[len("/api/popup/"):-len("/auto_ocr")])
                s = self.db.get_sample(sid)
                if s is None or s.get("kind") != "ENEMY_POPUP":
                    return self._send_json({"ok": False, "error": "Popup sample not found"}, 404)
                p_img = Path(s["media_a_path"])
                if not p_img.is_file() or not self._is_safe_media_path(p_img):
                    return self._send_json({"ok": False, "error": "Popup image missing"}, 404)
                box_n = body.get("tight_box_norm") or (s.get("annotation") or {}).get("tight_box_norm")
                pre = self._get_v4_prelabeler()
                ann_ocr, _, _ = pre.prelabel_popup(Image.open(p_img).convert("RGB"), box_norm=box_n)
                cur_status = s["status"] if s["status"] == "REVIEWED" else "PENDING"
                saved = self.db.save_sample_annotation(sid, ann_ocr, status=cur_status, push_undo=True)
                return self._send_json(saved, status=200 if saved.get("ok") else 400)

            if route == "/api/clusters/rebuild":
                game_q = str(body.get("game", "tos"))
                return self._send_json(self.db.rebuild_verified_patch_clusters(game=game_q))

            if route == "/api/clusters/assign":
                res = self.db.batch_assign_patches(
                    patch_ids=body.get("patch_ids", []),
                    field_kind=body.get("field_kind", "RACE"),
                    label_value=body.get("label_value", "NONE"),
                )
                return self._send_json(res)

            if route.startswith("/api/source_crop/") and route.endswith("/approve"):
                sid = urllib.parse.unquote(route[len("/api/source_crop/"):-len("/approve")])
                res = self.db.approve_source_crop(
                    sample_id=sid,
                    crop_ann=body.get("annotation", {}),
                    target_pairs=int(body.get("target_pairs", 0)),
                )
                return self._send_json(res, status=200 if res.get("ok") else 400)

            if route.startswith("/api/source_crop/") and route.endswith("/auto_box"):
                sid = urllib.parse.unquote(route[len("/api/source_crop/"):-len("/auto_box")])
                res = self.db.auto_detect_source_crop_box(sample_id=sid)
                return self._send_json(res, status=200 if res.get("ok") else 404)

            if route.startswith("/api/raw_scene/") and route.endswith("/approve"):
                sid = urllib.parse.unquote(route[len("/api/raw_scene/"):-len("/approve")])
                run_pre = bool(body.get("run_prelabel", True))
                pre = self._get_v4_prelabeler() if run_pre else None
                res = self.db.approve_raw_scene_crops(
                    sample_id=sid,
                    raw_ann=body.get("annotation", {}),
                    prelabeler=pre,
                )
                return self._send_json(res, status=200 if res.get("ok") else 400)

            if route == "/api/ingest_raw":
                from ml.tools.v3_annotator.prelabel_engine import ingest_raw_videos_or_staging_to_workbench
                raw_paths = [Path(p) for p in body.get("paths", []) if str(p).strip()]
                game = str(body.get("game", "tos"))
                origin = str(body.get("origin", "phone_pull"))
                stage = str(body.get("stage", "raw_scene"))
                res = ingest_raw_videos_or_staging_to_workbench(
                    self.db,
                    raw_paths,
                    game=game,
                    origin=origin,
                    target_pairs=int(body.get("target_pairs", 0)),
                    stage=stage,
                )
                return self._send_json({"ok": True, **res})

            if route == "/api/export":
                summary = export_v3_golden_dataset(
                    db=self.db,
                    out_dir=self.export_dir,
                    include_auto_green=bool(body.get("include_auto_green", True)),
                    reviewed_only=bool(body.get("reviewed_only", False)),
                )
                return self._send_json({"ok": True, "export_dir": str(self.export_dir), "summary": summary})

            if route == "/api/export_v4":
                cert = export_verified_v4_dataset(db=self.db, out_dir=self.v4_export_dir)
                return self._send_json({"ok": True, "export_dir": str(self.v4_export_dir), "certificate": cert})

            return self._send_json({"error": f"Unknown POST endpoint: {route}"}, 404)
        except Exception as exc:
            return self._send_json({"ok": False, "error": str(exc)}, 500)


def create_workbench_server(
    db: AnnotatorDB,
    host: str = "127.0.0.1",
    port: int = 7870,
    export_dir: Path | None = None,
    v4_export_dir: Path | None = None,
    extra_media_roots: list[Path] | None = None,
) -> ThreadingHTTPServer:
    exp_dir = export_dir or (REPO_ROOT / "ml" / "datasets" / "phase4_v3")
    v4_dir = v4_export_dir or (export_dir or (REPO_ROOT / "ml" / "datasets" / "verified_v4"))
    roots = [
        (REPO_ROOT / "backups").resolve(),
        (REPO_ROOT / "ml" / "datasets").resolve(),
        db.db_path.parent.resolve(),
        exp_dir.resolve(),
        v4_dir.resolve(),
    ]
    for er in extra_media_roots or []:
        roots.append(Path(er).resolve())

    atlas = ReferenceIconAtlas(repo_root=REPO_ROOT, cache_dir=db.db_path.parent / "ref_icons")
    handler_cls = type(
        "BoundAnnotatorHandler",
        (AnnotatorRequestHandler,),
        {
            "db": db,
            "atlas": atlas,
            "export_dir": exp_dir,
            "v4_export_dir": v4_dir,
            "allowed_media_roots": tuple(roots),
        },
    )
    return ThreadingHTTPServer((host, port), handler_cls)
