"""Arama ve doğrulama geçmişi için SQLite veritabanı katmanı."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import DEFAULT_DB_PATH

VALID_VERDICTS = (
    "DOĞRU",
    "YANLIŞ / SAHTE",
    "KISMEN DOĞRU / YANILTICI",
    "DOĞRULANAMADI",
    "BİLGİ NOTU",
)


@dataclass
class VerificationSource:
    """Doğrulamada kullanılan web kaynağı."""

    title: str
    url: str

    def to_dict(self) -> Dict[str, str]:
        return {"title": self.title, "url": self.url}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "VerificationSource":
        return cls(
            title=str(data.get("title") or data.get("url") or "Kaynak"),
            url=str(data.get("url") or ""),
        )


@dataclass
class ClaimBreakdownItem:
    """Çoklu iddia parçalama içindeki tek bir alt iddia."""

    claim: str
    verdict: str = "DOĞRULANAMADI"
    note: str = ""

    def to_dict(self) -> Dict[str, str]:
        return {"claim": self.claim, "verdict": self.verdict, "note": self.note}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ClaimBreakdownItem":
        return cls(
            claim=str(data.get("claim") or "").strip(),
            verdict=str(data.get("verdict") or "DOĞRULANAMADI").strip(),
            note=str(data.get("note") or "").strip(),
        )


@dataclass
class VisualAnalysis:
    """Görsel manipülasyon, deepfake ve bağlam analizi sonucu."""

    manipulation_risk: str = "YOK"  # YOK | DÜŞÜK | ORTA | YÜKSEK | BELİRSİZ
    summary: str = ""
    indicators: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "manipulation_risk": self.manipulation_risk,
            "summary": self.summary,
            "indicators": list(self.indicators),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> Optional["VisualAnalysis"]:
        if not isinstance(data, dict) or not data:
            return None
        risk = str(data.get("manipulation_risk") or "BELİRSİZ").strip().upper()
        summary = str(data.get("summary") or "").strip()
        raw_ind = data.get("indicators") or []
        indicators = (
            [str(x).strip() for x in raw_ind if str(x).strip()]
            if isinstance(raw_ind, list)
            else []
        )
        if not summary and not indicators and risk in ("", "BELİRSİZ"):
            return None
        return cls(manipulation_risk=risk, summary=summary, indicators=indicators)


@dataclass
class VerificationRecord:
    """Tek bir ekran/metin doğrulama kaydı."""

    id: Optional[int] = None
    created_at: str = ""
    capture_mode: str = "region"  # region | fullscreen | image | text
    screenshot_path: str = ""
    extracted_text: str = ""
    main_claim: str = ""
    verdict: str = "DOĞRULANAMADI"
    confidence_score: int = 0
    summary: str = ""
    explanation: str = ""
    red_flags: List[str] = field(default_factory=list)
    claims_breakdown: List[ClaimBreakdownItem] = field(default_factory=list)
    visual_analysis: Optional[VisualAnalysis] = None
    search_queries: List[str] = field(default_factory=list)
    sources: List[VerificationSource] = field(default_factory=list)
    model_name: str = ""
    is_favorite: bool = False
    user_note: str = ""


class HistoryDatabase:
    """SQLite tabanlı arama ve doğrulama geçmişi yöneticisi."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS verifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    capture_mode TEXT NOT NULL,
                    screenshot_path TEXT NOT NULL DEFAULT '',
                    extracted_text TEXT NOT NULL DEFAULT '',
                    main_claim TEXT NOT NULL DEFAULT '',
                    verdict TEXT NOT NULL,
                    confidence_score INTEGER NOT NULL DEFAULT 0,
                    summary TEXT NOT NULL DEFAULT '',
                    explanation TEXT NOT NULL DEFAULT '',
                    red_flags_json TEXT NOT NULL DEFAULT '[]',
                    claims_breakdown_json TEXT NOT NULL DEFAULT '[]',
                    visual_analysis_json TEXT NOT NULL DEFAULT '{}',
                    search_queries_json TEXT NOT NULL DEFAULT '[]',
                    sources_json TEXT NOT NULL DEFAULT '[]',
                    model_name TEXT NOT NULL DEFAULT '',
                    is_favorite INTEGER NOT NULL DEFAULT 0,
                    user_note TEXT NOT NULL DEFAULT ''
                )
                """
            )
            # Mevcut veritabanları için geriye dönük sütun migrasyonu
            existing_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(verifications)").fetchall()
            }
            if "claims_breakdown_json" not in existing_cols:
                conn.execute(
                    "ALTER TABLE verifications ADD COLUMN claims_breakdown_json TEXT NOT NULL DEFAULT '[]'"
                )
            if "visual_analysis_json" not in existing_cols:
                conn.execute(
                    "ALTER TABLE verifications ADD COLUMN visual_analysis_json TEXT NOT NULL DEFAULT '{}'"
                )

            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_verifications_created ON verifications(created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_verifications_verdict ON verifications(verdict)"
            )
            conn.commit()

    def add_record(self, record: VerificationRecord) -> VerificationRecord:
        """Yeni doğrulama kaydı ekler ve atanan id ile döndürür."""
        created_at = record.created_at or datetime.now(timezone.utc).astimezone().isoformat(
            timespec="seconds"
        )
        red_flags_json = json.dumps(record.red_flags, ensure_ascii=False)
        claims_json = json.dumps(
            [c.to_dict() for c in record.claims_breakdown], ensure_ascii=False
        )
        visual_json = json.dumps(
            record.visual_analysis.to_dict() if record.visual_analysis else {},
            ensure_ascii=False,
        )
        queries_json = json.dumps(record.search_queries, ensure_ascii=False)
        sources_json = json.dumps(
            [s.to_dict() for s in record.sources], ensure_ascii=False
        )

        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO verifications (
                    created_at, capture_mode, screenshot_path, extracted_text,
                    main_claim, verdict, confidence_score, summary, explanation,
                    red_flags_json, claims_breakdown_json, visual_analysis_json,
                    search_queries_json, sources_json, model_name, is_favorite, user_note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created_at,
                    record.capture_mode,
                    record.screenshot_path,
                    record.extracted_text,
                    record.main_claim,
                    record.verdict,
                    int(max(0, min(100, record.confidence_score))),
                    record.summary,
                    record.explanation,
                    red_flags_json,
                    claims_json,
                    visual_json,
                    queries_json,
                    sources_json,
                    record.model_name,
                    1 if record.is_favorite else 0,
                    record.user_note,
                ),
            )
            conn.commit()
            record.id = cursor.lastrowid
            record.created_at = created_at
        return record

    def get_record(self, record_id: int) -> Optional[VerificationRecord]:
        """ID ile tek bir kaydı getirir."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM verifications WHERE id = ?", (record_id,)
            ).fetchone()
        return self._row_to_record(row) if row else None

    def list_records(
        self,
        search_query: str = "",
        verdict_filter: str = "",
        favorites_only: bool = False,
        limit: int = 200,
    ) -> List[VerificationRecord]:
        """Kayıtları arama kelimesi, sonuç türü ve favori filtresine göre listeler."""
        sql = "SELECT * FROM verifications WHERE 1=1"
        params: List[Any] = []

        q = search_query.strip()
        if q:
            like = f"%{q}%"
            sql += (
                " AND (main_claim LIKE ? OR extracted_text LIKE ?"
                " OR summary LIKE ? OR explanation LIKE ?)"
            )
            params.extend([like, like, like, like])

        vf = verdict_filter.strip()
        if vf and vf != "TÜMÜ":
            sql += " AND verdict = ?"
            params.append(vf)

        if favorites_only:
            sql += " AND is_favorite = 1"

        sql += " ORDER BY id DESC LIMIT ?"
        params.append(int(limit))

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_record(r) for r in rows]

    def set_favorite(self, record_id: int, is_favorite: bool) -> bool:
        """Kaydın favori durumunu günceller."""
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE verifications SET is_favorite = ? WHERE id = ?",
                (1 if is_favorite else 0, record_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def delete_record(self, record_id: int) -> bool:
        """Belirtilen kaydı siler."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM verifications WHERE id = ?", (record_id,))
            conn.commit()
            return cur.rowcount > 0

    def clear_all(self) -> int:
        """Tüm doğrulama geçmişini temizler."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM verifications")
            conn.commit()
            return cur.rowcount

    def get_stats(self) -> Dict[str, int]:
        """Özet istatistikleri döndürür."""
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM verifications").fetchone()[0]
            rows = conn.execute(
                "SELECT verdict, COUNT(*) AS cnt FROM verifications GROUP BY verdict"
            ).fetchall()
        stats: Dict[str, int] = {"total": int(total)}
        for row in rows:
            stats[str(row["verdict"])] = int(row["cnt"])
        return stats

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> VerificationRecord:
        def _load_list(raw: Any) -> List[Any]:
            try:
                val = json.loads(raw or "[]")
                return val if isinstance(val, list) else []
            except (json.JSONDecodeError, TypeError):
                return []

        def _load_dict(raw: Any) -> Dict[str, Any]:
            try:
                val = json.loads(raw or "{}")
                return val if isinstance(val, dict) else {}
            except (json.JSONDecodeError, TypeError):
                return {}

        sources = [
            VerificationSource.from_dict(item)
            for item in _load_list(row["sources_json"])
            if isinstance(item, dict)
        ]

        row_keys = set(row.keys())
        claims_raw = row["claims_breakdown_json"] if "claims_breakdown_json" in row_keys else "[]"
        claims_breakdown = [
            ClaimBreakdownItem.from_dict(item)
            for item in _load_list(claims_raw)
            if isinstance(item, dict) and str(item.get("claim") or "").strip()
        ]

        visual_raw = row["visual_analysis_json"] if "visual_analysis_json" in row_keys else "{}"
        visual_analysis = VisualAnalysis.from_dict(_load_dict(visual_raw))

        return VerificationRecord(
            id=int(row["id"]),
            created_at=str(row["created_at"]),
            capture_mode=str(row["capture_mode"]),
            screenshot_path=str(row["screenshot_path"]),
            extracted_text=str(row["extracted_text"]),
            main_claim=str(row["main_claim"]),
            verdict=str(row["verdict"]),
            confidence_score=int(row["confidence_score"]),
            summary=str(row["summary"]),
            explanation=str(row["explanation"]),
            red_flags=[str(x) for x in _load_list(row["red_flags_json"])],
            claims_breakdown=claims_breakdown,
            visual_analysis=visual_analysis,
            search_queries=[str(x) for x in _load_list(row["search_queries_json"])],
            sources=sources,
            model_name=str(row["model_name"]),
            is_favorite=bool(row["is_favorite"]),
            user_note=str(row["user_note"]),
        )
