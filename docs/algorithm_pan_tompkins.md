# Algoritma Pan-Tompkins (versi v5)

Implementasi ada di kelas `PanTompkins` pada `src/ecg_app.py`. Masukan berupa sinyal EKG yang sudah melewati prapemrosesan (`Denoiser`).

## Tahapan

1. **Filter turunan** — kernel [1, 2, 0, −2, −1] × (1/8)·f_s
2. **Pengkuadratan** — y[n] = (x[n])²
3. **Moving Window Integration (MWI)** — jendela 0,15·f_s = 54 sampel (150 ms)
4. **Ambang adaptif SPKI/NPKI** (Pan & Tompkins, 1985) — metode utama
   - T1 = NPKI + 0,25 (SPKI − NPKI), T2 = 0,5 · T1
   - Puncak sinyal: SPKI ← 0,125·P + 0,875·SPKI
   - Puncak derau: NPKI ← 0,125·P + 0,875·NPKI
   - Search-back bila selang antar-QRS > 1,66 × rerata 8 interval R-R terakhir (puncak dipulihkan dengan T2, SPKI ← 0,25·P + 0,75·SPKI)
   - Estimasi awal dari 2 detik pertama: SPKI = 0,25 × maks, NPKI = 0,5 × rerata
5. **Penolakan gelombang T** — kandidat < 360 ms setelah QRS sebelumnya dengan kemiringan < 0,5× ditolak sebagai gelombang T
6. **Koreksi lokasi puncak R** — pencarian maksimum ±0,05·f_s (±18 sampel) pada sinyal EKG

Mode pembanding `PT_THR_MODE = 'tetap'` (versi v4): ambang = `PT_THR_FACTOR` × persentil ke-99,5 sinyal MWI, dipakai untuk analisis sensitivitas.

## Parameter

| Parameter | Nilai |
|-----------|-------|
| Frekuensi sampling | 360 Hz |
| Jendela MWI | 54 sampel (150 ms) |
| Periode refrakter | 72 sampel (200 ms) |
| Batas penolakan gelombang T | 360 ms |
| Koefisien search-back | 1,66 |
| Toleransi evaluasi (Se, PPV, F1) | ±150 ms |

## Evaluasi

`src/evaluasi_mitbih.py` menjalankan `Denoiser` + `PanTompkins` tanpa GUI pada 48 rekaman MIT-BIH Arrhythmia Database dan menghitung Sensitivitas (Se), Positive Predictive Value (PPV), dan F1-score, baik untuk 48 rekaman penuh maupun protokol EC57.
