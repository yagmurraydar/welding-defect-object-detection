# Aşama 10 — PatchCore Anomaly Detection Deneyi

> Durum: İlk PatchCore deneyi tamamlandı. Validation ve bağımsız test sonuçları kaydedildi. Sonuçlar, EfficientAD ve nesne tespit modelleriyle yapılacak karşılaştırmalar öncesinde başlangıç referansı (baseline) olarak kullanılacaktır.

## 1. Deneyin amacı

Bu deneyin amacı, kaynak görüntülerinde normal kaynak görünümünden sapmaları görüntü düzeyinde tespit etmektir. Proje danışmanının yönlendirmesiyle `Good Welding` sınıfı korunmuş ve anomaly detection yaklaşımında normal sınıf olarak kullanılmıştır.

Bu deney, ana YOLO nesne tespiti görevinden ayrıdır:

- **Object detection:** Kusur sınıfını belirler ve kusurun konumunu bounding box ile gösterir.
- **Anomaly detection:** Görüntünün normal mi anormal mi olduğunu ve anomali skorunu tahmin eder. Bu PatchCore deneyi kusurun adını veya YOLO bounding box konumunu üretmez.

## 2. Kaynak veri seti ve normal/anormal ayrımı

Kaynak veri seti Roboflow Universe üzerindeki *Weld Quality Inspection*, Version 9 veri setidir. Kaynak veri setinin toplam 3.657 görüntüsü vardır ve altı anotasyon sınıfı korunmuştur:

| ID | Sınıf |
|---:|---|
| 0 | Bad Welding |
| 1 | Crack |
| 2 | Excess Reinforcement |
| 3 | Good Welding |
| 4 | Porosity |
| 5 | Spatters |

Anomaly detection alt veri seti, kaynak veri setinin mevcut train/valid/test bölünmeleri korunarak hazırlandı. Etiket dosyalarındaki sınıflara göre görüntüler şu kuralla ayrıldı:

- `good`: Görüntüde yalnızca `Good Welding` anotasyonu bulunan örnekler.
- `defect`: En az bir kusur sınıfı anotasyonu bulunan örnekler. `Good Welding` ile kusur sınıflarını birlikte içeren karışık görüntüler de bu gruba alındı.

| Bölüm | Normal (`good`) | Anormal (`defect`) | Toplam |
|---|---:|---:|---:|
| Train | 783 | 0 | 783 |
| Validation | 128 | 293 | 421 |
| Test | 73 | 132 | 205 |
| **Toplam** | **984** | **425** | **1.409** |

Eğitimde yalnızca 783 normal görüntü kullanıldı. Validation ve test bölümlerindeki kusurlu görüntüler, `defect_only` ve `mixed_good_and_defect` örneklerinin birleşimidir. Nihai test bölümü model eğitimi veya eşik seçimi için kullanılmadı.

### Etiketleme sınırlaması

`good_only`, anotasyon dosyasında yalnızca `Good Welding` sınıfının bulunması anlamına gelir; görüntünün görsel olarak kesinlikle kusursuz olduğunu tek başına kanıtlamaz. Görsel örneklem kontrolü yapıldı, ancak 984 normal adayın tamamı uzman tarafından tek tek doğrulanmış değildir. Bu durum sonuçların yorumunda dikkate alınmalıdır.

## 3. Veri düzeni

Anomalib `Folder` veri modülüyle aşağıdaki düzen kullanıldı:

```text
Weld quality inspection.anomaly/
├── train/
│   └── good/       # 783 normal eğitim görüntüsü
├── valid/
│   ├── good/       # 128 normal validation görüntüsü
│   └── defect/     # 293 anormal validation görüntüsü
└── test/
    ├── good/       # 73 normal test görüntüsü
    └── defect/     # 132 anormal test görüntüsü
```

Görüntü sayıları Colab ortamında tekrar kontrol edildi. Kaynak YOLO veri seti ve bounding box anotasyonları değiştirilmedi. Anomaly detection deneyi için görüntü düzeyinde sınıflandırma yapıldığından bu deneyde YOLO bounding box dosyaları kullanılmadı.

