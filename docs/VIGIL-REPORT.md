# Vigil raporu (Act 6, canlı nöbet), 2026-12-02

Final değerlendirmesinden sonra üç kâhin her gün kâğıt üzerinde işlem yapmaya devam edecek. Bu turda spec, Python
çekirdeği ve sitedeki Act 6 yapıldı. Canlı başlangıç sahibin işi; henüz canlı gün yok. Push yapılmadı, test
dönemi mühürlü kaldı: kodun hiçbir yerinde `unseal_test=True` yok ve 2024–2026 piyasa verisi okunmadı.
`rules/` klasörüne dokunulmadı; `rules/vigil.yaml` go-live günü sahip tarafından yazılacak.

## Commit'ler

| Adım | Commit | Ne |
|---|---|---|
| Adım 0 | be24525 | Erişilebilirlik bu makineden ölçüldü. GitHub runner için yalnızca elle başlatılan ve salt okunur bir iş akışı yazıldı (`docs/vigil-step0.md`). |
| Spec | 5e2f208 | `.kiro/specs/vigil/` ve teknik varsayılanlar (`docs/decisions-2026-12-02-vigil.md`). |
| Çekirdek 0–8 | 78de9bc | Ön kayıt ayrıştırıcısı, açık yazı-tura ve ikiz hesaplar, hash zincirli defter, sadece ekleme yapan günlük döngü. |
| Çekirdek 9–14 | cbd474f | Machine'in aylık modelleri, kesinleşme ve yeniden oynatma, tespit sınırı, export kodu, `live-update` komutu, gizli anahtar taraması. |
| Act 6 | c1228b8 | Sitede canlı başlangıçtan önceki hal gerçek veriyle; canlı hal damgalı sentetik fixture verisiyle (yalnızca dev sunucusunda, `?vigil-fixture`). |

## Nasıl çalışıyor

- **Oyuncular:**
  - Astrologer'ın beş donmuş kuralı.
  - Machine: ön kayıtlı yöntemle her ay yeniden eğitiliyor.
  - Her biri için bir Chance "ikizi". İkiz, kâhinin piyasada olduğu günlerde piyasada; kâhin yeni pozisyon açtığında
    yönünü açık, tuzlu bir SHA-256 yazı-turası belirliyor (tuz: `astral-autopsy-vigil-2026`). Herkes her atışı
    yeniden hesaplayabilir.
  - Hepsi futures, aynı motor ve aynı maliyetlerle çalışıyor; hüküm çizgisi 1x.
- **Defter:**
  - Her varlık için hash zincirli, yalnızca ekleme yapılan bir dosya. Yeniden çalıştırınca baytı baytına aynı sonuç
    çıkıyor.
  - Bir girdi değiştirilirse ya da silinirse yakalanıyor. Sondan girdi silmek tek başına zinciri bozmadığı için
    yayımlanan indeksteki uç değeriyle ayrıca kontrol ediliyor.
  - Eksik ya da geç gelen dosyada hiçbir şey yazılmıyor; ertesi gün yeniden deneniyor.
  - Sağlama toplamı tutmayan dosyada çıkış kodu 2 ve yine hiçbir şey yazılmıyor.
- **Kesinleşme:** bir gün, ayın funding dosyası ve sağlama toplamı gelince kesinleşiyor (1 ile ~32 gün arası). Daha
  yeni günler sitede kesik çizgili "geçici" bir kuyruk olarak gösteriliyor ve deftere asla yazılmıyor.
- **Kapılar:**
  - Final değerlendirmesinin kanıt dosyası yoksa `live-update` hiçbir dosyaya dokunmadan 4 koduyla çıkıyor.
  - Kanıt dosyası olsa bile test dönemini okuyacak yükleyici henüz yazılmadı (taslak `NotImplementedError` veriyor),
    yani mühürlü veriye giden bir yol yok.
- **Tespit sınırı:** literatürdeki etki büyüklükleri cömert okumayla alındı (yıllık etki / 252). Örnek:
  hisselerde iddia edilen Mercury retrograde etkisini görmek için yaklaşık 591,619 retro günü, yani yaklaşık 1,600 yıl
  gerekiyor. Bir test "winner", "beats" gibi kazanan dilini yasaklıyor.

## Act 6 sitede ne gösteriyor

**Canlı başlangıçtan önce (şimdiki hal, gerçek veri).** Act 6 şunları anlatıyor:

- Mühürlü yıllar açıldıktan sonra üç kâhinin kâğıt üzerinde her gün işleme devam edeceğini.
- Kimlerin katıldığını ve Chance ikizlerinin nasıl çalıştığını (açılır bölümde).
- Logaritmik bir ölçekte, çalışmaların iddia ettiği etkiyi görmek için kaç gün gerektiğini.

