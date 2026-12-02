# Machine raporu (2026-12-02)

İbrahim, tasarım turuyla paralel olarak Machine'i başlatmayı onayladı. Bu hat Python tarafını kapsıyordu; act 3'ün
web kısmı tasarım turu bittikten sonra yapıldı (aşağıda). Hiçbir şey push edilmedi. Test dönemi (2024-01-01 –
2026-10-31) mühürlü kaldı; hiçbir piyasa verisi 2023-12-31'den sonrasına bakmadı. `rules/astrologer.yaml`
değişmedi.

## Sonuç tek cümlede

Machine de geliştirme aşamasını geçemedi. BTC'de Sharpe −0.44 (p = 0.712), ETH'de −0.70 (p = 0.932). 12 testin
tamamı için Holm düzeltmesi yapıldığında her düzeltilmiş p 1.00 çıkıyor; yani hiçbir kâhin "hayatta" olamaz.
Machine'in yazdığı "yeni astroloji" (Book of the Machine) karıştırılmış tarihlerle yazılan kitaplardan daha
fazla "güçlü" hücre üretmiyor. 2020–21 doktrini 2022–23'e uygulandığında ise iki varlıkta da tutmadı.

## Sıra ve commit'ler

| Adım | Commit | Ne |
|---|---|---|
| Ön kayıt | ff5c406 | Q11 kararları, Book of the Machine ve kehanet testi kuralları. Herhangi bir Machine, Book ya da kehanet sayısı hesaplanmadan **önce** commit edildi. scikit-learn 1.9.1 sabitlendi. Spec'in Requirement 12'si sahibin kararıyla değişti: test döneminde aynı aylık walk-forward devam ediyor, donmuş tek bir model yok. |
| m01 | 8ab73b2 | machine modülü: 20 gökyüzü özelliği, etiketler, derinliği 3 olan ağaç, walk-forward, horoskop metni, pencere içi etiket döndürme null'u (zaman sınırına takıldı; testler geçiyordu). |
| m02 | ebb0733 | Tekrar üretilebilirlik koruması ve stres testi, kalibrasyon koşusu, tasks/design. |
| m03 | 0f1e4b1 | `book.py`: Book, Chance kitapları, kehanet testi; yalnızca kod ve testler, gerçek veri kullanılmadı. |
| m04 | c43d217 | Gerçek geliştirme dönemi koşusu, m = 12 için tam Holm, `docs/dev-results.md`. |
| m05 | f6ad1c2 | Machine'in `web/data`'ya export'u: sertifikalar, koşular, Chance dosyaları, `machine/act3.json`. |
| m06 | 23ba431 | Act 3 web sahnesi (aşağıda) ve Act 4'teki Machine adımında artık Machine'in kendi histogramı. |

## Kararlar (sahibin onayıyla ya da teknik varsayılan olarak)

Hepsi `docs/preregistration-2026-12-02-machine.md` dosyasında:

- **Yöntem:** scikit-learn 1.9.1, derinliği 3 olan karar ağacı, yalnızca gökyüzü verisinden 20 özellik, aylık ve
  genişleyen walk-forward. 2020 ısınma yılı; sınıflar dengeli. Etiket "yarın açılıştan ertesi güne yükseldi mi".
- **Chance:** her eğitim penceresinin etiketleri pencere içinde döndürülüyor ve bu 1000 kez yapılıyor.
- **Test dönemi:** aynı aylık yeniden eğitim ayarlanmadan devam ediyor.
- **Güneş burcu:** özellik olarak tutuldu, ama her yerde açıkça "takvim mevsimi" olarak anlatılıyor. "Güneş Boğa'da"
  aslında "nisan sonu – mayıs sonu" demek.
- **Conviction (olasılık → 1x/2x/3x):** şimdilik yalnızca tanımlayıcı. Ailesi ve null'u açık soru.
- **Book:**
  - 92 hücre: 7 gök cismi × 12 burç ve 8 Ay evresi.
  - 20 günden az veren hücre "sessiz".
  - Etiket ortalamanın işaretine göre benefic/malefic; |t| ≥ 2 ise hücre "güçlü".
  - Karşılaştırma için iki Chance kitabı ve 1000 Chance kitabıyla güçlü hücre sayısı karşılaştırması.
- **Kehanet:** 2020–21 kitabının oyları 2022–23'e uygulanıyor. Chance'e karşı tek yönlü p < 0.05 ise "tuttu"
  sayılıyor. Bu aile ayrı; m = 12 Holm ailesine asla girmiyor (bunu bir test denetliyor).

## Sonuçlar (geliştirme dönemi, 2020–2023)

