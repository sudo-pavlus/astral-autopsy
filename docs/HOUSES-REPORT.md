# Evler raporu (ön yüz yeniden tasarımı), 2026-12-03

İbrahim'in kararı: düz kaydırmalı sayfa, bir "evler" görsel romanına dönüştü. Gece haritasında her düşünce okulunun
bir evi var. Bir eve tıklayınca kamera yaklaşıyor ve içeri giriliyor; içeride anlatıcı ve evin ustası diyalogla
hikâyeyi anlatıyor, grafikler de odanın içindeki nesneler olarak duruyor.

Yalnızca ön yüz değişti. `web/data`, export, anlatım dosyaları ve hiçbir sayı değişmedi. Push yapılmadı; `rules/`,
`results/`, README ve `docs/readme/` klasörlerine dokunulmadı.

## Yapı

- **Harita (hub):** `web/public/houses/map.jpg`, ana oturumun Gemini ile ürettiği illüstrasyon (1376×768).
  - Hotspot'lar `hotspots.json` dosyasından geliyor; konumlar görüntünün yüzdesi olarak veriliyor.
  - Yedi ev var: Gözlemevi (I), Astrologer'ın Evi (II), Machine'in Evi (III), Chance'in Evi (IV), Anatomi Tiyatrosu
    (V, "en son gezilmeli") ve Gözetleme Kulesi (VI); "Kendi İnancın" odası numarasız.
  - Her kapı baştan açık; ziyaret edilen evde küçük bir mum yanıyor.
  - Kısa uyarı satırı haritanın üstünde, tam uyarı metni aşağıda duruyor.
- **Girmek:**
  - Kamera evin dikdörtgenine yaklaşıyor (yaklaşık 900 ms; destekleyen tarayıcıda View Transitions API), sonra odanın
    iç mekân illüstrasyonuna geçiliyor.
  - Çıkmak için "Out to the night" düğmesi, Esc ya da tarayıcının geri düğmesi kullanılabiliyor.
  - Her odanın bir adresi var (`#/astrologer` gibi), yani odalara doğrudan bağlantı verilebiliyor.
  - Hareket azaltıldığında yakınlaşma yok, yalnızca kısa bir geçiş var.
- **Oda içi:**
  - Astrologer, Machine ve Chance'in portreleri sol altta (README görsellerinin kopyaları). Gözlemevi, tiyatro,
    inanç odası ve kule yalnızca anlatıcının.
  - Diyalog kutusunda her adımda bir iki cümle var. Tıklama, Space ya da Enter ilerletiyor; Shift+Enter geri götürüyor.
    "Skip to the evidence" bağlantısı hep görünür. Bitmiş bir oda "Hear it again" ile yeniden açılıyor.
  - Diyalog adımları anlatım altyazılarından ve mevcut perde metinlerinden geliyor. Ustaların kısa karakter
    satırlarında yeni iddia ve rakam yok; bunu bir test denetliyor. Kazanan dili de testle yasak.
  - Ses açıksa odanın anlatımı (bm_george) girişte çalıyor.
  - Diyalogdan sonra "kanıt" geliyor: mevcut grafikler, yöntem levhaları, line-up, sertifika paneli ve kitap seçimi,
    yaldızlı çerçeveler içinde ve değiştirilmeden.
- **Machine odası:**
  - Zaman şeridi: "2020: ısınma (yalnızca öğreniyor) | 2021–2023: her ay yeni küçük bir sınav | 2024 – Ekim 2026:
    final sınavı".
  - Machine'in final sonucu veriden olduğu gibi gösteriliyor.
  - Kesik çizgili eğrinin etiketi: "trained with the answers in view, not a test".
- **Tek sayfa okuma modu:** `#/read` ve başlıktaki "Read as one page" bağlantısı bugünkü sayfayı değiştirmeden
  gösteriyor. Eski testlerin hepsi bu sayfaya karşı çalışıyor; jüriler, ekran okuyucular ve zorlanan telefonlar için
  güvenlik ağı bu.

## Kontroller (son durum, `db0f0c0`)

- **Web:** 295 test geçiyor; `run build` ve `run check` temiz. CSS sıkıştırılmış haliyle 19.0 KB (bütçe 20 KB).
  Bütçe artırılmadı.
- **axe:** 34 taramanın tamamı 0 ihlal. Taranan sayfalar:
  - tek sayfa okuma modu, panel kapalı ve açık;
  - hub;
  - yedi oda, diyalog ve kanıt halleriyle;
  - hepsi 1440 ve 375 piksel genişlikte.
- **Ekran görüntüsü betiği:** 1440, 375 ve 360 pikselde temiz; konsol hatası, dış istek ve yatay taşma yok. Betik şu
  yolları da baştan sona deniyor:
  - klavyeyle tur ve geri tuşu;
  - bilinmeyen adresle açılış;
  - tek sayfa bağlantısı;
  - her odanın diyalog ve kanıt hali.
- **Yeni testler:**
  - hotspot şeması (22 tür bozuk dosya);
  - adres yönlendirmesi, içeri ve dışarı;
  - yedi odanın hepsine klavyeyle girip çıkma;
  - odak yönetimi ve hareket azaltma;
  - diyalog ilerletme;
  - diyalogda rakam ve kazanan dili olmadığı (adımlar gerçek altyazı dosyalarından çözülerek);
  - Machine zaman şeridi;
  - telefon kırpma hesabı.
