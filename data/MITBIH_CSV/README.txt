KONVERSI MIT-BIH ARRHYTHMIA DATABASE -> CSV (48 rekaman)
- rekaman/<no>.csv : Waktu_s, ECG_mV  (FS = 360 Hz, 650.000 sampel = 30 menit 6,1 detik)
    Kolom ECG_mV = sinyal pertama pada header (MLII; untuk rekaman 102, 104, 114 = V5).
    Satuan mV = (nilai ADC - 1024) / 200 (sesuai header .hea).
- anotasi/<no>_anotasi.csv : Sampel, Waktu_s, Simbol, Keterangan_Aux (anotasi dokter: N, V, A, L, R, dst.)
- ringkasan_rekaman.csv : ringkasan per rekaman + catatan klinis.
Saat Import Dataset di I-ECG: pilih file rekaman/<no>.csv, isi FS = 360.
Lead kedua (V1/V2/V4/V5) tidak disertakan.