**Machine testleri (futures, 1x):**

| Test | Sharpe | Chance ortancası | p | Holm p |
|---|---|---|---|---|
| Machine BTC | −0.44 | −0.20 | 0.712 | 1.00 |
| Machine ETH | −0.70 | −0.05 | 0.932 | 1.00 |

Spot koşuları yalnızca bilgi amaçlı: BTC −0.08 (p 0.751), ETH −0.04 (p 0.940).

**Holm, m = 12:** ham p'lerin en küçüğü 0.143 (Mercury retrograde, ETH). İlk adımda 12 × 0.143 = 1.71 çıkıyor, yani
her düzeltilmiş p 1.00. Astrologer'ın on testinin bütün sayıları 2026-12-01 raporuyla birebir aynı; yeni rapor
`results/dev-report-2026-12-02.json`, eski dosya değişmedi.

**Book of the Machine** (örneklem içi, tanımlayıcı, test değil):

| Varlık | Gerçek kitapta güçlü hücre | Chance ortancası | En az bu kadar güçlü hücresi olan Chance kitabı payı |
|---|---|---|---|
| BTC | 10 | 10 | 0.60 |
| ETH | 13 | 12 | 0.32 |

Gerçek kitap, tarihleri karıştırılmış bir kitap kadar "güçlü" hücre içeriyor. Hangi kitabın gerçek olduğu verinin
ayrı bir bloğunda saklanıyor; sitede ziyaretçi tahmin ettikten sonra gösteriliyor.

**Kehanet (2020–21 doktrini → 2022–23):**

| Varlık | Sharpe 2022–23 | p | Tuttu mu | Etiketini koruyan / dönen / sessizleşen (73 hücreden) |
|---|---|---|---|---|
| BTC | −0.23 | 0.662 | hayır | 40 / 30 / 3 |
| ETH | −0.02 | 0.259 | hayır | 38 / 32 / 3 |

- Hiçbir varlıkta tutmadığı için test dönemine kehanet testi eklenmedi (C4) ve donmuş bir kitap kurulmadı.
- Sonucu süren hücreler: BTC'de en çok Ay, ETH'de en çok hızlı iç gezegenler. Yavaş gezegenler ya da Güneş belirleyici
  olmadı.
- Jüpiter ve Satürn etiketleri pratikte tarih etiketi: "Jüpiter Kova'da benefic" demek "2021 boğa yılıydı" demek.
  Bu, raporda ve sitede açıkça yazıyor.
- ETH'nin kehaneti neredeyse her gün LONG: 2020–21 boğa piyasası hemen her hücreyi benefic yaptı.

**Örneklem içi ağaç:** tüm geliştirme verisiyle eğitilen ağaç 5 kural yazıyor. Kuralların düz dilde metni
`docs/dev-results.md` ve `web/data/machine/act3.json` dosyalarında. Örneklem içi eğri BTC'de yükselmiyor (Sharpe 0.10);
ETH'de ise yükseliyor (Sharpe 1.52). Act 3 bunu böyle söylüyor: "cevapları görerek eğitilmiş, test değil".

## Act 3 sitede: "The Machine writes a new astrology"

Act 3 yalnızca dışa aktarılan `machine/act3.json` dosyasını okuyor; tarayıcı hiçbir sonuç hesaplamıyor. Beş adımı
var:

1. **Gelenek yok:** tüm geliştirme verisiyle eğitilen ağacın kuralları (BTC'de 5, ETH'de 6) düz dilde, her kuralın
   kaç gün geçerli olduğuyla birlikte.
2. **Machine'in Kitabı:** üç kitap yan yana duruyor ve ziyaretçiye "Hangisi gerçek?" diye soruluyor. Cevap ancak
   bir seçimden ya da "Reveal" düğmesine basıldıktan sonra okunuyor; ardından gerçek kitabın sıradan olduğu
   anlatılıyor.
3. **Machine'in parası:** test edilen walk-forward eğrisi, "cevapları görerek eğitilmiş (test değil)" kesik çizgisi
   ve sadece coini tutmak yan yana.
4. **Kehanet tuttu mu?** 2020–21 kitabının 2022–23'teki sonucu Chance'e karşı gösteriliyor.
5. **Kapanış cümlesi:** "yeterince gökyüzü × fiyat birleşimi taranırsa her zaman bir astroloji bulunur". Ardından
   Act 5'teki sertifikalara bir bağlantı var.

Görüntüler `docs/screenshots/design/03-*.jpg` dosyalarında.

## Bağımsız kontroller