- Tek sayfa modu eski testlerin hepsini geçiyor.
- `web/data`, export ve anlatım dosyaları değişmedi; bu tur boyunca `web/data` için `git diff` boş.

## Ekran görüntüleri

| Görünüm | 1440 | 375 |
|---|---|---|
| Harita | ![](screenshots/houses/hub-1440.jpg) | ![](screenshots/houses/hub-375.jpg) |
| Machine'in evi, diyalog | ![](screenshots/houses/room-machine-dialogue-1440.jpg) | ![](screenshots/houses/room-machine-dialogue-375.jpg) |
| Machine'in evi, kanıt (zaman şeridi, final sınavı) | ![](screenshots/houses/room-machine-evidence-1440.jpg) | ![](screenshots/houses/room-machine-evidence-375.jpg) |
| Chance'in evi, diyalog | ![](screenshots/houses/room-chance-dialogue-1440.jpg) | ![](screenshots/houses/room-chance-dialogue-375.jpg) |
| Astrologer'ın evi, diyalog | ![](screenshots/houses/room-astrologer-dialogue-1440.jpg) | ![](screenshots/houses/room-astrologer-dialogue-375.jpg) |
| Tiyatro, kanıt | ![](screenshots/houses/room-theatre-evidence-1440.jpg) | ![](screenshots/houses/room-theatre-evidence-375.jpg) |

## Kiro ve kredi

| Çalıştırma | Ne | Kredi |
|---|---|---|
| h01 | Hub, adres yönlendirmesi, oda iskeleti, tek sayfa modu | ≈ 61 |
| h02 | Diyalog ve ustalar, çerçeveli kanıt, Machine zaman şeridi | ≈ 71 |
| h03 | Telefon başlığı ve kapıları, etiketler, aydınlık odalar, canlı altyazı | ≈ 44 |
| **Bu tur** | **3 çağrı** | **≈ 176** (bütçe 6 / 500) |

Round 3'ten beri toplam yaklaşık 1922 kredi (tavan 2400).

## Görsellerin teslimi ve dördüncü çalıştırma (h04)

- Ana oturumun illüstrasyonları (1376×768, toplam yaklaşık 1.6 MB) kendi bütçeleri içinde: toplam 2.5 MB, harita
  360 KB, her oda 300 KB. Bütçeyi artırmak gerekmedi.
- Diyalog kutusu ve portre çerçevesi illüstrasyonların mürekkepli çizgi roman tarzına uyduruldu: kalın koyu çizgi,
  içinde altın ince çizgi, kare köşeler.
- README portreleri yalnızca CSS ile hafif bir mürekkep işleminden geçiyor; orijinal dosyalara dokunulmadı.
- Her hotspot, merkezinde en az 44×44 px'lik bir tıklama alanına sahip. Telefonda büyütülmüş inanç ve kule alanları
  küçük genel haritada yaklaşık 10 px üst üste biniyor; telefonda etiketli kapılar kullanıldığı için sorun değil, bu
  da testle denetleniyor.
- Altbilgide her iki modda da şu satır var: "Illustrations generated with Google Gemini for this project."
- README'deki hero görseli odalarda kullanılmıyor; bunu bir test denetliyor.
- Web testleri 304; build ve check temiz; axe 0 ihlal. CSS 19.1 / 20 KB.

## Bilinen sınırlar

- Safari ve Firefox'ta denenmedi. View Transitions desteklemeyen tarayıcılarda geçiş CSS ile yapılıyor.
- Canlı altyazının diyalog kutusunda görünmesi yalnızca birim testleriyle doğrulandı; gerçek bir odada ses açıkken
  izlenmedi ve kimse dinlemedi.
- Telefonda her kapının görüntü kırpıntısı geniş tutuldu; komşu evler de görünüyor.
- Tiyatro ve Machine odası test dönemi sonuçlarını, verideki metinlerle aynen gösteriyor.

## Ana oturumdan gerekenler

- Görseller ve hotspot'lar geldi ve kullanılıyor. Hotspot dosyası değişirse şema korunmalı: `image`, `image_size`,
  `hotspots[{id, label, x, y, w, h}]`, kimlikler tam olarak yedi ev. Aksi halde hub kapı listesine düşer.
- İllüstrasyonlar toplam 1.8 MB, kendi bütçeleri içinde (toplam 2.5 MB; harita 360 KB, her oda 300 KB). Daha büyük
  görsel gelirse bütçe ölçülerek ayarlanmalı.
- Act 6 dışında yeni anlatım gerekmiyor. İnanç odasının (5b) anlatımı menü kurulunca yazılabilir.
- README'nin yeni ön yüzü anlatması gerekirse (harita, odalar, `#/read`), o dosya sizde.


## Görseller ve hotspot'lar

İllüstrasyonlar ve hotspot'lar ana oturumdan geldi; Kiro'nun ilk çalıştırması sırasında yer tutucuların yerine
konuldular. Gerçek dosya şeması:

```
{schema, schema_version, image: "houses/map.jpg", image_size: {width, height}, units, hotspots: [{id, label, x, y, w, h}], credit}
```

Kimlikler tam olarak yedi ev olmalı ve dikdörtgenler görüntünün içinde kalmalı. Dosya geçersizse ya da harita
yüklenmezse hub, etiketli kapı listesine düşüyor ve sitenin geri kalanının çalıştığını söylüyor.