`web/data/live/` klasöründe yalnızca iki dosya var: `index.json` (durum: `not_started`) ve `detection.json`. İkisinde
de test dönemi tarihi ve kazanan dili yok; ikisini de kontrol ettim.

**Tespit sayıları.** Hepsi geliştirme dönemi oynaklığından hesaplandı ve etki büyüklükleri cömert okundu:

| Kural, coin | Gereken gün | Yaklaşık karşılığı |
|---|---|---|
| New Moon long, Full Moon short, Bitcoin | 250,302 | her gün işlemle 686 yıl |
| New Moon long, Full Moon short, Ether | 427,983 | 1,173 yıl |
| Mercury retrograde short, Bitcoin | 564,306 | 1,546 yıllık retro günü, yaklaşık 7,898 takvim yılı |
| Mercury retrograde short, Ether | 964,889 | 2,644 yıllık retro günü, yaklaşık 13,504 takvim yılı |

- Diğer üç kural için yayımlanmış bir etki büyüklüğü yok; sitede bu açıkça söyleniyor.
- 28 gün açık pozisyondan sonra görülebilecek en küçük kenar: Bitcoin'de günde %1.88, Ether'de %2.45.

**Canlı hal (henüz gerçek veri yok).** Yalnızca damgalı sentetik fixture verisiyle ve yalnızca dev sunucusunda
`?vigil-fixture` ile görünüyor; üretim build'ine girmiyor. Şunları içeriyor:

- Oyuncuların para eğrileri: kesinleşen günler düz çizgi, geçici kuyruk kesik çizgi.
- Yarının gökyüzü ve her oyuncunun yarınki kararı, gerekçesiyle.
- Gün geçtikçe düşen tespit sınırı çizgisi.

![](screenshots/design/07-vigil-days-needed-1440.jpg)

## Kontroller

- Act 6'nın ardından: web'de 201 test geçiyor, `run build` ve `run check` temiz; export ve Vigil'de 197 Python testi
  geçiyor. axe 0 ihlal (1440, 375, panel açıkken de). Ekran görüntüsü betiği temiz.
- Yeni bir build, `web/data` ile baytı baytına aynı çıktı.
- 82 Vigil testi geçiyor; market, engine, machine ve package testleri de geçiyor.
- Motor "önek kararlılığı" kapısı geçti: kısa ve uzun koşular geçmiş günlerde baytı baytına aynı sonuç veriyor;
  1x/2x/3x ve tasfiyeli durumlar dahil.
- Sentetik 120 günlük, iki varlıklı bir defterin tam yeniden oynatılması 1.6 saniye sürüyor. Defterler varlık başına
  1 MB'ın altında.
- Gizli anahtar ve emir uç noktası taraması temiz.

## Önceki plandan sapmalar

- **İndirici:** "market.py'nin indirme fonksiyonları kullanılsın" planı uygulanamadı, çünkü `market.py`'de indirici
  yok (laboratuvar verisi sunucudan scp ile geldi) ve kendi testi dosyada URL bulunmasını yasaklıyor. Vigil'in
  `fetch` fonksiyonu yalnızca dışarıdan verilen bir taşıyıcıyla çalışıyor; testler sahte taşıyıcı kullanıyor.
  Gerçek bir indirici steering onayı gerektiriyor (aşağıda).
- **Machine yükleyicisi:** test dönemini kapsayan sürekli eğitim yükleyicisi bilinçli olarak yazılmadı; final
  değerlendirmesinden sonra yazılacak.

## Runner sonucu (2026-12-02, run 46944173449)

GitHub runner'dan alınan sonuçlar:

- data.binance.vision'daki günlük spot mumlar ve sağlama dosyaları erişilebilir (200).
- Aylık funding dosyası erişilebilir (200).
- Günlük funding dosyası diye bir dosya türü yok (404).
- `api.binance.com` ve `fapi.binance.com` coğrafi olarak engelli (451).

Sonuç olarak Vigil GitHub Actions üzerinde yalnızca data.binance.vision ile çalışacak; ev sunucusuna ve deploy key'e
gerek yok. İçinde bulunulan ayın futures günleri, aylık funding dosyası gelene kadar geçici sayılıyor: sitede kesik
çizgi olarak gösteriliyorlar ve deftere yazılmıyorlar. Dosya geldiğinde kesinleşiyorlar. Spec (Gereksinim 9) ve kod
zaten böyle çalışıyor. Ayrıntılar `docs/vigil-step0.md` dosyasında. Pages adresi:
https://sudo-pavlus.github.io/astral-autopsy/

## Sahibin yapması gerekenler (engelleyen maddeler)