- **Elle kontrol (BTC futures):**
  - p'yi saklanan 1000 null Sharpe değerinden yeniden saydım: k = 712, p = 713/1001. Saklanan değerle birebir aynı.
  - Sharpe'ı motordan bağımsız, kabaca hesapladım. Maliyetsiz −0.31; işlem başına sabit maliyet ve funding ile
    yaklaşık −0.58. Motorun −0.44'ü bu aralıkta; fark, motorun sabit birimli pozisyon ve özsermaye hesabından geliyor.
  - Tam tarif (`engine.returns_fast` ile birebir) `docs/dev-results.md` dosyasının sonunda.
- **Tekrar üretilebilirlik:** `machine-dev`'i yeni bir süreçte yeniden çalıştırdım. Sonuç dosyası, süre ölçümleri
  dışında birebir aynı çıktı.
- **Kalibrasyon** (etkisi olmayan 200 sentetik Machine × 99 çekiliş): p < 0.05 oranı 0.025 çıktı (hedef aralık
  0.02–0.09). Rejim ve saat ölçümünde oranlar şöyle: döndürme 0.070, pencere içi i.i.d. 0.050, kaydırılmış gökyüzü
  0.050.
- **Süre:** `machine-dev` 272 saniye sürdü (bütçe 12 dakika); her null yaklaşık 65 saniye.

## Açık soruların kararları (2026-12-02, `docs/decisions-2026-12-02-machine-open.md`)

Sahip bu üç kararı orkestratöre bıraktı:

1. **Kehanet null'u:** izin verilen 671 dairesel kaydırmanın tamamı kullanılıyor; en küçük olası p 1/672.
   - Bu, ön kayıttaki N = 1000'den bir sapma ve geliştirme sonucu görüldükten **sonra** belgelendi.
   - Tam sayım, 1000 rastgele çekilişten daha katı.
   - Sonuç buna bağlı değil: kehanet iki varlıkta da 0.05'ten çok uzak kaldı.
2. **Conviction:** kalıcı olarak yalnızca tanımlayıcı; testi ve ailesi yok, hiçbir hükme girmiyor. Sonuçlar
   görüldükten sonra test eklemek "çatallanan yol" olurdu.
3. **Yaprak uyuşmazlığı:** açık kalıyor; koruma ve stres testi yerinde.

## Açık sorular (kayıt için; yukarıda karara bağlandı)

1. **Kehanetin null boyutu:** ön kayıt N = 1000 diyor. Ama 730 günlük bir seride yalnızca 671 izinli dairesel kaydırma
   var. Raporun mevcut kuralı bu durumda kaydırmaların hepsini birer kez kullanıyor (`circular_shift_exhaustive`).
   Hiçbir şey değiştirilmedi, yalnızca belgelendi. En küçük olası p 1/672, yani test yine geçebilirdi.
2. **Ara sıra görülen yaprak uyuşmazlığı:** ilk kalibrasyon koşusunda bir kez görüldü ve sonra hiç yeniden
   üretilemedi. `_fit_core` artık hatayı adıyla bildiren bir koruma ve bir stres testi içeriyor.
   `docs/DESIGN-REPORT.md` dosyasında anlatılan ara sıra görülen build hatasıyla aynı örüntüde. Açık madde.
3. **Conviction sorusunun ailesi ve null'u.**
4. **Act 3 hikâyesi:** "örneklem içi eğri fırlar" beklentisi BTC'de gerçekleşmedi. Site bunu dürüstçe söylüyor;
   başka bir anlatım isterseniz söyleyin.
5. **Bağımlılıklar:** scikit-learn 1.9.1 ve geçişli bağımlılıkları scipy 1.18.1, joblib 1.6.0, threadpoolctl 3.8.0,
   cloudpickle 3.1.3 (hepsi BSD-3) ile narwhals 2.30.0 (MIT).

## Final değerlendirmesi (2026-12-02)

Test dönemi bir kez açıldı (`docs/final-results.md`).

- Machine'in iki testi de ölü, neden "chance". Geliştirme aşamasını geçemedikleri için test yılları onları
  kurtaramazdı.
- Test dönemi Sharpe'ları, Chance ortancasıyla karşılaştırmalı:

  | Test | Sharpe | Chance ortancası |
  |---|---|---|
  | BTC | −0.234 | −0.232 (0.002 altında) |
  | ETH | −0.79 | −0.25 |

- Machine test yıllarında da önceden kaydedilen yöntemle her ay yalnızca geçmiş günlerle yeniden eğitildi; site bunu
  böyle söylüyor.
- Kehanet testi eklenmedi, çünkü iki varlıkta da tutmamıştı.
