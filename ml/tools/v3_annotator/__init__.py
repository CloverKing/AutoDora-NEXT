"""
AutoDora-NEXT Phase 4 V3 Semi-Automatic Annotator & Active-Learning Workbench (`ml.tools.v3_annotator`).

Provides:
  - Unified V3 4-domain annotation schemas & real-time lint validation (`schema_v3.py`)
  - Transactional SQLite WAL store with multi-step Undo/Redo & cluster batch writeback (`db.py`)
  - 4-Teacher offline pre-labeling, Xiaomi 15 real-video extractor & active triage (`prelabel_engine.py`)
  - Group-disjoint zero-leakage V3 dataset + native sub-patch exporter (`exporter.py`)
  - Zero-dependency multithreaded HTTP/JSON workbench server & 4-view Canvas UI (`server.py`, `static/`)
"""

__version__ = "3.0.0"
