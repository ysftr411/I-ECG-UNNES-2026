# I-ECG: Intelligent ECG System

### Performa Algoritma Pan-Tompkins dan Analisis HRV untuk Explainable AI (XAI) Diagnosa Kesehatan Jantung pada Sistem Monitoring Elektrokardiogram Portable

[![Rilis terbaru](https://img.shields.io/github/v/release/ysftr411/I-ECG-UNNES-2026?label=rilis)](https://github.com/ysftr411/I-ECG-UNNES-2026/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://python.org)
[![Platform](https://img.shields.io/badge/Perangkat-ESP32-green.svg)](https://espressif.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## Deskripsi

Proyek Capstone S1 Teknik Elektro Universitas Negeri Semarang (UNNES) yang mengembangkan **sistem monitoring elektrokardiogram (EKG) portabel** berbasis **ESP32 + AD8232 + ADS1115** dengan aplikasi desktop Python.

Alur sistem:

```
Akuisisi (ESP32) / impor dataset → validasi data → prapemrosesan (denoising)
→ deteksi puncak R (Pan-Tompkins) → interval R-R → analisis HRV
→ Rule-Based XAI (skor, flag, narasi) → dashboard → ekspor Excel
```

**Tim Capstone:**
- **Yusuf Toro** (2305100074) — Pan-Tompkins, analisis HRV, Rule-Based XAI
- **Tya Rizsfa Dhemika** (2305100086) — Prapemrosesan & denoising sinyal EKG

Dokumentasi pengguna: **https://iecg-docs.vercel.app**

---

## Unduh & Instal (Windows)

1. Unduh installer versi terbaru: **[I-ECG-Setup.exe](https://github.com/ysftr411/I-ECG-UNNES-2026/releases/latest/download/I-ECG-Setup.exe)**
   (semua versi ada di halaman [Releases](https://github.com/ysftr411/I-ECG-UNNES-2026/releases)).
2. Jalankan installer. Jika muncul peringatan *Windows protected your PC*, pilih **More info → Run anyway** (installer belum ditandatangani secara digital).
3. Colokkan perangkat I-ECG ke port USB. Jika port COM tidak muncul, pasang driver USB-to-Serial (CP210x atau CH340, sesuai chip pada board ESP32).
4. Buka **I-ECG** dari Start Menu atau ikon desktop.

Untuk memperbarui, cukup unduh dan jalankan installer versi terbaru; versi lama akan ditimpa otomatis.

---

## Fitur Utama

- Monitoring EKG real-time 360 Hz dari ESP32 melalui serial USB
- Mode playback dataset (CSV/Excel), termasuk rekaman MIT-BIH, dengan slider posisi
- Prapemrosesan 4 tahap: Notch, Bandpass, Moving Average, Wavelet db4
- Deteksi puncak R Pan-Tompkins dengan ambang adaptif SPKI/NPKI, search-back, dan penolakan gelombang T
- Analisis HRV domain waktu: HR, Mean R-R, SDNN, RMSSD, pNN50, Indeks Regularitas
- Jendela analisis ganda: 60 s (estimasi awal) dan 300 s (analisis utama)
- Rule-Based XAI: skor kesesuaian, flag klinis dengan sumber acuan, dan narasi penjelasan
- Dua dashboard: *Real-Time & XAI* dan *Tahapan Filter*
- Ekspor hasil ke Excel

---

## Perangkat Keras

| Komponen | Spesifikasi |
|----------|-------------|
| ESP32 DevKit | Dual-core 240 MHz, serial USB 115200 baud |
| AD8232 | Front-end EKG, CMRR > 80 dB |
| ADS1115 | ADC 16-bit, I²C (alamat 0x48) |
| Elektroda | 3 sadapan di dada (RA, LA, RL) |

Wiring lengkap: [docs/hardware_wiring.md](docs/hardware_wiring.md). Firmware: [src/esp32_firmware/ecg_esp32/ecg_esp32.ino](src/esp32_firmware/ecg_esp32/ecg_esp32.ino).

---

## Struktur Repositori

```
src/
  ecg_app.py              Aplikasi utama (GUI Tkinter + seluruh modul algoritma)
  evaluasi_mitbih.py      Evaluasi deteksi puncak R terhadap anotasi MIT-BIH (Se, PPV, F1)
  uji_mitbih.py           Jendela pengujian MIT-BIH (tabel, grafik, letak kesalahan)
  esp32_firmware/         Firmware ESP32 (Arduino)
  download_mitbih.py      Unduh MIT-BIH dari PhysioNet
  convert_mitbih.py       Konversi MIT-BIH ke CSV
data/                     Dataset MIT-BIH (format asli & CSV)
docs/                     Penjelasan algoritma, HRV, XAI, dan wiring
installer/                Skrip build installer Windows (PyInstaller + Inno Setup)
.github/workflows/        Build & rilis installer otomatis
```

---

## Menjalankan dari Kode Sumber

```bash
git clone https://github.com/ysftr411/I-ECG-UNNES-2026.git
cd I-ECG-UNNES-2026

python -m venv venv
venv\Scripts\activate         # Windows
source venv/bin/activate      # Mac/Linux

pip install -r requirements.txt
python src/ecg_app.py
```

### Evaluasi pada MIT-BIH

**Dengan tampilan grafik:** klik dua kali `Uji_MITBIH.bat` (Windows) atau jalankan `python src/uji_mitbih.py`, lalu tekan **Uji Semua**. Jendela ini memuat seluruh rekaman, menampilkan Se, PPV, dan F1, serta menunjukkan letak setiap deteksi yang salah atau terlewat pada sinyalnya. Hasil dapat diekspor ke Excel dan PNG/PDF.

**Lewat terminal:**

```bash
python src/evaluasi_mitbih.py                              # ambang adaptif & tetap, 48 rekaman
python src/evaluasi_mitbih.py --mode adaptif --jendela 300
python src/evaluasi_mitbih.py --faktor 0.05 0.10 0.15 0.20  # sensitivitas ambang tetap
```

Folder data default: `data/MITBIH_CSV` (`rekaman/<no>.csv` dan `anotasi/<no>_anotasi.csv`). Hasil disimpan ke `hasil_evaluasi_mitbih.xlsx`.

---

## Merilis Versi Baru

Installer dibangun otomatis oleh GitHub Actions ([release.yml](.github/workflows/release.yml)) di runner Windows.

1. Perbarui kode lalu push ke `main`.
2. Buat tag versi baru, misalnya:
   ```bash
   git tag v1.1.0
   git push origin v1.1.0
   ```
   atau buka tab **Actions → Rilis installer Windows → Run workflow** dan isi nomor versi.
3. Setelah selesai, `I-ECG-Setup.exe` muncul di halaman Releases dan tautan unduhan terbaru otomatis menunjuk ke versi itu.

Untuk membangun secara lokal di Windows: `pip install -r requirements.txt -r requirements-build.txt`, lalu `pyinstaller installer/iecg.spec --noconfirm` dan kompilasi `installer/iecg.iss` dengan Inno Setup 6.

---

## Lisensi

[MIT](LICENSE) © 2026 Yusuf Toro