## 4. Ortam ve model yapılandırması

| Bileşen | Kullanılan değer |
|---|---|
| Anomalib | 2.8.0 |
| Python | 3.13.16 / sonraki oturumda 3.13.18 |
| PyTorch | 2.14.1+cu130 |
| Donanım | NVIDIA Tesla T4 |
| GPU belleği | 14.56 GB |
| Model | PatchCore |
| Backbone | Wide ResNet-50-2 |
| Özellik katmanları | `layer2`, `layer3` |
| Ön eğitim | ImageNet pretrained backbone |
| Girdi boyutu | 160 × 160 |
| Train batch size | 8 |
| Evaluation batch size | 8 |
| Coreset sampling ratio | 0.1 |
| Nearest neighbors | 9 |
| Eğitim görüntüsü | 783 normal görüntü |

PatchCore, normal görüntülerden çıkarılan yerel özellikleri bir memory bank içinde saklar. Bu nedenle klasik anlamda gradyan tabanlı ağırlık optimizasyonu yapılan bir eğitim döngüsü değildir. Anomalib çalıştırmasında `max_epochs=1` kullanıldı; ana işlem özellik çıkarımı ve coreset seçimi oldu.

### Bellek optimizasyonu

İlk 256 × 256 çözünürlük denemesinde coreset/memory bank oluşturma aşamasında GPU out-of-memory hatası görüldü. Deney, 160 × 160 girdi ve batch size 8 ile tekrar yapılandırıldı. Bu ayarla eğitim ve coreset oluşturma tamamlandı.

Oluşan PatchCore memory bank boyutu:

```text
(31320, 1536)
```

Yani memory bank 31.320 adet, 1.536 boyutlu özellik vektörü içerir.

## 5. Checkpoint ve tekrar üretilebilirlik

Kullanılan 160 × 160 checkpoint:

```text
anomalib_results/Patchcore/welding_patchcore_fit_160/v1/weights/lightning/model.ckpt
```

Kontrol sırasında checkpoint boyutu yaklaşık 278.62 MB, checkpoint içindeki `model.memory_bank` boyutu `(31320, 1536)` olarak doğrulandı. Aynı boyutta başka bir kayıt (`v0`) da Drive'da saklandı. Önceki 256 × 256 denemeye ait checkpoint ayrı olarak korundu.

Büyük checkpoint ve veri seti ZIP'i Google Drive'da saklanır; GitHub deposuna büyük model ağırlıkları veya veri seti arşivi eklenmez. Notebook ve metin tabanlı deney raporu GitHub'da tutulur.

## 6. Değerlendirme yöntemi

Modelin görüntü düzeyinde ürettiği `pred_score` değerleri kullanıldı. Ground-truth etiketleri `gt_label` alanından alındı (`0 = normal`, `1 = defect`). AUROC ve AUPR, ham tahmin skorlarından bağımsız olarak scikit-learn metrikleriyle yeniden hesaplandı.

Validation üzerinde en iyi F1 eşiği 0.5 bulundu. Bu eşik test değerlendirmesine geçmeden sabitlendi ve test kümesinde değiştirilmedi.

### Validation sonuçları

| Metrik | Sonuç |
|---|---:|
| Image AUROC | 0.8950 |
| Image AUPR | 0.8992 |
| Best Image F1 | 0.9522 |
| Kullanılan eşik | 0.5 |
| TN | 103 |
| FP | 25 |
| FN | 4 |
| TP | 289 |

Validation confusion matrix:

| Gerçek sınıf | Tahmin: Normal | Tahmin: Anormal |
|---|---:|---:|
| Normal | 103 | 25 |
| Anormal | 4 | 289 |

### Bağımsız test sonuçları

| Metrik | Sonuç |
|---|---:|
| Image AUROC | 0.8595 |
| Image AUPR | 0.8519 |
| Accuracy | 0.8829 |
| Precision | 0.8506 |
| Recall | 0.9924 |
| F1 | 0.9161 |
| Balanced Accuracy | 0.8387 |
| Sabit eşik | 0.5 |
| TN | 50 |
| FP | 23 |
| FN | 1 |
| TP | 131 |

