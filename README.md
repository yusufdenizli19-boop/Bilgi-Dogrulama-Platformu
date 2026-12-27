# FactLens AI — Ekran Tarayıcı Sahte Haber ve Bilgi Doğrulama Platformu

**FactLens AI**, telefonlardaki *Gemini Ekran Tarama (Circle to Search / Ask about this screen)* özelliğinden ilham alınarak geliştirilmiş bir **Windows masaüstü bilgi doğrulama (fact-checking) uygulamasıdır**.

Bilgisayar ekranınızda gördüğünüz herhangi bir haber başlığını, sosyal medya gönderisini, görseli veya bilgiyi **tek bir klavye kısayoluyla** seçip tarayabilirsiniz. Uygulama **Google Gemini Vision** ile ekranı okur ve **Google Search Grounding** kullanarak iddianın doğruluğunu internetten gerçek zamanlı kontrol edip kaynaklarıyla birlikte raporlar.

---

## Temel Özellikler

- **Klavye Kısayoluyla Anında Ekran Tarama (Global Hotkey)**
  - `Ctrl+Shift+S`: Ekranı dondurur ve doğrulamak istediğiniz alanı fare ile sürükleyip seçmenizi sağlar.
  - `Ctrl+Shift+F`: Tüm ekranı tek tuşla yakalayıp doğrular.
  - Kısayollar başka bir uygulamadayken (tarayıcı, PDF, sosyal medya vb.) arka planda da çalışır ve Ayarlar'dan özelleştirilebilir.
- **Gemini Vision + Google Search Grounding**
  - Ekrandaki metni ve görsel bağlamı doğrudan Gemini'ye okutur (ayrı OCR kurulumu gerektirmez).
  - Google Arama aracını kullanarak güncel web kaynaklarından doğrulama yapar.
  - Sonucu `DOĞRU`, `YANLIŞ / SAHTE`, `KISMEN DOĞRU / YANILTICI`, `DOĞRULANAMADI` veya `BİLGİ NOTU` olarak sınıflandırır; güven skoru (`%0-100`), şüpheli işaretler (clickbait, tarih çarpıtması vb.) ve tıklanabilir kaynak bağlantıları üretir.
- **Arama ve Doğrulama Geçmişi (SQLite)**
  - Yapılan tüm taramalar yerel SQLite veritabanına (`data/history.db`) kaydedilir.
  - Anahtar kelime arama, karar türüne göre filtreleme, favorilere ekleme, ekran görüntüsü önizleme ve tek tıkla rapor kopyalama destekler.
- **Metin ve Görsel Yükleme Desteği**
  - Ekran görüntüsü almadan doğrudan metin/iddia yapıştırarak veya bilgisayardan görsel yükleyerek de doğrulama yapabilirsiniz.
- **Sistem Tepsisi (System Tray) Modu**
  - Pencereyi kapatsanız bile sistem tepsisinde hafifçe çalışmaya devam ederek kısayolları dinler.

---

## Proje Mimarisi

```text
FactLens-AI/
├── main.py                      # Uygulama giriş noktası
├── requirements.txt             # Python bağımlılıkları
├── .env.example                 # Örnek ortam değişkenleri
├── .gitignore                   # .venv, .env ve yerel data/ hariç tutma kuralları
├── src/
│   ├── config.py                # Ayarlar ve .env / settings.json yönetimi
│   ├── database.py              # SQLite arama geçmişi katmanı
│   ├── gemini_verifier.py       # Gemini Vision + Google Search Grounding servisi
│   ├── hotkey_manager.py        # Win32 RegisterHotKey global kısayol yöneticisi
│   ├── screen_capture.py        # Çoklu monitör ekran yakalama ve kırpma
│   └── ui/
│       ├── main_window.py       # Ana masaüstü arayüzü ve sistem tepsisi
│       ├── snip_overlay.py      # Yarı saydam bölge seçme ekranı
│       ├── settings_dialog.py   # API anahtarı, model ve kısayol ayarları
│       └── styles.py            # Koyu tema ve vektör ikon
└── tests/                       # Birim testleri (pytest)
```

---

## Kurulum ve Çalıştırma

### 1. Gereksinimler
- Windows 10 / 11
- Python 3.10+
- Ücretsiz **Google Gemini API Anahtarı** ([Google AI Studio](https://aistudio.google.com/apikey) üzerinden alınabilir)

### 2. Sanal Ortam ve Bağımlılıklar

```powershell
cd FactLens-AI
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3. API Anahtarını Tanımlama

İki yöntemden birini kullanabilirsiniz:
1. Uygulamayı açtıktan sonra sağ üstteki **Ayarlar** butonundan API anahtarınızı yapıştırıp kaydedin.
2. Veya `.env.example` dosyasını `.env` olarak kopyalayıp `GEMINI_API_KEY` değerini girin.

### 4. Uygulamayı Başlatma

```powershell
.\.venv\Scripts\python.exe main.py
```

### 5. Testleri Çalıştırma

```powershell
.\.venv\Scripts\pytest.exe -v
```

---

## GitHub'a Yükleme (Ayrı Repo Olarak)

Bu proje klasörü (`FactLens-AI`) kendi `.gitignore` dosyasına sahip olacak şekilde hazırlanmıştır (`.env`, `.venv/` ve `data/` klasörü gizli anahtar ve kişisel ekran görüntülerini korumak için Git dışında bırakılır).

Yalnızca bu projeyi yeni bir GitHub reposuna yüklemek için:

```powershell
cd FactLens-AI
git init
git add .
git commit -m "feat: FactLens AI ekran tarayıcı bilgi doğrulama platformu"
git branch -M main
git remote add origin https://github.com/<KULLANICI_ADINIZ>/FactLens-AI.git
git push -u origin main
```
