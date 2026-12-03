# Menü raporu (Act 5b, "Kendi inancın"), 2026-12-03

Menü yalnızca tanımlayıcı: hiçbir Combo Holm ailesinde değil, hiçbiri hüküm almıyor. Ön kayıt ana oturum
tarafından `6b3bd26` ile commit edildi (`rules/menu.yaml`, `docs/preregistration-2026-12-03-menu.md`). Sahip, test
dönemi bloğunun eklenmesine "evet" dedi. Bu turda `rules/` klasörüne dokunulmadı ve yükleyici dosyayı olduğu gibi
kabul etti. Push yapılmadı.

## Commit'ler

| Adım | Commit | Ne |
|---|---|---|
| n01 | 4bbee31 | Spec değişikliği, `menu.py`, export ve CLI kodu; yalnızca sentetik veriyle denendi. |
| n02 | 4c35548 | Önce astronomi çapraz kontrolü, sonra gerçek veriyle tek koşu ve `web/data/menu`. |
| n03 | 0a23267 | İnanç odasında menü arayüzü ve "menünün en iyisi" sahnesi. |
| n04 | (son commit) | Her Combo'nun tanımlayıcı tespit sınırı (m = 1) export'a ve sertifikaya eklendi. |

## Sonuçlar (tanımlayıcı)

- **Izgara:** 672 anahtar → 480 Combo. 192 anahtar yapısal olarak kullanılamıyor:
  - 84 spot (pozisyon tutamaz);
  - 84 spot kopyası;
  - 24 tümleyen kopyası.
- Hiçbir durum çok seyrek ya da çok sık çıkmadı. 8 Combo ön kayıtlı Astrologer testlerinin ikizi; test edilemeyen
  Combo yok.
- **Astronomi çapraz kontrolü** (fiyatsız, gerçek efemeris, 2020–2023):
  - menünün Mercury retro durumu, Astrologer kuralının günleriyle gün gün aynı;
  - Ay evreleri ve Venüs/Mars durakları gökyüzü modülüyle uyuşuyor.
- **Çoklu test:** 2020–2023'te 480 Combo'nun 34'ü p < 0.05 gösteriyor. Yalnızca şans altında beklenen sayı
  E = 12012200/501501 ≈ 23.95. Bu bir sayım, düzeltme değil.
- **"Menünün en iyisi"** (önceden sabitlenmiş kural: futures 1x adaylar arasında en küçük tek yönlü geliştirme p'si):
  - Seçilen Combo: `sun-cardinal|long-in-short-out|BTCUSDT|futures`, yani Güneş öncü burçlardayken long, değilken
    short.
  - Geliştirme p'si 0.0020: 500 kaydırmanın hepsini geçti, mümkün olan en küçük değer.
  - Güneş burcu takvim mevsimidir; bu "kural" aslında belirli aylarda long, diğerlerinde short.
  - Test dönemi bloğu: Sharpe −0.168, kendi test-dönemi Chance ortancası −0.204, yani "üstünde". p yok, hüküm yok.
  - Sahne bunu açıklamadan önce uyarıyı gösteriyor: kural 480 kural taranarak bulundu ve yaklaşık 24'ü şansla
    p < 0.05 verirdi.
- **İkizler:** kendi 500 kaydırmalı test bloklarını taşıyorlar. Sertifikalarında, Autopsy'nin aynı pozisyonları tüm
  izinli kaydırmalara karşı gösterdiği ve bu yüzden iki ortancanın biraz farklı olabileceği yazıyor.
- **Mühür:** `menu.load_test_block_market` paketteki üçüncü ve son `unseal_test=True` yeri. Yalnızca final kaydının
  sha256'sı doğrulandıktan sonra çalışıyor. Test bloğu koşusu 16 saniye sürdü.

## Boyutlar

- `web/data/menu`: 481 dosya, yaklaşık 15.9 MB ham, 5.3 MB gzip.
  - En büyük Combo dosyası 72 KB, ortanca 29 KB.
  - İndeks 118 KB; tasarımda tahmin edilen 65 KB'tan büyük.
- Bütçeler ölçülen değer + %25 olarak kondu.
- Tüm site verisi 20.9 MB; test dönemi açıldıktan sonraki tavan 32 MB.
- `results/menu-2026-12-03.json` 21 MB ve commit edildi. Depo için büyük; isterseniz sıkıştırılmış ya da harici
  saklanabilir.

## Kontroller

- Python tam paket 1143 test geçti.
  - İlk koşuda `test_final.py::test_determinism_identical_bytes` bir kez başarısız oldu.
  - Bu test tek başına, altı eşzamanlı kopya halinde ve aynı dosya sırasıyla tekrar tekrar geçti; ikinci tam koşuda da
    geçti.
  - Bu, daha önce iki kez görülen (bir build ve Machine kalibrasyonu) aralıklı hatanın üçüncü örneği. Kök neden hâlâ
    bilinmiyor. Ayrı bir inceleme oturumu öneririm.
- **Web:** 328 test geçiyor; `run build` ve `run check` temiz.
- **axe:** inanç odası, menü ve sahne dahil 0 ihlal.
- **Ekran görüntüsü betiği:** temiz.
- **Menü ve export testleri:** 222 test geçiyor.

## İnanç odası (kulübe)

- **Diyalog:** anlatıcının dört açılış cümlesinden sonra "the best of the menu" sahnesi geliyor. Sıra şöyle:
  1. Önce uyarı: kural 480 kural taranarak bulundu ve yaklaşık 24'ü şansla p < 0.05 verirdi.
  2. Sonra seçilen kuralın geliştirme sonucu.
  3. En son test bloğu.
- **Seçim:** tarayıcı hiçbir şey seçmiyor; seçilen kural indekste yazıyor.
- **Menü:**
  - Ziyaretçi bir gök durumu, bir bahis, bir coin ve bir piyasa seçiyor.
  - Kullanılamayan seçenekler verideki sebeple kapalı.
  - Sertifikada 2020–2023 bloğu var: Sharpe, kendi Chance ortancası, p, tespit sınırı, Chance bulutu içindeki eğri.
  - Sertifikada 2024–2026 bloğu var: ortancanın üstünde mi altında mı; p yok, hüküm yok.
  - Tarama uyarısı her zaman görünür.
- **Yükleme:** önce yalnızca indeks yükleniyor; bir Combo dosyası ancak seçilince yükleniyor.
- **Metin:** "best" kelimesi yalnızca alıntılanan sahne başlığında geçiyor; bunu bir test denetliyor. Tiyatronun
  hub satırı "Visit it last" oldu.
- **Benim düzeltmem:** tespit sınırı cümlesi değerin altına, ayrı satıra alındı.

## Kredi

| Çalıştırma | Kredi |
|---|---|
| n01 | ≈ 52 |
| n02 | ≈ 45 |
| n03 | ≈ 62 |
| n04 | ≈ 17 |
| **Toplam** | **≈ 176 (4 / 300)** |

Round 3'ten beri toplam: yaklaşık 2116 kredi. Tavan 2800.

## Açık sorular

1. İkizlerin test bloğu: ön kayıttaki ifade harfiyen uygulandı (500 kaydırma). İsterseniz ikizler Autopsy'nin bloğunu
   gösterebilir.
2. Combo'ların 2x/3x eğrileri, tasfiye günleri ve işlem listesi veride var ama sitede henüz gösterilmiyor.
3. 21 MB'lık menü sonuç dosyasının depoda kalıp kalmayacağı.
4. Aralıklı hata için ayrı bir inceleme.
