# Web turu raporu (2026-12-01, öğleden sonra)

Kısaca: Export modülü ve sitenin ilk çalışan hali hazır. 1, 2, 4 ve 5. perdeler gerçek geliştirme dönemi verisiyle
çalışıyor, 3. perde (Makine) şık bir yer tutucu. Menünün (5b) yalnızca spec'i yazıldı. Bu turda 7 Kiro çağrısı yapıldı
ve yaklaşık 579 kredi harcandı (sınır 25 çağrı / ~700 kredi). 2e37fac'tan sonra 15 yerel commit var; hiçbiri push
edilmedi. Test dönemi mühürlü: hiçbir dosyada 2024–2026'ya ait bir piyasa değeri ya da sonuç yok.

## Siteyi yerelde görmek için

Node.js 26 gerekiyor. `web/data/` commit'li olduğu için Python ya da piyasa verisi gerekmiyor.

```bash
cd ~/Projects/astral-autopsy && npm --prefix web ci && npm --prefix web run dev
```

Sonra tarayıcıda http://localhost:5173/ adresini aç.

Statik derleme ve tüm kontroller (boyut bütçeleri, kontrast, yasak kalıplar, manifest hash'leri) için:

```bash
npm --prefix web run build
```

## Yapılanlar

| Adım | Sonuç | Commit |
|---|---|---|
| Kiro ajanı | `web/**` yazma izni ve `npm --prefix web …` eklendi. Yasak listesi korundu; `npx` ve `npm publish` da yasaklandı. | c0125dc |
| Ürün metni | "Sabit kaldıraç Sharpe'ı değiştiremez" cümlesi yumuşatıldı: "kaldıraç riski değiştirir, beceriyi değil; hükümler 1x ile verilir" (product.md, BRIEF). | 9ef0574 |
| Export spec'i | requirements, design ve 14 görevli tasks; açık sorular karara bağlandı. | 9c8ab98 |
| Export kodu | `python -m astral_autopsy build --out web/data`: 54 dosya, 2,6 MB ham / 0,48 MB gzip, 7 saniye. Referans kapısı birebir geçti (her sayı `results/dev-report-2026-12-01.json` ile aynı). Byte düzeyinde aynılık iki ayrı süreçte doğrulandı. | ac539d2, 9b39563, ba3acf7 |
| Web iskeleti ve 1. perde | Vite, TypeScript, görsel sistem, veri katmanı, çark ve "fiyatın üstündeki gökyüzü". | 51eaf91 |
| 2, 4 ve 5. perdeler | "Bot neden işlem yaptı?" paneli, yöntem sayfası ve 3. perde yer tutucusu. | f4652d5 |
| Görsel düzeltmeler | İki inceleme turunda 17 bulgu düzeltildi. | effbdff, 2f2086a |
| Erişilebilirlik | axe taraması (WCAG 2.1 A/AA), 1440 ve 375 px'te 0 ihlal. | e603831 |
| Kararlar | Kural kapsamında alınan 12 teknik karar kendi commit'inde: `docs/decisions-2026-12-01-web.md`. | d2d8aeb |
| Menü spec'i | 5b perdesi: 480 betimleyici kombinasyon, hiçbiri Holm ailesinde değil. | 5a03297 |
| Belgeler | `docs/kiro-usage.md` (hackathon yazısı için Kiro günlüğü), bu rapor, ekran görüntüleri, README güncellemesi. | son commit |

Testlerin hepsi yeşil:
- Python: 746 test geçiyor (tam set 151 sn); export testleri 86.
- Web: 100 Vitest testi geçiyor.
- `npm --prefix web run build`: tüm bütçeler tutuyor; statik tarama ve kontrast kontrolü temiz.

Lisans taraması: 52 paket, izin dışı lisans yok. axe-core yalnızca test bağımlılığı.

### Perdeler

1. **Çağırma.** Ziyaretçinin UTC gününe ait gök, yavaşça dönen gravür bir zodyak çarkında gösteriliyor (300 sn'de bir
   tur; hareket azaltma açıksa duruyor). Ay evresi, gök cisimlerinin yazılı listesi ve tarih seçici var; tarih,
   2020–2027 aralığına sıkıştırılıyor ve bu durum belirtiliyor. Son adımda 2020–2023 BTC fiyatı gösteriliyor; üstünde
   ay evreleri, Merkür retrosu ve ay tutulmaları sıralar halinde duruyor.
2. **Astrolog konuşuyor.**
   - Seçiciler: kural, varlık, mod ve kaldıraç (spot'ta yalnızca 1x).
   - Grafikler: log ölçekli fiyat, LONG/SHORT şeritleri, işlem rayı, özsermaye ve "yalnızca referans" al-tut çizgisi.
   - Vadeli al-tut uyarısı: "Why?" bağlantısının arkasında; vadeli referans çizildiği her yerde DOM'da bulunuyor.
   - Oynatma çubuğu ve işlem tablosu.
   - Panel: işlemden kurala, gök olayına (olayın kendi anına ait küçük çarkla) ve séance metnine iniyor. Klavyeyle
     açılıyor, odak başlığa gidiyor, Esc ile odak açan düğmeye dönüyor.
3. **Makine.** "The Machine has not yet spoken." Sayı içermeyen bir yer tutucu; `manifest.availability` alanından
   okunuyor.
4. **Şans.**
   - Bulut: 1000 kaydırılmış takvimden 100'ü, Canvas üzerinde.
   - Kuralın kendi eğrisi en parlak altın çizgi.
   - Tasfiye edilen vadeli al-tut ekseni bozmuyor: eksenden çıktığı yerde tasfiye gününü yazan kan kırmızısı bir not
     var.
   - Gravür histogram ve sıralama/p metinleri; metinlerin hepsi veriden geliyor.
5. **Otopsi.**
   - Aile bandı: m = 12, Makine testleri beklemede.
   - Aile sırasıyla 10 ölüm belgesi: ölüm nedeni "chance", Sharpe, Şans medyanı, p, Holm p, tespit sınırı cümlesi ve
     mühürlü test dönemi bloğu.
   - 10 spot belgesi kapalı bir `<details>` içinde ("betimleyici, ailede değil").
   - Ardından "Do you have a belief?" tanıtımı geliyor.
6. **Kapanış.** Yöntemler sade dille anlatılıyor: dönemler, maliyetler, D gününe atanan funding, spot mumlarla
   fiyatlanan vadeli, dairesel kaydırma null'ı, m = 12 ile Holm ve tespit sınırı. Ardından kaynaklar, lisanslar,
   build id ve tam uyarı metni.

Uyarı metni açılış bölümünde, menü tanıtımının yanında ve kapanışta tam olarak, her perdenin sonunda kısaca yer alıyor. Sonuç sayılarının ve
hüküm cümlelerinin hiçbiri TypeScript'te yazılmıyor; hepsi export'un `_display` ve `_text` alanlarından okunuyor.

### Ekran görüntüleri (`docs/screenshots/`, her biri 1440 ve 375 px)

`00-opening`, `01-summoning-wheel`, `01-summoning-sky-over-price`, `02-astrologer-windows`, `02-astrologer-account`,
`02-why-did-the-bot-trade`, `03-machine-placeholder`, `04-chance-cloud`, `04-chance-histogram`, `05-autopsy-family`,
`05-autopsy-certificates`, `05b-belief-teaser`, `06-closing-method`.

Görüntüler `web/scripts/shoot.mjs` ile alındı: sistemdeki Chromium, playwright-core üzerinden. Betik ayrıca konsol
hatası, dış istek ve yatay taşma arıyor; son durumda üçü de yok.

## Kural kapsamında alınan kararlar

Ayrıntılar ve gerekçeler `docs/decisions-2026-12-01-web.md` dosyasında. Hiçbiri ön kayıtlı kuralları, Holm ailesini,
istatistik sabitlerini ya da test dönemi mührünü değiştirmiyor.

1. Bütçesini aşan veri dosyalarının bütçesi ölçülen boyut + %25 yapıldı (manifest 17/6 KB, Şans dosyaları 142/55 KB).
   İçerik kırpılmadı.
2. Geliştirme aşamasında düşen (`dev_fail`) testlerin ölüm belgeleri şimdi yayınlanıyor; test dönemi bloğu mühürlü.
3. Kural kaynakları `docs/astrologer-sources.md` dosyasından olduğu gibi gösteriliyor.
4. Kaldıraç cümlesi yumuşatıldı (gece raporu S13).
5. Vite 8 yerine Vite 7.3.8 kullanıldı; Vite 8, MPL-2.0 lisanslı lightningcss'e bağımlı.
6. d3-selection ve d3-axis kurulmadı (`innerHTML` yüzünden); eksenler elle çiziliyor.
7. playwright-core 1.65.1 (Apache-2.0) test bağımlılığı olarak eklendi; sistemdeki Chromium ile çalışıyor, tarayıcı
   indirilmiyor.
8. axe-core 4.14.0 (MPL-2.0) yalnızca test için kuruldu. CSP'yi yalnızca test tarayıcısı atlıyor; sitenin CSP'si
   değişmedi.
9. Şans bulutu alfa değeri 0,14 (tasarımda 0,10'du).
10. Kural görünen adları `export.py` içindeki sabit bir tablodan geliyor; YAML değişmedi.
11. 4. perdenin y ekseni yalnızca bulut ve kuraldan hesaplanıyor; tasfiye edilen referans bir notla belirtiliyor.
12. Bütçe nedeniyle Source Serif 4'ün optik boyut ekseni kullanılmadı.

Tur başında verilen kararlar (web yığını, `web/data` commit'li, 00:00 UTC anlık görüntüleri, ±72 saat, D günü
funding, spot mumlarla vadeli, axe yalnızca testte) aynen uygulandı.

## Bağımlılıklar (tam sürüm sabit)

| Paket | Sürüm | Lisans | Tür |
|---|---|---|---|
| d3-scale | 4.0.3 | ISC | çalışma zamanı |
| d3-shape | 3.2.1 | ISC | çalışma zamanı |
| @fontsource/cormorant-garamond | 5.3.0 | OFL-1.1 (font), paket MIT | font |
| @fontsource-variable/source-serif-4 | 5.3.1 | OFL-1.1 (font), paket MIT | font |
| vite | 7.3.8 | MIT | derleme |
| typescript | 7.0.2 | Apache-2.0 | derleme |
| @types/d3-scale, @types/d3-shape | 4.0.9, 3.2.0 | MIT | tip tanımları |
| vitest | 5.1.2 | MIT | test |
| playwright-core | 1.65.1 | Apache-2.0 | test (ekran görüntüsü, axe taraması) |
| axe-core | 4.14.0 | MPL-2.0 (sahip kararı: yalnızca test) | test |

d3'ün dolaylı bağımlılıklarının hepsi ISC lisanslı. Tam liste: `web/DECISIONS.md` ve
`node web/scripts/check-licenses.mjs --list`. Python tarafına bağımlılık eklenmedi.

## Kredi ve çağrılar

| Çalıştırma | İş | Kredi |
|---|---|---|
| r01 | export spec'i | 49 |
| r02 | web iskeleti ve 1. perde (r01 ile paralel) | 97 |
| r03 | export kodu (14 görev) ve gerçek export | 154 |
| r04 | 2–5. perdeler (Kiro shell'i kullanamadı, aşağıya bak) | 147 |
| r05 | 14 ekran görüntüsü bulgusu ve 2 export metin değişikliği | 92 |
| r06 | 3 hedefli düzeltme | 17 |
| r07 | menü spec'i | 21 |
| **Toplam** | **7 çağrı** | **≈ 579** |

Krediler Kiro'nun oturum dosyalarındaki `usage` alanlarından toplandı (`~/.kiro/sessions/…`). Kiro'nun kendi
panelindeki değerle karşılaştırılmadı.

## Kiro'nun yanlış yaptıkları ve nasıl yakalandı

Ayrıntısı `docs/kiro-usage.md` dosyasında; en önemlileri şunlar:

- **r04'te shell'i hiç kullanmadı.** İlk komutları izin listesi dışındaydı (`ls`, `pwd`, `cd … && …`). Bunlar
  reddedilince shell'in tamamen kapalı olduğunu sandı ve izinli `npm --prefix web …` komutlarını hiç denemedi. Kodu
  derlemeden ve test etmeden teslim etti, bunu da açıkça söyledi. Build'i ben çalıştırdım: bir TypeScript hatası
  vardı, elle düzelttim (`replaceChildren`'a `null` geçiyordu). Bir sonraki prompt izinli komut biçimlerini tek tek
  sayınca sorun ortadan kalktı.
- **Görmeden yazılan arayüzde 14 düzen hatası vardı.** Örnekler: birbirine giren şerit etiketleri, fiyatı gömen 100
  üçgen işaret, çizgilerin üstüne binen eksen etiketleri, görünmeyen bulut, mobilde grafiklerin üstünü örten kartlar,
  yatay taşma. Hepsi benim ekran görüntülerimle bulundu, r05'te düzeltildi.
- **r05'in "düzelttim" dediği bulutta kuralın kendi eğrisi görünmüyordu.** İkinci incelemede yakalandı. Kiro r06'da
  gerçek nedeni buldu: bir CSS kuralı eğriyi ilk adımda gizliyordu. Çarktaki merkezi kaymış disk de yanlış bir
  döndürme orijininden kaynaklanıyordu.
- **Export spec'indeki astronomi referans tarihleri ezberdendi.** Kiro bunu kendisi belirtti ve tarihleri
  Skyfield almanağıyla karşılaştırdı.

## Senin karar vermen gerekenler

1. **Push ve yayın.** Hiçbir şey push edilmedi. GitHub Pages için depo public olmalı ve Pages kaynağı seçilmeli; CI
   isteğe bağlı.
2. **Menü (5b)**, spec'teki açık sorular:
   - (a) Kombinasyonlar hiç test dönemi değerlendirmesi alacak mı, yoksa hep yalnızca geliştirme dönemi mi kalacak?
   - (b) 42 gök durumu ve iki "ayna" eşleme onaylanıyor mu? Aynalar çıkarılırsa 480 yerine 252 kombinasyon kalıyor.
   - (c) Bütçe artışı: veri toplamı 20 → 26 MB.

   Ayrıca spec, menü tanımı için yeni bir `rules/menu.yaml` öneriyor. Ön kayıt niteliğinde olduğu için senin onayını
   bekliyor. Menünün kodu bu turun bütçesine sığmadı; tahmini maliyeti ~150 kredi.
3. **Vadeli al-tut referansı.** Sabit birimli motorda bu referans 2022-06-18'de tasfiye oluyor. Sitede bir uyarı
   notuyla gösteriliyor. Günlük yeniden dengelenen bir referans istersen bu bir ürün kararı.
4. **Séance ve belge metinleri** geçici şablonlar; bunlar için ayrı bir seance spec'i yok. Ton senin zevkine göre
   ayarlanabilir.
5. **Kiro hook'ları** hâlâ yok; `.kiro/hooks/` yazımı etkileşimsiz modda onay istiyor. IDE'den eklemen gerekiyor.

## Doğrulanmayanlar ve sınırlar

- Yalnızca Chromium'da (1440×900 ve 375×812) bakıldı; Safari ve Firefox denenmedi. Lighthouse (LCP/CLS)
  çalıştırılmadı.
- Klavyeyle gezinme yalnızca "Neden?" panelinde test edildi; tüm kontrollerin klavyeyle uçtan uca gezilmesi otomatik
  bir testte yok.
- Hareket azaltma modu yalnızca axe taramasında açıldı; ayrıca davranış testi yazılmadı.
- Çarktaki Ay evresi düz bir terminatörle çiziliyor; elips biçiminde bir terminatör daha doğal görünürdü (küçük bir
  estetik konu).
- Mobilde 2. perdedeki fiyat paneli küçük kalıyor (tek eksen işareti); okunuyor ama sıkışık.
- Geliştirme dönemi sonuçları değişmedi: 10 Astrolog testinin hepsi `dev_fail`, en küçük ham p 0,143. Bu tur hiçbir
  istatistiği yeniden hesaplamadı. Export, raporun tohumlu null'larını yeniden kullanıyor ve referans kapısı her
  sayıyı karşılaştırıyor.