Test confusion matrix:

| Gerçek sınıf | Tahmin: Normal | Tahmin: Anormal |
|---|---:|---:|
| Normal | 50 | 23 |
| Anormal | 1 | 131 |

Test bölümünde 132 kusurlu görüntünün 131'i anormal olarak işaretlendi. Bununla birlikte 73 normal görüntünün 23'ü yanlış alarm üretti. Bu nedenle modelin kusurları kaçırmama yönündeki yüksek recall değeri ile yanlış alarm oranı birlikte değerlendirilmelidir.

## 7. Sonuçların yorumu

Validation AUROC değeri 0.8950 iken bağımsız test AUROC değeri 0.8595 oldu. Testte F1 değeri 0.9161 ve recall değeri 0.9924 olarak hesaplandı. Bu sonuçlar PatchCore'un bu veri ayrımında görüntü düzeyinde normal/anormal ayrımı için umut verici bir başlangıç baseline'ı olduğunu göstermektedir.

Bununla birlikte:

1. Testte 23 yanlış pozitif tahmin bulunmaktadır. Normal görüntülerde yanlış alarmı azaltmak önemli bir sonraki hedeftir.
2. Test kümesindeki sonuçlar yalnızca 205 görüntüye dayanmaktadır; farklı kaynak görüntüler, üretim koşulları ve daha geniş testlerle doğrulanmalıdır.
3. Sınıf etiketleri otomatik olarak anotasyonlardan türetildi. `Good Welding` anotasyonunun bulunduğu her görüntünün fiziksel olarak hatasız olduğu garanti edilmez.
4. Bu deney image-level anomaly detection deneyidir; kusur türünü sınıflandırmaz ve bounding box doğruluğunu ölçmez.
5. Anomaly heatmap çıktıları görsel olarak incelenebilir; ancak piksel düzeyinde ground-truth maskeler bulunmadığından segmentation performansı iddia edilmez.
6. Çıkarım gecikmesi, FPS, CPU/GPU kaynak kullanımı ve model boyutu için kontrollü benchmark henüz yapılmadı. Bu nedenle gerçek zamanlı performans iddiası yoktur.

## 8. Sonraki çalışmalar

- Aynı train/validation/test ayrımı ile EfficientAD deneyi yapmak.
- PatchCore ve EfficientAD modellerini image AUROC, AUPR, F1, precision, recall, balanced accuracy, yanlış alarm ve kaçırılan kusur sayısı üzerinden karşılaştırmak.
- Modellerin çıkarım süresini aynı donanım, aynı girdi boyutu ve batch size 1 ile ölçmek.
- Ana nesne tespiti hattında YOLO26, YOLO11, YOLOv8 ve RT-DETR gibi mimarileri karşılaştırmak.
- Küçük kusurlar için yüksek çözünürlüklü özellik katmanı (P2) ve attention gibi mimari iyileştirmeleri kontrollü deneylerle incelemek.

## 9. Deney çıktıları

Google Drive'da saklanan test çıktıları:

```text
Welding Defect Project/
└── patchcore_final_results/
    ├── patchcore_test_predictions.csv
    └── patchcore_test_metrics.json
```

Checkpoint Google Drive'daki `anomalib_results` klasöründe saklanır.

## 10. Kaynaklar

- Anomalib 2.8.0 documentation: https://anomalib.readthedocs.io/en/lib-v2.8.0/
- Anomalib EfficientAD reference: https://anomalib.readthedocs.io/en/stable/markdown/guides/reference/models/image/efficient_ad.html
- EfficientAD paper: https://arxiv.org/abs/2303.14535
- Source dataset: https://universe.roboflow.com/welding-2bplp/weld-quality-inspection-rei9l/dataset/9

Dataset license: CC BY 4.0. The dataset source and creator attribution must be retained in public project materials.
