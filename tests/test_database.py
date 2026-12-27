"""SQLite arama ve doğrulama geçmişi testleri."""

from pathlib import Path

from src.database import (
    ClaimBreakdownItem,
    HistoryDatabase,
    VerificationRecord,
    VerificationSource,
    VisualAnalysis,
)


def test_add_query_filter_favorite_and_delete(tmp_path: Path) -> None:
    db = HistoryDatabase(tmp_path / "history.db")

    r1 = db.add_record(
        VerificationRecord(
            capture_mode="region",
            extracted_text="Mars yarın Ay kadar büyük görünecek",
            main_claim="Mars Dünya'ya yaklaşıp Ay kadar büyük görünecek",
            verdict="YANLIŞ / SAHTE",
            confidence_score=98,
            summary="Bu iddia 2003 yılından beri dolaşan bir internet efsanesidir.",
            explanation="NASA ve astronomi kaynaklarına göre Mars hiçbir zaman Ay kadar büyük görünmez.",
            red_flags=["Eski viral söylenti", "Bilimsel olarak imkansız"],
            claims_breakdown=[
                ClaimBreakdownItem(
                    claim="Mars 27 Ağustos'ta Ay kadar büyük görünecek",
                    verdict="YANLIŞ / SAHTE",
                    note="Gezegenler arası mesafe buna izin vermez.",
                )
            ],
            visual_analysis=VisualAnalysis(
                manipulation_risk="YÜKSEK",
                summary="Gökyüzünde iki Ay varmış gibi gösteren fotomontaj içeriyor.",
                indicators=["Orantısız gezegen boyutu", "Eski viral görsel"],
            ),
            search_queries=["Mars Ay kadar büyük görünecek mi"],
            sources=[VerificationSource(title="NASA", url="https://science.nasa.gov")],
            model_name="gemini-2.5-flash",
        )
    )
    r2 = db.add_record(
        VerificationRecord(
            capture_mode="text",
            extracted_text="Su 100 derecede kaynar",
            main_claim="Saf su deniz seviyesinde 100 °C'de kaynar",
            verdict="DOĞRU",
            confidence_score=99,
            summary="Standart atmosfer basıncında doğrudur.",
        )
    )

    assert r1.id is not None and r2.id is not None
    all_records = db.list_records()
    assert len(all_records) == 2
    assert all_records[0].id == r2.id  # En yeni en üstte

    # Arama filtresi
    mars_only = db.list_records(search_query="Mars")
    assert len(mars_only) == 1
    assert mars_only[0].sources[0].url == "https://science.nasa.gov"
    assert len(mars_only[0].claims_breakdown) == 1
    assert mars_only[0].claims_breakdown[0].verdict == "YANLIŞ / SAHTE"
    assert mars_only[0].visual_analysis is not None
    assert mars_only[0].visual_analysis.manipulation_risk == "YÜKSEK"

    # Karar filtresi
    true_only = db.list_records(verdict_filter="DOĞRU")
    assert len(true_only) == 1
    assert true_only[0].id == r2.id

    # Favori
    assert db.set_favorite(r1.id, True) is True
    favs = db.list_records(favorites_only=True)
    assert len(favs) == 1
    assert favs[0].id == r1.id

    # İstatistikler
    stats = db.get_stats()
    assert stats["total"] == 2
    assert stats["DOĞRU"] == 1
    assert stats["YANLIŞ / SAHTE"] == 1

    # Silme ve temizleme
    assert db.delete_record(r1.id) is True
    assert db.get_record(r1.id) is None
    assert db.clear_all() == 1
    assert db.list_records() == []