1. **Push**, ardından **Actions** ve **Pages**'ı açmak.
2. ~~`vigil-reachability` iş akışını çalıştırmak~~ yapıldı: runner veriye ulaşıyor (yukarıda).
3. **Gerçek indirici için steering onayı.** `structure.md`'ye `vigil.py` ve `vigil_store.py` eklenecek; `tech.md`'de
   Vigil'in tek ağ kodu ve izinli URL listesi adlandırılacak. Bu orkestratör ya da Kiro tarafından yapılmadı.
4. `main` dalında **force push'u engellemek** (branch protection).
5. **Final değerlendirmesinin kanıt dosyasının yolu.** Vigil bu yolu ve dosyanın hash'ini kaydediyor, dosya yoksa
   başlamıyor.
6. Final değerlendirmesinden sonra:
   - test dönemini okuyan yükleyiciyi;
   - gerçek gökyüzü bağdaştırıcılarını (kural pozisyonları, `sky_features`, `tomorrow.json` için gökyüzü);
   - Genesis girdisinin tam gövdesini
   yazdırmak. Ardından `rules/vigil.yaml` commit edilip go-live yapılacak.
7. ~~Ev sunucusu ve deploy key~~ gerekmiyor: runner veriye ulaşıyor.
8. İsterseniz Act 6 için bir anlatıcı metni (şu an anlatımı yok).
   Küçük bir not: `detection.json`'un açılır bölümdeki uzun metinleri kural adı yerine kural kimliğini
   (`lunar-new-long-full-short`) yazıyor. Görünür etiketler düz dilde.
9. İsterseniz `docs/decisions-2026-12-02-vigil.md` içindeki varsayılanları değiştirmek. Bunlar go-live'a kadar
   bağlayıcı değil.

## Kredi

| Çalıştırma | Kredi |
|---|---|
| v01 spec | ≈ 36 |
| v02 çekirdek 0–8 | ≈ 44 |
| v03 çekirdek 9–14 | ≈ 66 |
| v04 Act 6 | ≈ 100 |
| **Vigil toplamı** | **≈ 246 (4 çalıştırma; bütçe 6 / 400)** |

## Final değerlendirmesinden sonra: go-live hazırlığı (2026-12-02 gece)

Final değerlendirmesi bir kez çalıştırıldı (`51ee252`; kayıt sha256'sı `98bb4dad…`). Vigil hâlâ canlı değil.
`rules/` klasörüne dokunulmadı.

- **Pre-live yükleyici:** yalnızca final kaydı ve onun sha256'sı doğrulandıktan sonra çalışıyor. Paketteki ikinci ve
  son `unseal_test=True` yeri bu yükleyici; mühür testleri yalnızca bu iki fonksiyona izin veriyor.
- **Ağ taşıyıcısı:** yalnızca HTTPS ve yalnızca data.binance.vision'daki günlük mumlar ile aylık funding (ikisi de
  sağlama dosyalarıyla), bir de JPL de421 adresi. Sahip steering satırlarını onaylayana kadar iş akışı yalnızca
  elle başlatılabiliyor.
- **Gerçek gökyüzü ve Genesis girdisi:** yazıldı. Bir test, içinde bulunulan ayın günlerinin aylık funding dosyası
  gelene kadar geçici kaldığını, dosya gelince kesinleştiğini gösteriyor.
- **Günlük iş akışı:** `.github/workflows/vigil.yml`. Yalnızca elle başlatılıyor; günlük zamanlama yorum satırında.
  `rules/vigil.yaml` yoksa çalışmayı reddediyor. Yazma izni (`contents: write`) yalnızca bu işte ve yalnızca
  varsayılan token ile. İş tamamlanınca Pages yeniden kuruluyor.
- **`docs/VIGIL-GO-LIVE.md`:** commit edilecek `rules/vigil.yaml` içeriğini tam olarak veriyor.
  - Kurallar dosyasının sha256'sı ve iki σ değerini ben doldurdum.
  - Tarihleri (`preregistered_on`, `goes_live_on`, `live_start`) sahip dolduracak.

**Yeni açık karar (sahip):** runner'da 2020–2026 fiyat geçmişi yok; bu veri yalnızca git dışındaki yerel önbellekte.
İki seçenek var:

- (a) data.binance.vision'ın **aylık** spot mumlarına da izin vermek: aynı host ve aynı sağlama kuralı. Önce
  reachability iş akışına eklenip 200 döndüğü görülmeli. Önerim bu.
- (b) Önbelleği özel bir kaynaktan geri yüklemek.

Bu karar verilmeden ilk çevrimiçi çalıştırma 2 koduyla çıkar ve hiçbir şey yazmaz.
