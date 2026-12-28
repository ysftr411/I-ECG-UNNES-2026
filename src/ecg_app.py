# ================================================================
# I-ECG v5 | Toro (Pan-Tompkins termodifikasi, HRV, XAI, GUI) + Tya (prapemrosesan)
# Perubahan v5: ambang adaptif SPKI/NPKI + search-back (PT_THR_MODE='adaptif'); ambang tetap v4 jadi
#   pembanding (PT_THR_MODE='tetap'); kemiringan pembeda gelombang T diukur pada sinyal turunan;
#   N_Beats = jumlah puncak R terdeteksi pada jendela.
# Perubahan v4: profil atlet dihapus; REFERENCES diganti sumber yang dapat dipertanggungjawabkan;
# faktor ambang Pan-Tompkins menjadi parameter (PT_THR_FACTOR); pemeriksa laju sampling efektif.
# ================================================================
import numpy as np
import scipy.signal as signal
import pywt
import serial
import serial.tools.list_ports
import matplotlib
matplotlib.use('TkAgg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.gridspec import GridSpec
import tkinter as tk
from tkinter import font as tkfont
from PIL import Image, ImageDraw, ImageTk
from tkinter import messagebox, ttk, filedialog, simpledialog
import pandas as pd
import time
import threading
from collections import deque
import os
import warnings
warnings.filterwarnings('ignore')

# ================================================================
# KONFIGURASI & TEMA
# ================================================================
# --- Parameter akuisisi sinyal EKG (berlaku untuk seluruh sistem: Tya & Toro) ---
FS               = 360     # Frekuensi sampling (Hz). Menentukan resolusi waktu semua tahap
                            # pemfilteran (Tya) dan deteksi puncak R (Toro). Nilai 360 Hz
                            # memenuhi kriteria Nyquist untuk komponen EKG 0,5-40 Hz.
PT_THR_MODE      = 'adaptif'  # [v5] 'adaptif' = ambang SPKI/NPKI + search-back (Pan & Tompkins, 1985), metode utama.
                              #      'tetap'   = ambang tetap berbasis persentil (versi v4), pembanding analisis sensitivitas.
PT_THR_FACTOR    = 0.10    # [mode 'tetap'] ambang = PT_THR_FACTOR x persentil ke-PT_THR_PERCENTILE sinyal MWI.
PT_THR_PERCENTILE = 99.5   # [mode 'tetap'] nilai 0,10 dipakai sejak v4; nilai akhir ditetapkan lewat analisis sensitivitas.
PT_INIT_SEC      = 2.0     # [v5] durasi awal sinyal MWI untuk estimasi awal SPKI dan NPKI (detik)
PT_SEARCHBACK_K  = 1.66    # [v5] search-back bila selang antar-QRS > 1,66 x rerata 8 interval R-R terakhir
PT_TWAVE_REJECT  = True    # [v4b] Penolakan gelombang T (Pan & Tompkins, 1985): jarak < 360 ms dan kemiringan < 0,5x puncak sebelumnya
FS_TOLERANCE     = 0.05    # Toleransi selisih laju sampling efektif terhadap FS sebelum HRV dianggap tidak valid
DISPLAY_WIN_SEC  = 6       # Panjang jendela tampilan grafik real-time (detik)
FAST_HRV_WIN_SEC      = 60    # Jendela ultra-short-term: pemantauan awal (detik ke-0 sampai <300)
STANDARD_HRV_WIN_SEC  = 300   # Jendela short-term 5 menit: analisis HRV utama (Task Force ESC/NASPE 1996)
FAST_HRV_RECALC_SEC   = 2.0   # Interval pembaruan estimasi cepat (setiap 2 detik)
STANDARD_HRV_RECALC_SEC = 5.0 # Interval pembaruan analisis utama (setiap 5 detik)
BUFFER_SIZE      = FS * (STANDARD_HRV_WIN_SEC + 10)   # Cukup untuk jendela 300 detik + sedikit cadangan
WINDOW_DISP      = FS * DISPLAY_WIN_SEC
BAUD_RATE        = 115200  # Baud rate komunikasi serial dengan ESP32
RT_INTERVAL_MS   = 250     # Interval pembaruan tampilan real-time (ms). 250 ms = 4 fps, cukup mulus & ringan.

PLAYBACK_DISP_WIN_SEC = 15
WINDOW_DISP_PLAYBACK  = FS * PLAYBACK_DISP_WIN_SEC

# --- Palet warna UI (tidak berkaitan dengan algoritma, murni tampilan) ---
# [UI v5] Tema diselaraskan dengan website dokumentasi I-ECG (navy #0B1F3A, aksen #1D4ED8,
#         latar #F4F7FB). Hanya warna/huruf/jarak yang berubah; posisi widget sama dengan v5.
BG_MAIN     = '#F4F7FB'   # latar aplikasi (sama dengan website)
BG_PLOT     = '#FFFFFF'
BG_RIGHT    = '#FFFFFF'
HEADER_BG   = '#0B1F3A'   # navy website
HEADER_BG2  = '#13294B'   # navy sedikit lebih terang (pil durasi, tombol header)
LINE_RAW    = '#94A3B8'   # T0 raw: abu-abu slate
LINE_NOTCH  = '#F59E0B'   # T1 notch: amber
LINE_BP     = '#8B5CF6'   # T2 bandpass: ungu
LINE_MA     = '#0D9488'   # T3 moving average: teal
LINE_CLN    = '#1D4ED8'   # T4 wavelet / sinyal bersih: biru aksen website
LINE_HR     = '#EA580C'
LINE_RR     = '#3B82F6'
R_COLOR     = '#DC2626'
BTN_ACCENT  = '#1D4ED8'   # aksen website
BTN_HOVER   = '#1E40AF'
TEXT_DARK   = '#0F172A'
TEXT_MUTED  = '#64748B'
GRID_CLR    = '#E8EDF4'
BORDER_CLR  = '#DCE3EE'
SURFACE_ALT = '#F8FAFC'   # isi kotak teks panel kanan
ACCENT_SOFT = '#EFF6FF'   # kotak nilai metrik
BTN_SECOND  = '#E8EEF7'   # tombol sekunder
BTN_OFF     = '#94A3B8'   # tombol nonaktif
OK_CLR      = '#15803D'
BAD_CLR     = '#B91C1C'
WARN_CLR    = '#B45309'
OBS_CLR     = '#C2410C'

# Huruf: dipilih otomatis saat aplikasi dibuka (lihat _pilih_font). Website memakai
# Plus Jakarta Sans/Inter; bila tidak terpasang di Windows, dipakai Segoe UI.
UI_FONT     = 'Segoe UI'
FONT_PREF   = ['Plus Jakarta Sans', 'Inter', 'Segoe UI', 'Helvetica', 'Arial']

def _pilih_font(root):
    global UI_FONT
    try:
        from tkinter import font as tkfont
        fams = set(tkfont.families(root))
        for f in FONT_PREF:
            if f in fams:
                UI_FONT = f; break
    except Exception:
        pass
    plt.rcParams['font.family'] = [UI_FONT, 'DejaVu Sans']
    plt.rcParams['axes.titleweight'] = 'bold'

def normalisasi(v): return v / 100.0
# ^ Mengubah nilai mentah dari ESP32 (dikirim dalam skala x100 agar presisi desimal
#   tidak hilang saat dikirim sebagai teks lewat serial) kembali ke satuan mV.

# --- Basis referensi klinis yang dipakai sebagai dasar ambang batas (threshold) pada
#     modul Analyzer (Toro) untuk sistem pakar berbasis aturan / rule-based XAI.
#     Setiap flag klinis pada Analyzer.analyze() menunjuk ke salah satu kunci di sini,
#     sehingga narasi yang dihasilkan sistem selalu bisa ditelusuri sumber literaturnya. ---
REFERENCES = {
    'nsr':                'Hall & Hall (2021): denyut jantung dewasa saat istirahat 60-100 bpm; di bawah 60 bradikardia, di atas 100 takikardia.',
    'hrv_taskforce':      'Task Force ESC/NASPE (1996). Heart rate variability: standards of measurement. Circulation 93(5):1043-1065.',
    'hrv_norms':          'Shaffer & Ginsberg (2017). An overview of heart rate variability metrics and norms. Front Public Health 5:258.',
    'sdnn_operasional':   'Ambang operasional penelitian ini (SDNN > 40 ms baik, < 20 ms sangat rendah); bukan standar klinis, perlu validasi populasi.',
    'rmssd_operasional':  'Ambang operasional penelitian ini (RMSSD > 30 ms); rentang acuan HRV pada Shaffer & Ginsberg (2017).',
    'reg_operasional':    'Definisi operasional penelitian ini: Reg = 100 - CV (%); ambang 85% dan 75%; bukan kriteria diagnostik aritmia.',
}

class ESP32Reader:
    """
    Menangani komunikasi serial dengan ESP32 (pembacaan sinyal EKG mentah dari modul
    AD8232 melalui ADC ADS1115). Kelas ini murni akuisisi data (I/O), belum melakukan
    pemfilteran (Tya) maupun deteksi puncak R (Toro) — data yang keluar dari sini masih 'raw'.

    Format yang diharapkan dari ESP32: SATU ANGKA per baris (mV x 100), laju 360 Hz.
    """
    def __init__(self, port=None):
        self.port      = port or self._detect()
        self.ser       = None
        self.connected = False
        self.buffer    = deque(maxlen=BUFFER_SIZE)        # buffer sirkular untuk tampilan real-time
        self.full_record = []                     # menyimpan seluruh riwayat data untuk diekspor
        self.running   = False
        self.start_t   = 0
        self.lead_off  = False   # [FIX-L] True bila ESP32 mengirim 0 (elektroda lepas)
        self.n_rx      = 0       # [v4] jumlah angka valid yang diterima (termasuk 0), untuk laju efektif
        self.t_first   = None    # [v4] waktu jam PC saat angka pertama diterima
        self.t_last    = None    # [v4] waktu jam PC saat angka terakhir diterima

    def _detect(self):
        # Mencoba menebak port COM ESP32 secara otomatis berdasarkan deskripsi chip USB-to-serial
        # yang umum dipakai board ESP32 (CP210x, CH340/341, FTDI, dsb).
        kw = ['CP210','CH340','CH341','UART','USB','SILICON','FTDI']
        ports = serial.tools.list_ports.comports()
        for p in ports:
            if any(k in p.description.upper() for k in kw):
                return p.device
        return ports[0].device if ports else None

    def connect(self):
        # Membuka koneksi serial ke ESP32 pada BAUD_RATE yang telah ditentukan.
        try:
            self.ser = serial.Serial(self.port, BAUD_RATE, timeout=1)
            time.sleep(2)   # jeda 2 detik: menunggu ESP32 selesai boot/reset
            self.ser.reset_input_buffer()   # buang sisa data boot/teks lama
            self.connected = True; return True
        except Exception:
            return False

    def read_loop(self):
        # Loop pembacaan serial yang berjalan pada thread terpisah (lihat method start()),
        # agar UI (Tkinter) tidak freeze menunggu data masuk.
        #
        # Perbaikan: pembacaan dilakukan per-blok (read) dengan timeout, bukan polling
        # in_waiting tanpa jeda. Dengan cara ini thread tidur saat belum ada data, sehingga
        # tidak menghabiskan CPU / berebut GIL dengan GUI (penyebab lag sebelumnya).
        self.running = True
        self.start_t = time.time()
        leftover = b''
        while self.running:
            try:
                n = self.ser.in_waiting
                chunk = self.ser.read(n if n else 1)   # blok sampai ada >=1 byte (maks timeout 1 dtk)
                if not chunk:
                    continue
                leftover += chunk
                *lines, leftover = leftover.split(b'\n')
                if len(leftover) > 1024:               # pengaman: tidak ada newline terlalu lama
                    leftover = b''
                for ln in lines:
                    try:
                        v = normalisasi(float(ln.decode('ascii', errors='ignore').strip()))
                    except ValueError:
                        continue   # baris rusak/teks non-angka -> dilewati
                    if not np.isfinite(v):
                        continue
                    # [v4] Hitung laju sampling efektif dari jam PC. Waktu analisis tetap memakai
                    # nomor sampel/FS, sehingga laju efektif yang menyimpang dari FS membuat
                    # HR/HRV salah; selisih itu harus terdeteksi (lihat eff_fs()).
                    _now = time.time()
                    if self.t_first is None: self.t_first = _now
                    self.t_last = _now; self.n_rx += 1
                    # [FIX-L] Firmware (USE_LEADOFF=1) mengirim 0 saat elektroda lepas. Nilai 0 mV
                    # mustahil untuk keluaran AD8232 (berpusat ±1,5 V), jadi tidak dimasukkan
                    # ke buffer agar sinyal sampah tidak dianalisis.
                    if v == 0.0:
                        self.lead_off = True
                        continue
                    self.lead_off = False
                    self.buffer.append(v)
                    if len(self.full_record) < 2000000:   # batas pengaman memori
                        # Waktu dihitung dari nomor sampel / FS (bukan time.time()), karena
                        # pembacaan serial datang bergelombang sehingga jam PC tidak seragam.
                        self.full_record.append({
                            'Waktu_s': round(len(self.full_record)/FS, 4),
                            'Raw_mV':  round(v, 4)
                        })
            except Exception:
                time.sleep(0.01)

    def eff_fs(self):
        # [v4] Laju sampling efektif (Hz) = jumlah angka diterima / selang waktu jam PC.
        # None bila data belum cukup (kurang dari 5 detik).
        if self.t_first is None or self.t_last is None or self.n_rx < 2: return None
        dt = self.t_last - self.t_first
        return (self.n_rx - 1)/dt if dt >= 5.0 else None

    def start(self): threading.Thread(target=self.read_loop, daemon=True).start()
    def stop(self):
        self.running = False
        try:
            if self.ser: self.ser.close()
        except Exception:
            pass
    def get_data(self):
        # Offset DC keluaran AD8232 (±1,5 V) dibuang dengan median agar sinyal berpusat di
        # nol, seperti pada dataset. Tidak memengaruhi isi EKG karena bandpass juga membuangnya.
        arr = np.array(list(self.buffer))
        return arr - np.median(arr) if len(arr) else arr


class DatasetReader:
    """
    Pembaca alternatif selain ESP32: memuat sinyal EKG dari berkas CSV (mis. dataset
    Kaggle/PhysioNet) atau Excel (hasil ekspor sistem ini sendiri), untuk mode 'playback'.
    Berguna untuk menguji algoritma Pan-Tompkins & HRV Toro secara offline/berulang
    tanpa perlu perangkat keras ESP32 terhubung.
    """
    def __init__(self, filepath):
        self.filepath = filepath
        self.fs_hint  = None

        ext = os.path.splitext(filepath)[1].lower()
        if ext in ('.xlsx', '.xls'):
            sig, fs_detected = self._load_from_excel(filepath)
            self.fs_hint = fs_detected
        else:
            sig = self._load_from_csv(filepath)

        sig = np.asarray(sig, dtype=float)
        # [v4b] Sampel bernilai tepat 0 pada sinyal yang mediannya jauh dari 0 (mis. offset DC AD8232)
        # adalah kegagalan pembacaan, bukan data EKG; diganti interpolasi linear agar tidak membuat lonjakan.
        zero = (sig == 0); self.n_zero_fixed = 0
        if len(sig) > 10 and zero.mean() > 0.001 and abs(np.median(sig)) > 1.0:
            idx = np.arange(len(sig)); sig = np.interp(idx, idx[~zero], sig[~zero]); self.n_zero_fixed = int(zero.sum())
        mx = np.max(np.abs(sig)) if len(sig) else 0
        if mx > 20: sig = sig / (mx / 2.0)   # normalisasi kasar bila skala amplitudo dataset jauh berbeda
        self.full_record = sig

    def _load_from_csv(self, filepath):
        # Menebak kolom sinyal EKG dari header CSV; jika tidak ketemu kata kunci,
        # fallback ke kolom paling kanan.
        df = pd.read_csv(filepath)
        cols = list(df.columns)
        target_col = cols[-1]
        for c in cols:
            if isinstance(c, str) and any(k in c.lower()
               for k in ['ecg','sig','val','mv','raw','sample']):
                target_col = c; break
        sig = df[target_col].dropna().values.astype(float)
        return sig

    def _load_from_excel(self, filepath):
        # Mirip _load_from_csv, tetapi juga mencoba mendeteksi frekuensi sampling asli
        # dataset dari kolom waktu (jika ada), agar dapat di-resample ke FS sistem (360 Hz).
        try:
            xls = pd.ExcelFile(filepath)
        except Exception:
            raise ValueError('File Excel tidak dapat dibuka / formatnya tidak dikenali.')

        sheet_name = None
        for s in xls.sheet_names:
            sl = s.lower()
            if 'raw' in sl or 'sinyal' in sl:
                sheet_name = s; break
        if sheet_name is None:
            sheet_name = xls.sheet_names[0]

        df = pd.read_excel(xls, sheet_name=sheet_name)
        if df.empty:
            raise ValueError(f"Sheet '{sheet_name}' pada file Excel ini kosong.")
        cols = list(df.columns)

        val_col = None
        for c in cols:
            if isinstance(c, str) and any(k in c.lower()
               for k in ['raw_mv','ecg','sig','val','mv','raw','sample']):
                val_col = c; break
        if val_col is None:
            val_col = cols[-1]
        sig = df[val_col].dropna().values.astype(float)

        # Estimasi frekuensi sampling asli = 1 / median(selisih antar-waktu)
        fs_detected = None
        time_col = None
        for c in cols:
            if isinstance(c, str) and ('waktu' in c.lower() or 'time' in c.lower()):
                time_col = c; break
        if time_col is not None:
            t = df[time_col].dropna().values.astype(float)
            if len(t) > 1:
                dt = np.diff(t)
                dt = dt[dt > 0]
                if len(dt):
                    fs_est = (len(t)-1)/(t[-1]-t[0])   # [v4b] laju rata-rata (tahan data serial bergelombang)
                    if fs_est > 1:
                        fs_detected = int(round(fs_est))
                        # [FIX-1] Waktu_s hasil ekspor dibulatkan 4 desimal sehingga FS terbaca
                        # 357 Hz (bukan 360). Selisih <2% dari FS sistem dianggap sama dengan FS.
                        if abs(fs_detected - FS) / FS < 0.02:
                            fs_detected = FS

        return sig, fs_detected


# ================================================================
# BAGIAN TYA RIZSFA DHEMIKA — Pemfilteran Sinyal EKG (Digital Signal Processing)
# Fokus: menghilangkan derau/noise agar sinyal EKG bersih sebelum diproses lebih
# lanjut oleh algoritma Pan-Tompkins (Toro). Tahapan mengikuti pipeline berjenjang:
#   Raw -> Notch 50 Hz -> Bandpass Butterworth -> Moving Average -> Wavelet DWT
# ================================================================
class Denoiser:
    def __init__(self):
        nyq = FS/2.0   # frekuensi Nyquist = setengah frekuensi sampling
        # --- Filter Notch 50 Hz: membuang gangguan jala-jala listrik (Power Line
        #     Interference/PLI) yang umum di Indonesia (frekuensi PLN 50 Hz). Q=30
        #     menentukan seberapa sempit rentang frekuensi yang ditolak (semakin besar
        #     Q, semakin sempit dan presisi notch-nya). ---
        self.bn, self.an = signal.iirnotch(50.0, Q=30, fs=FS)
        # --- Filter Bandpass Butterworth orde 4, rentang 0,5-40 Hz: mengisolasi pita
        #     frekuensi yang relevan secara diagnostik pada sinyal EKG, sekaligus
        #     membuang baseline drift frekuensi sangat rendah (<0,5 Hz) dan derau
        #     frekuensi tinggi (>40 Hz, mis. EMG otot). ---
        self.bb, self.ab = signal.butter(4, [0.5/nyq, 40.0/nyq], btype='band')

    def _get_metrics(self, raw, clean):
        # Menghitung metrik kualitas sinyal untuk membandingkan sinyal sebelum (raw)
        # dan sesudah (clean) tiap tahap filter:
        #   - SNR (Signal-to-Noise Ratio, dB): makin tinggi = makin bersih
        #   - MSE (Mean Squared Error): makin kecil = makin mirip sinyal aslinya (tanpa distorsi)
        #   - PRD (Percentage Root-mean-square Difference, %): makin kecil = makin sedikit distorsi
        if len(raw) != len(clean) or len(raw) == 0: return 0.0, 0.0, 0.0
        diff  = raw - clean
        sum_c2, sum_d2, sum_r2 = np.sum(clean**2), np.sum(diff**2), np.sum(raw**2)
        snr = 10*np.log10(sum_c2/sum_d2) if sum_d2 > 1e-10 else 100.0
        mse = np.mean(diff**2)
        prd = np.sqrt(sum_d2/sum_r2)*100 if sum_r2 > 1e-10 else 0.0
        return round(float(snr),2), round(float(mse),5), round(float(prd),2)

    def process(self, ecg):
        # Pipeline utama pemfilteran Tya. Mengembalikan sinyal pada setiap tahap
        # (stages) beserta metrik kualitasnya (metrics), sehingga bisa dibandingkan
        # satu sama lain di Dashboard 'Tahapan Filter'.
        stages  = {'raw': ecg}
        metrics = {}
        if len(ecg) < 50:
            # Sinyal terlalu pendek untuk difilter secara stabil (filtfilt butuh
            # panjang data minimum) -> lewati proses, kembalikan sinyal asli saja.
            for k in ['notch','bandpass','ma','wavelet']: stages[k] = ecg
            return stages, metrics

        # --- Tahap 1 (T1): Notch Filter 50 Hz. filtfilt = filter maju-mundur (zero-phase),
        #     sehingga tidak menggeser posisi puncak gelombang EKG (penting agar deteksi
        #     puncak R oleh Toro tetap akurat). ---
        s_notch = signal.filtfilt(self.bn, self.an, ecg)
        stages['notch'] = s_notch

        # --- Tahap 2 (T2): Bandpass Butterworth 0,5-40 Hz, diterapkan pada hasil notch. ---
        s_bp = signal.filtfilt(self.bb, self.ab, s_notch)
        stages['bandpass'] = s_bp

        # --- Tahap 3 (T3): Moving Average untuk menghilangkan baseline wander (naik-turun
        #     garis dasar akibat napas/gerakan pasien). Caranya: hitung tren garis dasar
        #     dengan rata-rata bergerak berjendela lebar (0,2*FS sampel, dibuat ganjil
        #     dengan '|1'), lalu kurangkan dari sinyal bandpass agar tren lambat tersebut hilang. ---
        w  = max(1, int(0.2*FS)|1)
        bl = np.convolve(s_bp, np.ones(w)/w, mode='same')   # estimasi baseline (tren lambat)
        s_ma = s_bp - bl                                     # sinyal - baseline = sinyal tanpa drift
        stages['ma'] = s_ma

        # --- Tahap 4 (T4): Discrete Wavelet Transform (DWT) Daubechies-4 (db4), level 4,
        #     untuk denoising halus tambahan menggunakan soft-thresholding universal
        #     (metode Donoho): estimasi level noise dari koefisien detail terhalus (co[-1]),
        #     lalu semua koefisien detail di-threshold agar komponen noise kecil dibuang
        #     tanpa merusak bentuk gelombang EKG. ---
        s_wave = s_ma
        if len(s_ma) >= 16:
            try:
                co = pywt.wavedec(s_ma, 'db4', level=4)                 # dekomposisi wavelet
                sg = np.median(np.abs(co[-1]))/0.6745                   # estimasi std noise (MAD-based)
                th = sg*np.sqrt(2*np.log(max(len(s_ma),1)))             # ambang universal Donoho
                ct = [co[0]] + [pywt.threshold(c, th, 'soft') for c in co[1:]]  # soft-threshold tiap level detail
                s_wave = pywt.waverec(ct, 'db4')[:len(ecg)]             # rekonstruksi sinyal bersih
            except: pass   # jika dekomposisi gagal (sinyal terlalu pendek/tidak stabil), pakai s_ma apa adanya
        stages['wavelet'] = s_wave

        # Menghitung metrik kualitas (SNR/MSE/PRD) untuk tiap tahap terhadap sinyal asli,
        # sehingga efektivitas masing-masing filter bisa dibandingkan secara kuantitatif.
        metrics['notch']    = self._get_metrics(ecg, s_notch)
        metrics['bandpass'] = self._get_metrics(ecg, s_bp)
        metrics['ma']       = self._get_metrics(ecg, s_ma)
        metrics['wavelet']  = self._get_metrics(ecg, s_wave)
        return stages, metrics


# ================================================================
# BAGIAN YUSUF TORO — Deteksi Puncak R (Algoritma Pan-Tompkins) & Analisis HRV/XAI
# Input kelas ini adalah sinyal yang SUDAH bersih (keluaran Denoiser milik Tya, biasanya
# stages['wavelet']). Fokus Toro: menemukan lokasi puncak R secara akurat, lalu
# menurunkan fitur HRV dan klasifikasi kondisi jantung berbasis aturan (rule-based XAI).
# ================================================================
class PanTompkins:
    def __init__(self, mode=None):
        # Periode refrakter minimum antar-detak jantung (dalam sampel), digunakan agar
        # algoritma tidak mendeteksi dua puncak R pada satu kompleks QRS yang sama.
        # 0,2*FS = 200 milidetik, mendekati periode refrakter fisiologis jantung.
        self.ref  = int(0.2*FS)
        self.mode = mode or PT_THR_MODE   # 'adaptif' (utama) atau 'tetap' (pembanding)

    def detect(self, ecg):
        # Pan-Tompkins (lima tahap): (1) turunan -> (2) pengkuadratan -> (3) integrasi jendela
        # bergerak (MWI) -> (4) ambang + pembeda gelombang T (+ search-back pada mode 'adaptif')
        # -> (5) koreksi posisi puncak R pada sinyal EKG bersih.
        # Band-pass 5-15 Hz asli tidak dipakai karena digantikan prapemrosesan (Tya).
        if len(ecg) < FS: return np.array([], dtype=int)   # data kurang dari 1 detik

        # --- Tahap 1: Filter turunan, kernel [1, 2, 0, -2, -1] x (1/8)*FS (Persamaan 2.5).
        #     mode='same' = keluaran berpusat sehingga tidak ada keterlambatan 2 sampel. ---
        b    = np.array([1,2,0,-2,-1])*(1/8)*FS
        diff = np.convolve(ecg, b, mode='same')

        # --- Tahap 2 & 3: Pengkuadratan (2.6) lalu MWI 0,15*FS = 54 sampel (2.7-2.8). ---
        nw   = int(0.15*FS)
        intg = np.convolve(diff**2, np.ones(nw)/nw, mode='same')

        # --- Tahap 4: pemilihan kandidat QRS pada sinyal MWI ---
        if self.mode == 'tetap':
            cand = self._ambang_tetap(intg, diff)
        else:
            cand = self._ambang_adaptif(intg, diff)

        # --- Tahap 5: Koreksi posisi puncak R (2.10-2.11). MWI menggeser & melebarkan puncak,
        #     sehingga posisi dicari ulang pada sinyal EKG bersih: nilai absolut terbesar
        #     dalam jendela ±0,05*FS = ±18 sampel. ---
        wk = int(0.05*FS)
        out = [np.argmax(np.abs(ecg[max(0,pk-wk):min(len(ecg),pk+wk)]))+max(0,pk-wk)
               for pk in cand]
        out = sorted(set(out))
        # Dua kandidat yang setelah koreksi jatuh < periode refrakter digabung (ambil yang pertama).
        keep = []
        for p in out:
            if not keep or p - keep[-1] >= self.ref: keep.append(p)
        return np.array(keep, dtype=int)

    def _slope(self, diff, p):
        # Kemiringan maksimum = nilai absolut terbesar sinyal turunan pada 75 ms sebelum kandidat
        # sampai kandidat. Dipakai pembeda gelombang T (Pan & Tompkins, 1985).
        wsl = int(0.075*FS)
        seg = diff[max(0, p-wsl):p+1]
        return float(np.max(np.abs(seg))) if len(seg) else 0.0

    def _ambang_tetap(self, intg, diff):
        # [Pembanding, versi v4] Ambang tetap = PT_THR_FACTOR x persentil ke-PT_THR_PERCENTILE MWI,
        # jarak minimum = periode refrakter, lalu penolakan gelombang T.
        thr  = np.percentile(intg, PT_THR_PERCENTILE)*PT_THR_FACTOR
        pks,_ = signal.find_peaks(intg, distance=self.ref, height=thr)
        if not PT_TWAVE_REJECT: return list(pks)
        lim = int(0.36*FS); keep, last_sl = [], 0.0
        for pk in pks:
            sl = self._slope(diff, pk)
            if keep and (pk - keep[-1]) < lim and sl < 0.5*last_sl:
                continue
            keep.append(pk); last_sl = sl
        return keep

    def _ambang_adaptif(self, intg, diff):
        # [v5, metode utama] Ambang adaptif Pan & Tompkins (1985) pada sinyal MWI:
        #   T1 = NPKI + 0,25 (SPKI - NPKI)   (Persamaan 2.9);   T2 = 0,5 T1
        #   puncak sinyal : SPKI <- 0,125 P + 0,875 SPKI
        #   puncak derau  : NPKI <- 0,125 P + 0,875 NPKI
        #   search-back   : SPKI <- 0,25 P + 0,75 SPKI  (puncak dipulihkan dengan ambang T2)
        # Estimasi awal dari PT_INIT_SEC detik pertama: SPKI = 0,25 x maks, NPKI = 0,5 x rerata.
        n0   = min(len(intg), int(PT_INIT_SEC*FS))
        spki = 0.25*float(np.max(intg[:n0]))
        npki = 0.50*float(np.mean(intg[:n0]))
        # Semua puncak lokal MWI dengan jarak >= periode refrakter adalah kandidat (sinyal atau derau).
        pks,_ = signal.find_peaks(intg, distance=self.ref)
        lim_t = int(0.36*FS)
        qrs, qrs_slope = [], []          # QRS yang diterima dan kemiringannya
        noise = []                       # puncak derau (indeks) sejak QRS terakhir, untuk search-back
        rr_hist = []                     # 8 interval R-R terakhir (sampel)

        def terima(pk, sl):
            if qrs: rr_hist.append(pk - qrs[-1]); del rr_hist[:-8]
            qrs.append(pk); qrs_slope.append(sl); noise.clear()

        for pk in pks:
            h  = float(intg[pk])
            t1 = npki + 0.25*(spki - npki); t2 = 0.5*t1

            # --- Search-back: selang sejak QRS terakhir melampaui 1,66 x rerata R-R ---
            if qrs and len(rr_hist) >= 1 and (pk - qrs[-1]) > PT_SEARCHBACK_K*np.mean(rr_hist):
                calon = [p for p in noise if p - qrs[-1] >= self.ref and intg[p] > t2]
                if calon:
                    pb = max(calon, key=lambda p: intg[p])
                    spki = 0.25*float(intg[pb]) + 0.75*spki
                    terima(pb, self._slope(diff, pb))
                    t1 = npki + 0.25*(spki - npki); t2 = 0.5*t1

            if h > t1 and (not qrs or pk - qrs[-1] >= self.ref):
                sl = self._slope(diff, pk)
                # --- Pembeda gelombang T: < 360 ms dari QRS sebelumnya dan kemiringan < 0,5x ---
                if PT_TWAVE_REJECT and qrs and (pk - qrs[-1]) < lim_t and sl < 0.5*qrs_slope[-1]:
                    npki = 0.125*h + 0.875*npki
                    noise.append(pk)
                    continue
                spki = 0.125*h + 0.875*spki
                terima(pk, sl)
            else:
                npki = 0.125*h + 0.875*npki
                noise.append(pk)
        return qrs


class Analyzer:
    """
    Menurunkan fitur HRV (Heart Rate Variability) dari deretan puncak R hasil
    PanTompkins.detect(), lalu menjalankan sistem pakar berbasis aturan (rule-based
    expert system / rule-based XAI): setiap keputusan klasifikasi dibandingkan langsung
    terhadap ambang klinis yang bersumber literatur (lihat dict REFERENCES), sehingga
    seluruh proses dapat ditelusuri (explainable), bukan model black-box.
    """
    def analyze(self, ecg, peaks, profile='umum', window_sec_actual=None):
        if len(peaks) < 4: return None, None   # minimal 4 puncak R agar statistik HRV bermakna

        # --- Interval R-R (dalam milidetik) dari selisih antar-indeks puncak R berurutan,
        #     dikonversi dari satuan sampel ke waktu (dibagi FS) lalu ke milidetik (*1000). ---
        rr_all = np.diff(peaks)/FS*1000
        # Menyaring interval yang secara fisiologis tidak masuk akal (mis. akibat deteksi
        # puncak R yang meleset), yaitu di luar rentang 300-1800 ms (setara ~33-200 bpm).
        ok_rr  = (rr_all>300)&(rr_all<1800)
        rr     = rr_all[ok_rr]
        if len(rr) < 3: return None, None

        # --- Fitur dasar: rata-rata interval R-R dan Heart Rate (HR = 60000/mean RR ms->bpm) ---
        mr   = np.mean(rr); hr = 60000/mr

        # --- SDNN (Standard Deviation of NN Intervals): variabilitas keseluruhan interval R-R. ---
        sdnn = np.std(rr)

        # [FIX-3] Selisih hanya dihitung antar-interval yang BERURUTAN dan sama-sama valid.
        # (np.diff(rr) pada array yang sudah disaring menghasilkan selisih lintas interval
        # yang dibuang, sehingga RMSSD/pNN50 tercemar.)
        df = np.diff(rr_all)[ok_rr[1:] & ok_rr[:-1]]
        # --- RMSSD (Root Mean Square of Successive Differences): mencerminkan variabilitas
        #     jangka pendek / aktivitas parasimpatis. ---
        rmss = np.sqrt(np.mean(df**2)) if len(df) else 0
        # --- pNN50: persentase pasangan interval R-R berurutan yang berbeda >50 ms. ---
        pnn  = (np.sum(np.abs(df)>50)/len(df)*100) if len(df) else 0
        # --- Regularitas irama (didefinisikan dalam penelitian ini, berbasis prinsip
        #     koefisien variasi SDNN/mean RR): 100% berarti irama sangat konsisten,
        #     dibatasi (di-clip) maksimum 100 agar tidak menghasilkan nilai negatif. ---
        reg  = round(100 - min(sdnn/mr*100 if mr else 0, 100), 1)

        f = {
            'HR':       round(hr,1),
            'Mean_RR':  round(mr,1),
            'SDNN':     round(sdnn,2),
            'RMSSD':    round(rmss,2),
            'pNN50':    round(pnn,1),
            'Reg':      reg,
            'N_Beats':  len(peaks),   # [v5] jumlah puncak R terdeteksi pada jendela
            'Window_Sec': window_sec_actual,
        }

        # ============================================================
        # SISTEM PAKAR BERBASIS ATURAN (RULE-BASED XAI)
        # Setiap fitur dibandingkan terhadap ambang klinis; skor kumulatif menentukan
        # label lima tingkat (lihat Tabel 2.4 proposal), sedangkan flag klinis bersifat
        # kondisional independen (langsung memicu label 'PERINGATAN AWAL'
        # meski skor kumulatif tinggi), agar kondisi berbahaya tidak "tertutupi" rata-rata.
        # ============================================================

        # Penelitian ini membatasi profil pengguna pada masyarakat umum (HR normal 60-100 bpm).
        hr_low = 60
        skor = 0; maks = 4
        if hr_low <= hr <= 100: skor += 1   # HR dalam rentang normal
        if sdnn > 40:           skor += 1   # variabilitas keseluruhan baik
        if rmss > 30:           skor += 1   # variabilitas jangka pendek/parasimpatis baik
        if reg  > 85:           skor += 1   # irama sangat teratur
        pct = (skor/maks)*100               # skor kesesuaian keseluruhan, dalam persen

        # --- Flag klinis: kondisi tegas yang langsung disertai rujukan literaturnya
        #     (mengambil dari dict REFERENCES), sehingga narasi XAI selalu bisa ditelusuri. ---
        flags = []
        if hr > 100:
            flags.append(f"⚠ TAKIKARDI — HR={hr:.1f} bpm (>100). Ref: {REFERENCES['nsr']}")
        if hr < hr_low:
            flags.append(f"⚠ BRADIKARDI — HR={hr:.1f} bpm (<{hr_low}). Ref: {REFERENCES['nsr']}")
        if sdnn < 20:
            flags.append(f"⚠ HRV SANGAT RENDAH — SDNN={sdnn:.1f} ms (<20). Ref: {REFERENCES['sdnn_operasional']}")
        if reg < 75:
            flags.append(f"⚠ IRAMA TIDAK TERATUR — Reg={reg:.1f}% (<75%). Ref: {REFERENCES['reg_operasional']}")

        # --- Penentuan label akhir: flag klinis diprioritaskan; bila belum 300 detik
        #     label diberi status 'ESTIMASI AWAL' agar tidak mengklaim keadaan 'sehat'
        #     dari data yang belum mencukupi rekomendasi Task Force ESC/NASPE 1996. ---
        win    = window_sec_actual or 0   # durasi jendela aktif (detik)
        n_beat = f['N_Beats']
        if flags:
            label = 'PERINGATAN AWAL — BUTUH EVALUASI DOKTER'
        elif win < STANDARD_HRV_WIN_SEC:
            label = 'ESTIMASI AWAL — LANJUTKAN REKAMAN HINGGA 5 MENIT'
        elif pct >= 75:
            label = 'PARAMETER DALAM RENTANG OPERASIONAL SISTEM'
        elif pct >= 50:
            label = 'BATAS NORMAL — OBSERVASI DISARANKAN'
        else:
            label = 'EVALUASI KESEHATAN DISARANKAN'

        # --- Validitas statistik jendela waktu: 3 tingkat sesuai durasi rekaman ---
        if win < FAST_HRV_WIN_SEC:
            validity = (
                f"⚠ Data hanya {win:.0f} detik ({n_beat} detak). "
                f"Belum cukup untuk analisis HRV ultra-short-term."
            )
        elif win < STANDARD_HRV_WIN_SEC:
            validity = (
                f"⚠ Estimasi ultra-short-term HRV dari {win:.0f} detik "
                f"({n_beat} detak). Hasil digunakan untuk pemantauan awal "
                f"dan belum digunakan sebagai interpretasi HRV standar. "
                f"Analisis utama aktif setelah rekaman mencapai "
                f"{STANDARD_HRV_WIN_SEC} detik."
            )
        else:
            validity = (
                f"✓ Analisis short-term HRV menggunakan jendela "
                f"{win:.0f} detik ({n_beat} detak). "
                f"Durasi memenuhi jendela standar 5 menit untuk evaluasi "
                f"HRV domain waktu."
            )

        # --- Narasi XAI terstruktur [FIX-N]. Metrik (bagian 1), validitas statistik, dan rincian
        #     flag sudah punya kotak sendiri di panel kanan, sehingga TIDAK diulang di sini.
        #     Narasi hanya memuat: 2) Temuan Klinis (kriteria mana yang memengaruhi skor) dan
        #     3) Kesimpulan & Saran (mengapa label akhir demikian). ---
        kriteria = [
            (hr_low <= hr <= 100, f"Denyut jantung {hr:.1f} bpm (acuan {hr_low}–100 bpm)"),
            (sdnn > 40,           f"SDNN {sdnn:.1f} ms (acuan > 40 ms)"),
            (rmss > 30,           f"RMSSD {rmss:.1f} ms (acuan > 30 ms)"),
            (reg  > 85,           f"Regularitas {reg:.1f}% (acuan > 85%)"),
        ]
        blok = [('h', '2. TEMUAN KLINIS\n'),
                ('n', f"Kriteria terpenuhi: {skor} dari {maks} (skor {pct:.0f}%)\n")]
        for ok_k, txt_k in kriteria:
            blok.append(('ok' if ok_k else 'bad', ('  ✔ ' if ok_k else '  ✘ ') + txt_k + '\n'))
        if flags:
            blok.append(('bad', f"Flag klinis: {len(flags)} terdeteksi — rincian dan sumber acuan "
                                f"pada kotak 'Flag Klinis'.\n"))
        else:
            blok.append(('n', 'Flag klinis: tidak ada.\n'))

        blok.append(('h', '\n3. KESIMPULAN & SARAN\n'))
        blok.append(('b', f"{label}\n"))
        # Alasan label. Kasus skor tinggi + flag dijelaskan eksplisit agar tidak tampak kontradiktif.
        if flags and pct >= 75:
            alasan = ("Skor tinggi menunjukkan sebagian besar kriteria rata-rata terpenuhi, tetapi "
                      "flag klinis menilai kondisi tegas yang berdiri sendiri. Flag diprioritaskan "
                      "agar kondisi yang perlu diperiksa tidak tertutupi nilai rata-rata, sehingga "
                      "label akhir berupa peringatan.")
        elif flags:
            alasan = "Skor kesesuaian rendah dan flag klinis terdeteksi; keduanya mengarah pada hasil yang sama."
        elif win < STANDARD_HRV_WIN_SEC:
            alasan = (f"Tidak ada flag klinis, tetapi durasi rekaman ({win:.0f} dtk) belum mencapai "
                      f"{STANDARD_HRV_WIN_SEC} dtk sehingga hasil berstatus estimasi.")
        elif pct >= 75:
            alasan = "Tidak ada flag klinis dan skor ≥ 75%: parameter berada dalam rentang operasional sistem."
        else:
            alasan = "Tidak ada flag klinis, tetapi skor di bawah 75% karena kriteria bertanda ✘ pada bagian 2."
        blok.append(('n', alasan + '\n'))

        if flags:
            saran = ("Ulangi perekaman dalam kondisi istirahat dengan elektroda terpasang baik. "
                     "Bila hasil sama, konsultasikan ke tenaga medis.")
        elif win < STANDARD_HRV_WIN_SEC:
            saran = f"Lanjutkan perekaman hingga {STANDARD_HRV_WIN_SEC} dtk (5 menit)."
        elif pct < 75:
            saran = "Ulangi perekaman dalam kondisi istirahat; konsultasikan ke tenaga medis bila hasil berulang."
        else:
            saran = "Tidak ada tindakan khusus dari sistem."
        blok.append(('n', 'Saran: ' + saran + '\n'))
        blok.append(('i', 'Hasil ini skrining awal, bukan diagnosis klinis dan bukan pengganti pemeriksaan dokter.'))
        naratif = ''.join(t for _, t in blok)   # versi teks polos (untuk ekspor Excel)

        info = {
            'label':    label,
            'pct':      pct,
            'flags':    flags,
            'naratif':  naratif,
            'blok':     blok,
            'validity': validity,
            'rr_ms':    rr,
        }
        return f, info


# ================================================================
# APLIKASI GUI (Tkinter + Matplotlib) — menghubungkan modul akuisisi (ESP32Reader/
# DatasetReader), pemfilteran (Denoiser milik Tya), dan deteksi/analisis (PanTompkins
# & Analyzer milik Toro) ke dalam satu dashboard interaktif dengan 2 tab:
#   Tab 1 'Dashboard Real-Time & XAI'      -> menonjolkan hasil kerja Toro
#   Tab 2 'Dashboard Tahapan Filter'       -> menonjolkan hasil kerja Tya
# ================================================================
# ================================================================
# WIDGET TAMPILAN (sudut membulat) — murni tampilan, tidak berkaitan dengan algoritma.
# Bentuk digambar dengan Pillow 4x lebih besar lalu diperkecil agar tepinya halus,
# karena Tkinter tidak menyediakan sudut membulat.
# ================================================================
_CACHE_GAMBAR = {}

def _kotak_bulat(w, h, r, isi, latar, garis=None, atas_saja=False):
    """Gambar persegi panjang bersudut bulat (PhotoImage). atas_saja=True: hanya sudut atas."""
    kunci = (w, h, r, isi, latar, garis, atas_saja)
    if kunci not in _CACHE_GAMBAR:
        k  = 4
        im = Image.new('RGB', (w*k, h*k), latar)
        ImageDraw.Draw(im).rounded_rectangle(
            (0, 0, w*k-1, h*k-1), r*k, fill=isi, outline=garis, width=k if garis else 0,
            corners=(True, True, not atas_saja, not atas_saja))
        _CACHE_GAMBAR[kunci] = ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS))
    return _CACHE_GAMBAR[kunci]

def _gambar_centang(aktif, warna, latar, bulat=False, n=16):
    """Kotak centang (atau tombol radio bila bulat=True) untuk toggle grafik dan profil."""
    kunci = ('centang', aktif, warna, latar, bulat, n)
    if kunci not in _CACHE_GAMBAR:
        k  = 4; m = n*k
        im = Image.new('RGB', (m + 6*k, m), latar)     # 6 px di kanan = jarak ke teks
        d  = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, m-1, m-1), m//2 if bulat else 4*k,
                            fill=warna if aktif else 'white',
                            outline=warna if aktif else '#94A3B8', width=int(1.5*k))
        if aktif and bulat:
            d.ellipse((m*0.32, m*0.32, m*0.68, m*0.68), fill='white')
        elif aktif:
            d.line([(m*0.25, m*0.52), (m*0.43, m*0.70), (m*0.76, m*0.32)],
                   fill='white', width=2*k, joint='curve')
        _CACHE_GAMBAR[kunci] = ImageTk.PhotoImage(im.resize((n+6, n), Image.LANCZOS))
    return _CACHE_GAMBAR[kunci]


class TombolBulat(tk.Canvas):
    """Tombol bersudut bulat. Pemakaian config(text=, bg=, state=) sama seperti tk.Button."""
    def __init__(self, parent, text, command, font, bg, fg='white', hover=None,
                 lebar=None, padx=16, pady=8, r=8, state='normal'):
        super().__init__(parent, bg=parent['bg'], highlightthickness=0, bd=0, takefocus=1)
        self._teks, self._cmd, self._font = text, command, tkfont.Font(font=font)
        self._isi, self._fg, self._hover  = bg, fg, hover
        self._lebar, self._padx, self._r  = lebar, padx, r
        self._tinggi = self._font.metrics('linespace') + 2*pady
        self._state, self._di_atas = state, False
        self.bind('<Enter>',           lambda e: self._sorot(True))
        self.bind('<Leave>',           lambda e: self._sorot(False))
        self.bind('<ButtonRelease-1>', self._klik)
        self.bind('<space>',           lambda e: self.invoke())
        self.bind('<Return>',          lambda e: self.invoke())
        self.bind('<FocusIn>',         lambda e: self._gambar())
        self.bind('<FocusOut>',        lambda e: self._gambar())
        self._gambar()

    def _gambar(self):
        w = max(self._lebar or 0, self._font.measure(self._teks) + 2*self._padx)
        h = self._tinggi
        aktif = self._state != 'disabled'
        isi   = self._hover if (self._di_atas and aktif and self._hover) else self._isi
        fokus = '#93C5FD' if self.focus_get() is self and aktif else None
        super().configure(width=w, height=h, cursor='hand2' if aktif else 'arrow')
        self.delete('all')
        self.create_image(0, 0, anchor='nw',
                          image=_kotak_bulat(w, h, self._r, isi, self['bg'], fokus))
        self.create_text(w//2, h//2, text=self._teks, font=self._font,
                         fill=self._fg if aktif else '#F1F5F9')

    def _sorot(self, di_atas):
        self._di_atas = di_atas; self._gambar()

    def _klik(self, e):
        if 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height(): self.invoke()

    def invoke(self):
        if self._state != 'disabled': self._cmd()

    def config(self, text=None, bg=None, state=None):
        if text  is not None: self._teks  = text
        if bg    is not None:
            self._isi   = bg
            self._hover = {BTN_ACCENT: BTN_HOVER, R_COLOR: BAD_CLR, BTN_OFF: TEXT_MUTED}.get(bg, self._hover)
        if state is not None: self._state = state
        self._gambar()


class SliderPlayback(tk.Canvas):
    """
    Slider posisi playback: lintasan tipis, bagian yang sudah dilewati berwarna aksen, pegangan bulat.
    Klik di lintasan = lompat ke posisi itu; tombol panah kiri/kanan = geser 1 detik.
    """
    TINGGI = 26; R_PEGANG = 9

    def __init__(self, parent, command):
        super().__init__(parent, height=self.TINGGI, width=300, bg=parent['bg'],
                         highlightthickness=0, bd=0, cursor='hand2', takefocus=1)
        self._cmd, self._min, self._maks, self._nilai = command, 0, 100, 0
        self._job = None; self._foto = None
        self.bind('<Configure>', lambda e: self._gambar())
        self.bind('<Button-1>',  self._geser)
        self.bind('<B1-Motion>', self._geser)
        self.bind('<Left>',      lambda e: self._ubah(self._nilai - FS))
        self.bind('<Right>',     lambda e: self._ubah(self._nilai + FS))

    def config(self, from_=None, to=None):
        if from_ is not None: self._min  = from_
        if to    is not None: self._maks = to
        self.set(self._nilai)

    def get(self): return self._nilai

    def set(self, nilai):
        self._nilai = int(min(max(nilai, self._min), self._maks))
        self._gambar()

    def _geser(self, e):
        self.focus_set()
        ruang = max(1, self.winfo_width() - 2*self.R_PEGANG)
        self._ubah(self._min + (e.x - self.R_PEGANG)/ruang*(self._maks - self._min))

    def _ubah(self, nilai):
        self.set(nilai)
        # Perintah dijalankan saat antrean event kosong, sehingga geseran cepat tidak menumpuk
        if self._job is None: self._job = self.after_idle(self._jalankan)

    def _jalankan(self):
        self._job = None; self._cmd(self._nilai)

    def _gambar(self):
        w, h, k, r = self.winfo_width(), self.TINGGI, 4, self.R_PEGANG
        if w < 4*r: return
        rentang = self._maks - self._min
        x  = r + (w - 2*r)*((self._nilai - self._min)/rentang if rentang > 0 else 0)
        im = Image.new('RGB', (w*k, h*k), self['bg'])
        d  = ImageDraw.Draw(im); yc = h*k/2
        d.rounded_rectangle((r*k, yc-3*k, (w-r)*k, yc+3*k), 3*k, fill='#D6DEEA')
        d.rounded_rectangle((r*k, yc-3*k, max(x, r+6)*k, yc+3*k), 3*k, fill=BTN_ACCENT)
        d.ellipse(((x-r)*k, yc-r*k, (x+r)*k-1, yc+r*k-1), fill='white', outline=BTN_ACCENT, width=3*k)
        self._foto = ImageTk.PhotoImage(im.resize((w, h), Image.BILINEAR))
        self.delete('all')
        self.create_image(0, 0, anchor='nw', image=self._foto)


def _maksimalkan(root):
    """Buka jendela dalam ukuran penuh (Windows: 'zoomed'; Linux: atribut -zoomed)."""
    try: root.state('zoomed')
    except tk.TclError:
        try: root.attributes('-zoomed', True)
        except tk.TclError: pass


class ECGApp:
    def __init__(self, root):
        self.root = root
        self.root.title('Intelligent ECG System (I-ECG) | UNNES 2026')
        self.root.configure(bg=BG_MAIN)
        _pilih_font(self.root)   # [UI v5] pilih huruf terbaik yang tersedia
        _maksimalkan(self.root)

        # Instansiasi modul inti: satu Denoiser (Tya), satu PanTompkins & satu Analyzer (Toro)
        self.denoiser = Denoiser()
        self.pt       = PanTompkins()
        self.analyzer = Analyzer()

        self.source      = None     # sumber data aktif: ESP32Reader atau array dataset
        self.mode        = 'esp32'  # 'esp32' (real-time) atau 'playback' (dataset)
        self.running     = False
        self.anim        = None     # (tidak dipakai lagi; diganti timer root.after)
        self._rt_job     = None     # id timer root.after untuk loop real-time
        self.t_start     = 0
        self.export_hrv  = []
        self.export_mtrx = []
        self.dataset_sig = None
        self.current_playback_idx = 0

        self.hr_history       = deque(maxlen=120)   # riwayat HR untuk grafik tren
        self.t_history        = deque(maxlen=120)
        self.last_fast_hrv_calc_t   = 0
        self.last_std_hrv_calc_t    = 0
        self.cached_fast_feats      = None   # fitur HRV jendela 60 dtk (ultra-short-term)
        self.cached_fast_info       = None
        self.cached_std_feats       = None   # fitur HRV jendela 300 dtk (standard short-term)
        self.cached_std_info        = None
        self.active_hrv_mode        = 'belum_cukup'  # 'belum_cukup' | 'ultra_short' | 'standard'

        self.user_profile = tk.StringVar(value='umum')   # profil pasien: memengaruhi ambang HR (Analyzer)
        self.show_ax1     = tk.BooleanVar(value=True)
        self.show_ax2     = tk.BooleanVar(value=True)
        self.show_ax3     = tk.BooleanVar(value=True)
        self.show_rpeak_tab1 = tk.BooleanVar(value=True)
        self.t_vars       = [tk.BooleanVar(value=True) for _ in range(5)]  # toggle 5 tahap filter Tya

        self._panel_visible_tab = {0: True, 1: True}

        self._tab2_zoom_idx = None
        self._axes_tab2_stage_map = {}

        # Inisialisasi atribut grafik agar aman diakses sebelum _rebuild_* pertama selesai
        self.ax1 = self.ax2 = self.ax3 = None
        self.ln_clean = self.ln_hr = self.sc_r = None
        self.axes_tab2 = []; self.lines_tab2 = []; self._active_t = []; self.sc_r2 = None

        self._build_ui()
        self._rebuild_tab1()
        self._rebuild_tab2()

    def _build_ui(self):
        # Membangun seluruh elemen antarmuka: toolbar atas, dua tab grafik (Matplotlib
        # ditanam dalam Tkinter via FigureCanvasTkAgg), panel kanan (Toro/Tya, saling
        # bertukar sesuai tab aktif), serta baris tombol kontrol & playback di bawah.
        # [UI v5] Susunan & urutan pack SAMA dengan v5; yang diubah hanya warna, huruf, jarak.
        root = self.root

        tbar = tk.Frame(root, bg=HEADER_BG, height=52)
        tbar.pack(fill='x', side='top')
        tbar.pack_propagate(False)
        tk.Label(tbar, text='  I-ECG', font=(UI_FONT,15,'bold'),
                 bg=HEADER_BG, fg='white').pack(side='left', pady=8)
        tk.Label(tbar,
                 text=' INTELLIGENT ECG SYSTEM  ·  UNNES 2026',
                 font=(UI_FONT,10,'bold'), bg=HEADER_BG, fg='#93C5FD').pack(side='left', pady=8)

        self.btn_toggle_panel = TombolBulat(
            tbar, '◀ Sembunyikan Panel', self._toggle_panel_kanan,
            font=(UI_FONT,9,'bold'), bg=HEADER_BG2, fg='#E2E8F0', hover='#1E3A66',
            padx=14, pady=7)
        self.btn_toggle_panel.pack(side='right', padx=12)

        # Penghitung durasi perekaman (detik berlalu sejak tombol Mulai ditekan)
        self.lbl_elapsed = tk.Label(
            tbar, text='⏱ Durasi: 00:00 (0 dtk)',
            font=(UI_FONT,10,'bold'), bg=HEADER_BG, fg='#4ADE80', bd=0, compound='center')
        _f = tkfont.Font(font=(UI_FONT,10,'bold'))
        self.lbl_elapsed.config(image=_kotak_bulat(
            _f.measure('⏱ Durasi: 000:00 (00000 dtk)') + 20, _f.metrics('linespace') + 13, 8,
            HEADER_BG2, HEADER_BG))
        self.lbl_elapsed.pack(side='right', padx=4)

        # Garis aksen tipis di bawah header (identitas visual website)
        tk.Frame(root, bg=BTN_ACCENT, height=3).pack(fill='x', side='top')

        self._body_frame = tk.Frame(root, bg=BG_MAIN)
        # (di-pack paling akhir di _build_ui, agar tombol bawah tidak terpotong di layar laptop kecil)

        self._left_frame = tk.Frame(self._body_frame, bg=BG_MAIN)
        self._left_frame.pack(side='left', fill='both', expand=True)

        style = ttk.Style()
        style.theme_use('default')
        style.configure('TNotebook', background=BG_MAIN, borderwidth=0, tabmargins=[0,0,0,0])
        # Tab bersudut atas bulat: latar tab diganti gambar yang direntangkan (border=10)
        tab_img = lambda isi: _kotak_bulat(40, 30, 9, isi, BG_MAIN, atas_saja=True)
        style.element_create('IECG.tab', 'image', tab_img('#E2E8F0'),
                             ('selected', tab_img(BTN_ACCENT)), ('active', tab_img('#CBD5E1')),
                             border=10, padding=0, sticky='nswe')
        style.layout('TNotebook.Tab', [('IECG.tab', {'sticky':'nswe', 'children':
                     [('Notebook.padding', {'sticky':'nswe', 'children':
                     [('Notebook.label', {'sticky':''})]})]})])
        style.configure('TNotebook.Tab', padding=[18,8],
                        font=(UI_FONT,10,'bold'), background=BG_MAIN, foreground='#334155',
                        borderwidth=0)
        style.map('TNotebook.Tab',
                  background=[('selected', BTN_ACCENT), ('active', '#CBD5E1')],
                  foreground=[('selected','white')],
                  expand=[('selected', [0,0,0,0])])
        # Scrollbar tipis tanpa tombol panah
        style.layout('IECG.Vertical.TScrollbar', [('Vertical.Scrollbar.trough', {'sticky':'ns',
                     'children': [('Vertical.Scrollbar.thumb', {'expand':'1', 'sticky':'nswe'})]})])
        style.configure('IECG.Vertical.TScrollbar', background='#CBD5E1',
                        troughcolor=SURFACE_ALT, borderwidth=0, relief='flat', arrowsize=9, width=9)
        style.map('IECG.Vertical.TScrollbar', background=[('active', BTN_OFF)])

        self.notebook = ttk.Notebook(self._left_frame)
        self.notebook.pack(fill='both', expand=True)
        self.notebook.bind('<<NotebookTabChanged>>', self._on_tab_changed)

        self.tab1 = tk.Frame(self.notebook, bg=BG_PLOT,      # Tab 1: fokus Toro (real-time & XAI)
                             highlightthickness=1, highlightbackground=BORDER_CLR, highlightcolor=BORDER_CLR)
        self.tab2 = tk.Frame(self.notebook, bg=BG_PLOT,      # Tab 2: fokus Tya (tahapan filter)
                             highlightthickness=1, highlightbackground=BORDER_CLR, highlightcolor=BORDER_CLR)
        self.notebook.add(self.tab1, text='  Dashboard (Real-Time & XAI)  ')
        self.notebook.add(self.tab2, text='  Dashboard (Tahapan Filter)  ')

        self.fig1 = plt.figure(figsize=(11,7.5), facecolor=BG_PLOT)
        self.canvas1 = FigureCanvasTkAgg(self.fig1, master=self.tab1)
        self.canvas1.get_tk_widget().configure(bg=BG_PLOT, highlightthickness=0)
        self.canvas1.get_tk_widget().pack(fill='both', expand=True)

        self.fig2 = plt.figure(figsize=(11,7.5), facecolor=BG_PLOT)
        self.canvas2 = FigureCanvasTkAgg(self.fig2, master=self.tab2)
        self.canvas2.get_tk_widget().configure(bg=BG_PLOT, highlightthickness=0)
        self.canvas2.get_tk_widget().pack(fill='both', expand=True)
        self.fig2.canvas.mpl_connect('button_press_event', self._on_tab2_click)
        # Jarak antar-grafik dihitung ulang saat ukuran jendela berubah
        self.fig1.canvas.mpl_connect('resize_event', lambda e: self._atur_jarak(
            self.fig1, len(self.fig1.axes), 0.45, 70))
        self.fig2.canvas.mpl_connect('resize_event', lambda e: self._atur_jarak(
            self.fig2, len(self.fig2.axes), 0.55, 46))

        self.right_outer = tk.Frame(self._body_frame, bg=BG_RIGHT, width=460,
                                    highlightthickness=1, highlightbackground=BORDER_CLR, highlightcolor=BORDER_CLR)
        self.right_outer.pack(side='right', fill='y', padx=(12,0), before=self._left_frame)
        self.right_outer.pack_propagate(False)

        self.lbl_right_title = tk.Label(
            self.right_outer,
            text='XAI: KLASIFIKASI & METRIK HRV',
            font=(UI_FONT,12,'bold'),
            bg=HEADER_BG, fg='white', padx=8, pady=11)
        self.lbl_right_title.pack(fill='x')

        self.canvas_r   = tk.Canvas(self.right_outer, bg=BG_RIGHT, highlightthickness=0)
        scrollbar_r     = ttk.Scrollbar(self.right_outer, orient='vertical', command=self.canvas_r.yview,
                                        style='IECG.Vertical.TScrollbar')
        self.canvas_r.configure(yscrollcommand=scrollbar_r.set)
        self.canvas_r.pack(side='left', fill='both', expand=True)
        scrollbar_r.pack(side='right', fill='y')

        def _on_mw(event):
            self.canvas_r.yview_scroll(int(-1*(event.delta/120)), 'units')
        self.canvas_r.bind('<Enter>', lambda e: self.canvas_r.bind_all('<MouseWheel>', _on_mw))
        self.canvas_r.bind('<Leave>', lambda e: self.canvas_r.unbind_all('<MouseWheel>'))

        # Dua frame panel kanan disiapkan sekaligus di awal (Toro & Tya), lalu hanya
        # salah satu yang ditampilkan (di-swap) tergantung tab mana yang aktif.
        self.rf_toro = tk.Frame(self.canvas_r, bg=BG_RIGHT)
        self.rf_tya  = tk.Frame(self.canvas_r, bg=BG_RIGHT)
        self._make_right_toro()
        self._make_right_tya()

        self._rw = self.canvas_r.create_window((0,0), window=self.rf_toro, anchor='nw', width=446)

        def _cfg(e): self.canvas_r.configure(scrollregion=self.canvas_r.bbox('all'))
        self.rf_toro.bind('<Configure>', _cfg)
        self.rf_tya .bind('<Configure>', _cfg)

        BAR_BG = '#FFFFFF'
        bottom = tk.Frame(root, bg=BAR_BG, pady=8,
                          highlightthickness=1, highlightbackground=BORDER_CLR, highlightcolor=BORDER_CLR)
        bottom.pack(fill='x', side='bottom')

        row1 = tk.Frame(bottom, bg=BAR_BG)
        row1.pack(fill='x', padx=10)

        self.btn_start = self._big_btn(row1, '▶ Mulai Real-Time', self.cmd_start)
        self.btn_stop  = self._big_btn(row1, '■ Hentikan',        self.cmd_stop, state='disabled')
        self.btn_stop.config(bg=BTN_OFF)
        self.btn_clear = self._big_btn(row1, '↺ Bersihkan',       self.cmd_clear)
        tk.Frame(row1, width=8, bg=BAR_BG).pack(side='left')
        self._small_btn(row1, 'Ekspor Excel',             self.cmd_export)
        self._small_btn(row1, 'Hubungkan ESP32',          self.cmd_esp32)
        self._small_btn(row1, 'Import Dataset CSV (Kaggle)', self.cmd_import_csv)

        def _grup(parent, judul):
            # Kelompok pilihan: judul kecil di atas, isi di bawahnya
            f = tk.Frame(parent, bg=BAR_BG)
            tk.Label(f, text=judul, font=(UI_FONT,8,'bold'), bg=BAR_BG,
                     fg=TEXT_MUTED).pack(anchor='w')
            isi = tk.Frame(f, bg=BAR_BG); isi.pack(anchor='w')
            return f, isi

        pf, pf_isi = _grup(row1, 'Profil Pasien (Acuan XAI)')
        pf.pack(side='right', padx=(10,4))
        tk.Radiobutton(pf_isi, text='Orang Biasa/Umum', variable=self.user_profile,
                       value='umum', font=(UI_FONT,9), fg=TEXT_DARK,
                       **self._gaya_centang(BAR_BG, BTN_ACCENT, bulat=True)).pack(side='left')

        row2 = tk.Frame(bottom, bg=BAR_BG)
        row2.pack(fill='x', padx=14, pady=(4,0))

        def _cb(parent, text, var, cmd, fg=TEXT_DARK, bold=False):
            tk.Checkbutton(parent, text=text, variable=var, fg=fg, activeforeground=fg,
                           font=(UI_FONT,9,'bold') if bold else (UI_FONT,9), command=cmd,
                           **self._gaya_centang(BAR_BG, fg if bold else BTN_ACCENT)
                           ).pack(side='left', padx=(0,16), pady=1)

        self.f_tog1, isi1 = _grup(row2, 'Toggle Grafik')
        _cb(isi1, 'Puncak R (△)', self.show_rpeak_tab1, self._on_toggle_tab1,
            fg=R_COLOR, bold=True)
        for txt, var in [('Sinyal EKG', self.show_ax1),
                         ('Distribusi R-R', self.show_ax2),
                         ('Tren HR (BPM)', self.show_ax3)]:
            _cb(isi1, txt, var, self._on_toggle_tab1)

        self.f_tog2, isi2 = _grup(row2, 'Toggle Tahapan Filter')
        for i, txt in enumerate(['T0: Raw','T1: Notch','T2: Bandpass','T3: Mov.Avg','T4: Wavelet']):
            _cb(isi2, txt, self.t_vars[i], self._on_toggle_tab2)

        # Slider playback diletakkan tepat di bawah grafik (di atas baris tombol), supaya
        # dekat dengan grafik yang digerakkannya. Lihat _tampilkan_slider().
        self._row_tombol = row1
        self.f_play = tk.Frame(bottom, bg=BAR_BG)
        tk.Label(self.f_play, text='PLAYBACK (Dataset CSV)',
                 font=(UI_FONT,9,'bold'), bg=BAR_BG, fg=HEADER_BG).pack(side='left', padx=(4,8))
        self.lbl_play_pos = tk.Label(self.f_play, text='0.0 s',
                                     font=(UI_FONT,10,'bold'),
                                     bg=BAR_BG, fg=BTN_ACCENT, width=8)
        self.lbl_play_pos.pack(side='left')
        self.slider_play = SliderPlayback(self.f_play, self._on_playback_scroll)
        self.slider_play.pack(side='left', padx=6, fill='x', expand=True)
        self.lbl_play_end = tk.Label(self.f_play, text='— s',
                                     font=(UI_FONT,9),
                                     bg=BAR_BG, fg=TEXT_MUTED, width=8)
        self.lbl_play_end.pack(side='left', padx=(0,4))

        statusbar = tk.Frame(root, bg='#E8EEF7')
        statusbar.pack(fill='x', side='bottom')

        self.lbl_status = tk.Label(statusbar,
                                   text='Status: Sistem Siap  |  Pilih Profil → [▶ Mulai Real-Time]',
                                   font=(UI_FONT,9), bg='#E8EEF7', fg='#334155',
                                   anchor='w', padx=12, pady=4)
        self.lbl_status.pack(fill='x', side='left', expand=True)

        self.btn_show_playback = TombolBulat(
            statusbar, '▶ Tampilkan Playback', self._toggle_playback_visibility,
            font=(UI_FONT,8,'bold'), bg=BTN_OFF, padx=12, pady=4, r=6, state='disabled')
        self.btn_show_playback.pack(side='right', padx=12, pady=3)

        self._body_frame.pack(fill='both', expand=True, padx=12, pady=(10,0))
        self._on_tab_changed(None)

    def _gaya_centang(self, latar, warna, bulat=False):
        # Opsi bersama Checkbutton/Radiobutton: indikator bawaan diganti gambar modern.
        return dict(image=_gambar_centang(False, warna, latar, bulat),
                    selectimage=_gambar_centang(True, warna, latar, bulat),
                    compound='left', indicatoron=False, bg=latar, activebackground=latar,
                    selectcolor=latar, relief='flat', offrelief='flat', overrelief='flat',
                    bd=0, highlightthickness=0, cursor='hand2')

    def _tampilkan_slider(self):
        self.f_play.pack(fill='x', padx=10, pady=(0,4), before=self._row_tombol)

    def _toggle_panel_kanan(self):
        # Menyembunyikan/menampilkan panel kanan agar grafik bisa diperlebar saat presentasi.
        sel = self.notebook.index(self.notebook.select())
        self._panel_visible_tab[sel] = not self._panel_visible_tab[sel]
        self._apply_panel_visibility(sel)

    def _apply_panel_visibility(self, sel):
        visible = self._panel_visible_tab[sel]
        if visible:
            self.right_outer.pack(side='right', fill='y', padx=(12,0), before=self._left_frame)
        else:
            self.right_outer.pack_forget()
        self.btn_toggle_panel.config(
            text='◀ Sembunyikan Panel' if visible else '▶ Tampilkan Panel')

    def _on_tab_changed(self, _event):
        # Saat berpindah tab, panel kanan ikut ditukar: tab 1 (Real-Time & XAI) menampilkan
        # panel milik Toro (rf_toro), tab 2 (Tahapan Filter) menampilkan panel milik Tya (rf_tya).
        sel = self.notebook.index(self.notebook.select())
        if sel == 0:
            self.lbl_right_title.config(text='XAI: KLASIFIKASI & METRIK HRV')
            self.canvas_r.itemconfig(self._rw, window=self.rf_toro)
            self.f_tog1.pack(side='left', fill='y', padx=(0,10))
            self.f_tog2.pack_forget()
        else:
            self.lbl_right_title.config(text='TEORI & TAHAPAN PEMFILTERAN')
            self.canvas_r.itemconfig(self._rw, window=self.rf_tya)
            self.f_tog2.pack(side='left', fill='y', padx=(0,10))
            self.f_tog1.pack_forget()
        self._apply_panel_visibility(sel)
        self.canvas_r.update_idletasks()
        self.canvas_r.configure(scrollregion=self.canvas_r.bbox('all'))
        # Tab yang baru dibuka langsung digambar ulang (karena tab tersembunyi tidak digambar
        # selama real-time demi mengurangi beban CPU).
        self._redraw_current_frame()

    def _on_toggle_tab1(self):
        self._rebuild_tab1(); self._redraw_current_frame()

    def _on_toggle_tab2(self):
        self._rebuild_tab2(); self._redraw_current_frame()

    def _redraw_current_frame(self):
        # Menggambar ulang frame terakhir (tanpa menunggu data baru) setiap kali
        # pengaturan toggle grafik diubah, agar tampilan langsung menyesuaikan.
        if self.mode == 'playback' and self.dataset_sig is not None:
            self._render_playback_frame(self.current_playback_idx)
        elif self.source is not None:
            raw_full = self.source.get_data()
            if len(raw_full) >= FS*2:
                disp = raw_full[-min(WINDOW_DISP, len(raw_full)):]
                hrv_raw, hrv_win_sec, hrv_mode = self._select_hrv_window(raw_full)
                self._process_and_draw(
                    disp=disp,
                    hrv_raw=hrv_raw,
                    is_realtime=(self.mode != 'playback'),
                    skip_hrv=False,
                    hrv_win_sec=hrv_win_sec,
                    hrv_mode=hrv_mode
                )

    def _rebuild_tab1(self):
        # Membangun ulang layout grafik Tab 1 (sinyal EKG bersih + puncak R, distribusi
        # R-R, tren HR) sesuai kombinasi toggle yang aktif saat ini.
        self.fig1.clf()
        self.ax1 = self.ax2 = self.ax3 = None
        self.ln_clean = self.ln_hr = self.sc_r = None
        self._hr_hint = None
        active = [self.show_ax1.get(), self.show_ax2.get(), self.show_ax3.get()]
        n = sum(active)
        if n == 0: self.canvas1.draw(); return

        ratios = []
        if active[0]: ratios.append(3)
        if active[1]: ratios.append(1)
        if active[2]: ratios.append(1)

        gs = GridSpec(n, 1, figure=self.fig1, height_ratios=ratios)
        self._atur_jarak(self.fig1, n, 0.45, 70)

        idx = 0

        if active[0]:
            self.ax1 = self.fig1.add_subplot(gs[idx]); idx += 1
            self._style_ax(self.ax1, f'Sinyal EKG Bersih (Wavelet) — {DISPLAY_WIN_SEC} detik', 'Amplitudo (mV)')
            self._sumbu_waktu(self.ax1)
            self.ln_clean, = self.ax1.plot([], [], color=LINE_CLN, lw=1.4, label='Sinyal Filtered (T4)')
            # Scatter puncak R: menandai lokasi hasil algoritma Pan-Tompkins (Toro) di atas
            # sinyal bersih hasil pemfilteran (Tya) — di sinilah pekerjaan kedua mahasiswa bertemu.
            self.sc_r = self.ax1.scatter([], [], c=R_COLOR, marker='^', s=55, zorder=5,
                                         edgecolors='white', linewidths=0.8, label='Puncak R (Pan-Tompkins)')
            self.sc_r.set_visible(self.show_rpeak_tab1.get())
            self.ax1.legend(loc='upper right', fontsize=8, ncol=2, facecolor=BG_PLOT,
                            edgecolor=BORDER_CLR, framealpha=0.95)

        if active[1]:
            self.ax2 = self.fig1.add_subplot(gs[idx]); idx += 1
            self._style_ax(self.ax2, 'Distribusi R-R Interval', 'Frekuensi')
            self.ax2.set_xlabel('R-R Interval (ms)', fontsize=8, color=TEXT_MUTED)

        if active[2]:
            self.ax3 = self.fig1.add_subplot(gs[idx])
            self._style_ax(self.ax3, 'Tren Heart Rate (BPM) — Real-Time', 'BPM')
            self.ax3.set_xlabel('Waktu (detik)', fontsize=8, color=TEXT_MUTED)
            self.ln_hr, = self.ax3.plot([], [], color=LINE_HR, lw=2)
            # [UI v5] Rentang awal yang wajar + keterangan, agar grafik kosong tidak tampak rusak
            self.ax3.set_xlim(0, 120); self.ax3.set_ylim(40, 120)
            self._hr_hint = self.ax3.text(
                0.5, 0.5, 'Tren HR diisi saat mode Real-Time (ESP32)',
                transform=self.ax3.transAxes, ha='center', va='center',
                fontsize=9, color=TEXT_MUTED, style='italic')
            # Garis bantu ambang klinis HR (60 dan 100 bpm) —
            # visualisasi langsung dari ambang yang dipakai Analyzer.analyze().
            self.ax3.axhline(60,  color='#3B82F6', alpha=0.7, ls='--', lw=1, label='60 bpm')
            self.ax3.axhline(100, color=R_COLOR,  alpha=0.7, ls='--', lw=1, label='100 bpm')
            self.ax3.legend(fontsize=7, loc='upper right', edgecolor=BORDER_CLR, framealpha=0.95)

        self.canvas1.draw()

    def _rebuild_tab2(self):
        # Membangun ulang layout grafik Tab 2 (5 tahap pemfilteran Tya: Raw, Notch,
        # Bandpass, Moving Average, Wavelet), termasuk mode "zoom" satu tahap saja
        # ketika grafik tahap tersebut di-klik dua kali (double-click).
        self.fig2.clf()
        self.axes_tab2 = []; self.lines_tab2 = []; self._active_t = []; self.sc_r2 = None
        active = [v.get() for v in self.t_vars]
        n = sum(active)
        self._axes_tab2_stage_map = {}
        if n == 0: self.canvas2.draw(); return

        titles = [
            'T0: Sinyal Raw (Asli dari Sensor)',
            'T1: Notch Filter 50 Hz (Buang PLI / Noise Listrik)',
            'T2: Butterworth Bandpass 0.5–40 Hz (Isolasi Frekuensi EKG)',
            'T3: Moving Average — Baseline Drift Removal',
            'T4: Discrete Wavelet Transform db4 (Denoising Halus)',
        ]
        colors = [LINE_RAW, LINE_NOTCH, LINE_BP, LINE_MA, LINE_CLN]

        zoom_idx = self._tab2_zoom_idx
        if zoom_idx is not None and active[zoom_idx]:
            # Mode zoom: hanya tampilkan satu subplot penuh untuk tahap yang dipilih.
            gs = GridSpec(1, 1, figure=self.fig2)
            self.fig2.subplots_adjust(left=0.06, right=0.97, top=0.92, bottom=0.09)
            ax = self.fig2.add_subplot(gs[0])
            self._style_ax(ax, titles[zoom_idx] + '   (Diperbesar — klik 2x pada grafik untuk kembali)', 'mV')
            ax.tick_params(labelsize=9)
            self._sumbu_waktu(ax)
            ln, = ax.plot([], [], color=colors[zoom_idx], lw=1.4)

            self.axes_tab2  = [ax]
            self.lines_tab2 = [ln]
            self._active_t  = [zoom_idx]
            self._axes_tab2_stage_map[ax] = zoom_idx
            self.sc_r2 = None

            self.canvas2.draw()
            return
        else:
            self._tab2_zoom_idx = None

        gs = GridSpec(n, 1, figure=self.fig2)
        self._atur_jarak(self.fig2, n, 0.55, 46)

        self.axes_tab2  = []
        self.lines_tab2 = []
        self.sc_r2      = None
        self._active_t  = []

        idx = 0
        for i, is_on in enumerate(active):
            if is_on:
                ax = self.fig2.add_subplot(gs[idx])
                self._style_ax(ax, titles[i], 'mV')
                ax.tick_params(labelsize=7)
                self._sumbu_waktu(ax, label=False)   # label sumbu hanya di grafik paling bawah
                ln, = ax.plot([], [], color=colors[i], lw=1.1)
                self.axes_tab2.append(ax)
                self.lines_tab2.append(ln)
                self._active_t.append(i)
                self._axes_tab2_stage_map[ax] = i
                idx += 1
        if self.axes_tab2:
            self.axes_tab2[-1].set_xlabel('Waktu dalam jendela (detik)', fontsize=8, color=TEXT_MUTED)

        self.canvas2.draw()

    def _on_tab2_click(self, event):
        # Menangani double-click pada salah satu subplot Tab 2 untuk masuk/keluar
        # mode zoom tahap filter tersebut.
        if not getattr(event, 'dblclick', False) or event.inaxes is None:
            return
        if self._tab2_zoom_idx is not None:
            self._tab2_zoom_idx = None
        else:
            stage_idx = self._axes_tab2_stage_map.get(event.inaxes)
            if stage_idx is None:
                return
            self._tab2_zoom_idx = stage_idx
        self._rebuild_tab2()
        self._redraw_current_frame()

    def _judul_bagian(self, parent, txt, bg, fg):
        # Judul bagian panel kanan: pita bersudut bulat dengan strip aksen di sisi kiri.
        f = tkfont.Font(font=(UI_FONT,10,'bold'))
        w, h = 426, f.metrics('linespace') + 15
        c = tk.Canvas(parent, width=w, height=h, bg=BG_RIGHT, highlightthickness=0)
        c.create_image(0, 0, anchor='nw', image=_kotak_bulat(w, h, 8, bg, BG_RIGHT))
        c.create_image(10, 9, anchor='nw', image=_kotak_bulat(4, h-18, 2, fg, bg))
        c.create_text(24, h//2, anchor='w', text=txt, font=f, fill=fg)
        c.pack(anchor='w', padx=10, pady=(12,4))

    def _label_nilai(self, parent, bg, fg, contoh):
        # Label angka metrik di atas latar bersudut bulat.
        f = tkfont.Font(font=(UI_FONT,12,'bold'))
        lbl = tk.Label(parent, text='—', font=f, bg=BG_RIGHT, fg=fg, bd=0, compound='center',
                       image=_kotak_bulat(f.measure(contoh)+40, f.metrics('linespace')+7, 7, bg, BG_RIGHT))
        lbl.pack(side='left', padx=4)
        return lbl

    def _make_right_toro(self):
        # Panel kanan Tab 1: menampilkan seluruh keluaran pekerjaan Toro — metrik HRV
        # terukur, catatan validitas statistik jendela waktu, label klasifikasi XAI,
        # narasi klinis otomatis, dan daftar flag klinis yang terdeteksi.
        rf = self.rf_toro
        pad = {'padx':10,'pady':3,'anchor':'w'}

        def section(txt, bg='#EEF2F7', fg=HEADER_BG):
            self._judul_bagian(rf, txt, bg, fg)

        def val_row(label_txt, attr_name):
            row = tk.Frame(rf, bg=BG_RIGHT); row.pack(fill='x', **pad)
            tk.Label(row, text=label_txt+':', font=(UI_FONT,10,'bold'),
                     bg=BG_RIGHT, fg=TEXT_MUTED, width=14, anchor='w').pack(side='left')
            setattr(self, attr_name, self._label_nilai(row, ACCENT_SOFT, BTN_ACCENT, '00000000000 ms'))

        section('1. METRIK HRV TERUKUR')
        val_row('HR (BPM)',        'rv_hr')
        val_row('Mean R-R (ms)',   'rv_rr')
        val_row('SDNN (ms)',       'rv_sdnn')
        val_row('RMSSD (ms)',      'rv_rmss')
        val_row('pNN50 (%)',       'rv_pnn')
        val_row('Regularitas (%)', 'rv_reg')
        val_row('Jml Detak',       'rv_nbeat')
        val_row('Durasi Jendela',  'rv_window')

        section('VALIDITAS STATISTIK', bg='#FEF9E7', fg='#92400E')
        self.rv_validity = tk.Text(rf, height=4, font=(UI_FONT,9,'italic'),
                                   bg='#FFFBEB', fg='#92400E', wrap='word',
                                   relief='flat', highlightthickness=1, highlightbackground='#FDE68A', highlightcolor='#FDE68A', state='disabled', padx=8, pady=4)
        self.rv_validity.pack(fill='x', padx=10, pady=3)

        section('HASIL KLASIFIKASI XAI', bg='#EFF6FF', fg='#1E3A8A')
        self.rv_label = tk.Label(rf, text='Menunggu sinyal...',
                                 font=(UI_FONT,13,'bold'), bg=ACCENT_SOFT, fg=TEXT_DARK,
                                 wraplength=410, justify='center', relief='flat', padx=8, pady=10,
                                 highlightthickness=1, highlightbackground='#BFDBFE', highlightcolor='#BFDBFE')
        self.rv_label.pack(fill='x', padx=10, pady=3)
        self.rv_skor = tk.Label(rf, text='Skor Kesesuaian: —',
                                font=(UI_FONT,10,'bold'), bg=BG_RIGHT, fg=TEXT_MUTED)
        self.rv_skor.pack(anchor='w', padx=10, pady=2)

        section('PENJELASAN NARASI XAI')
        tk.Label(rf, text='Bagian 1 (metrik) ada di atas; rincian flag dan sumber acuan di kotak bawah.',
                 font=(UI_FONT,9,'italic'), bg=BG_RIGHT, fg=TEXT_MUTED,
                 wraplength=420, justify='left').pack(fill='x', padx=10, pady=(0,4))
        self.rv_naratif = tk.Text(rf, height=20, font=(UI_FONT,10),
                                  bg=SURFACE_ALT, fg=TEXT_DARK, wrap='word',
                                  relief='flat', highlightthickness=1, highlightbackground=BORDER_CLR, highlightcolor=BORDER_CLR, state='disabled', padx=10, pady=8, spacing2=3)
        self.rv_naratif.pack(fill='x', padx=10, pady=3)
        # Gaya teks untuk narasi terstruktur: h=judul bagian, b=label, ok/bad=kriteria, i=catatan
        self.rv_naratif.tag_configure('h',   font=(UI_FONT,10,'bold'), foreground='#1E3A8A')
        self.rv_naratif.tag_configure('b',   font=(UI_FONT,10,'bold'), foreground=TEXT_DARK)
        self.rv_naratif.tag_configure('ok',  foreground=OK_CLR)
        self.rv_naratif.tag_configure('bad', foreground=BAD_CLR)
        self.rv_naratif.tag_configure('i',   font=(UI_FONT,9,'italic'), foreground=TEXT_MUTED)

        section('FLAG KLINIS TERDETEKSI', bg='#FEF2F2', fg='#991B1B')
        self.rv_flags = tk.Text(rf, height=6, font=(UI_FONT,9,'bold'),
                                bg='#FFF7F7', fg=BAD_CLR, wrap='word',
                                relief='flat', highlightthickness=1, highlightbackground='#FECACA', highlightcolor='#FECACA', state='disabled', padx=8, pady=4)
        self.rv_flags.pack(fill='x', padx=10, pady=3)

    def _make_right_tya(self):
        # Panel kanan Tab 2: menampilkan penjelasan teori tiap tahap filter beserta
        # rujukannya, dan metrik kualitas sinyal (SNR/MSE/PRD) hasil kerja Tya.
        rf = self.rf_tya

        def section(txt, bg='#EEF2F7', fg=HEADER_BG):
            self._judul_bagian(rf, txt, bg, fg)

        def desc(title, body_txt, ref=''):
            tk.Label(rf, text=title, font=(UI_FONT,10,'bold'),
                     bg=BG_RIGHT, fg=BTN_ACCENT, anchor='w').pack(fill='x', padx=10, pady=(8,0))
            tk.Label(rf, text=body_txt, font=(UI_FONT,9),
                     bg=BG_RIGHT, fg=TEXT_DARK, anchor='w',
                     justify='left', wraplength=420).pack(fill='x', padx=14, pady=2)
            if ref:
                tk.Label(rf, text=f'Ref: {ref}', font=(UI_FONT,8,'italic'),
                         bg=BG_RIGHT, fg=TEXT_MUTED,
                         wraplength=420, justify='left').pack(fill='x', padx=14, pady=(0,4))

        section('TAHAPAN PEMFILTERAN SINYAL')
        desc('1. Notch Filter — 50 Hz',
             'Menghilangkan gangguan jala-jala listrik (Power Line Interference / PLI).',
             'Rangayyan RM (2002). Biomedical Signal Analysis. IEEE Press.')
        desc('2. Butterworth Bandpass 0.5–40 Hz',
             'Mengekstrak frekuensi komponen EKG (0.5–40 Hz).',
             'AHA (1990). Recommendations for Standardization of ECG Frequency Response.')
        desc('3. Moving Average — Baseline Drift',
             'Membuang Baseline Wander akibat gerakan napas pasien.',
             'Bhatt V, Bhatt C (2019). Baseline Wander Removal Techniques. IJAREEIE.')
        desc('4. Wavelet DWT db4',
             'Denoising halus dengan Daubechies-4 (db4), level 4.',
             'Mallat S (1989). A Theory for Multiresolution Signal Decomposition. IEEE TPAMI.')

        section('METRIK KUALITAS SINYAL (Realtime)', bg='#F0FDF4', fg='#166534')

        def mrow(lbl, attr):
            row = tk.Frame(rf, bg=BG_RIGHT); row.pack(fill='x', padx=10, pady=3)
            tk.Label(row, text=lbl+':', font=(UI_FONT,10,'bold'),
                     bg=BG_RIGHT, fg=TEXT_MUTED, width=22, anchor='w').pack(side='left')
            setattr(self, attr, self._label_nilai(row, '#F0FDF4', '#166534', '000000000 dB'))

        mrow('SNR Wavelet (dB)',  'rv_snr')
        mrow('MSE Wavelet',       'rv_mse')
        mrow('PRD Wavelet (%)',   'rv_prd')
        mrow('SNR Bandpass (dB)', 'rv_snr_bp')
        mrow('PRD Bandpass (%)',  'rv_prd_bp')

        section('REFERENSI FILTER')
        ref_txt = '\n'.join([f"• [{k}]: {v}" for k,v in REFERENCES.items()])
        txt = tk.Text(rf, height=12, font=(UI_FONT,8), bg=SURFACE_ALT, fg='#475569',
                      wrap='word', relief='flat', highlightthickness=1, highlightbackground=BORDER_CLR, highlightcolor=BORDER_CLR, state='normal', padx=8, pady=6)
        txt.insert('end', ref_txt)
        txt.config(state='disabled')
        txt.pack(fill='x', padx=10, pady=3)

    def _atur_jarak(self, fig, n, hspace_min, celah_px):
        # Margin dan jarak antar-grafik minimal sekian piksel, agar judul grafik tidak
        # menimpa label sumbu grafik di atasnya pada layar kecil (mis. 1366x768).
        if n < 1: return
        skala  = fig.dpi/100
        tinggi = max(fig.get_figheight()*fig.dpi, 1)
        atas   = min(0.94, 1 - 32*skala/tinggi)
        bawah  = max(0.07, 46*skala/tinggi)
        celah  = celah_px*skala
        sumbu  = max(((atas-bawah)*tinggi - (n-1)*celah)/n, 20)
        fig.subplots_adjust(left=0.07, right=0.97, top=atas, bottom=bawah,
                            hspace=max(hspace_min, celah/sumbu))

    def _style_ax(self, ax, title, ylabel):
        # Fungsi bantu styling grafik (murni tampilan, tidak memengaruhi algoritma).
        ax.set_facecolor(BG_PLOT)
        ax.set_title(title, fontsize=10, fontweight='bold', color=HEADER_BG, pad=7)
        ax.set_ylabel(ylabel, fontsize=8, color=TEXT_MUTED)
        ax.tick_params(labelsize=8, colors=TEXT_MUTED, length=3)
        ax.grid(True, color=GRID_CLR, lw=0.7)
        ax.set_axisbelow(True)
        for nm, sp in ax.spines.items():
            sp.set_edgecolor(BORDER_CLR); sp.set_linewidth(1)
            if nm in ('top', 'right'): sp.set_visible(False)

    def _sumbu_waktu(self, ax, label=True):
        # [UI v5] Sumbu-x grafik sinyal ditampilkan dalam DETIK (indeks sampel / FS).
        # Data yang digambar tetap indeks sampel; hanya label angka sumbu yang dikonversi.
        from matplotlib.ticker import FuncFormatter, MultipleLocator
        ax.xaxis.set_major_locator(MultipleLocator(FS))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _p: f'{v/FS:.0f}'))
        if label:
            ax.set_xlabel('Waktu dalam jendela (detik)', fontsize=8, color=TEXT_MUTED)

    def _big_btn(self, parent, text, cmd, state='normal'):
        btn = TombolBulat(parent, text, cmd, font=(UI_FONT,10,'bold'), bg=BTN_ACCENT,
                          hover=BTN_HOVER, lebar=160, state=state)
        btn.pack(side='left', padx=4, pady=4)
        return btn

    def _small_btn(self, parent, text, cmd):
        TombolBulat(parent, text, cmd, font=(UI_FONT,9,'bold'), bg=BTN_SECOND, fg=HEADER_BG,
                    hover='#D6E0EF', lebar=170, pady=9).pack(side='left', padx=4, pady=4)

    def cmd_start(self):
        # Memulai sesi perekaman/analisis real-time: mereset riwayat, lalu menjalankan
        # timer (root.after) yang secara berkala memanggil _rt_frame() setiap RT_INTERVAL_MS.
        # Timer root.after dipakai (bukan FuncAnimation) agar tidak ada penggambaran ganda
        # pada figure yang sedang tidak terlihat dan frame tidak menumpuk saat komputer sibuk.
        if self.running: return
        self.export_hrv = []; self.export_mtrx = []
        self.hr_history.clear(); self.t_history.clear()
        self.t_start = time.time()
        self._update_elapsed(0)
        self.last_fast_hrv_calc_t = 0
        self.last_std_hrv_calc_t  = 0
        self.cached_fast_feats = self.cached_fast_info = None
        self.cached_std_feats  = self.cached_std_info  = None
        self.active_hrv_mode = 'belum_cukup'

        if self.mode == 'playback':
            self.mode = 'esp32'; self._close_playback()

        if self.mode == 'esp32':
            if not self.source or not self.source.connected:
                self._set_status('ESP32 belum terhubung!'); return
            # [FIX-6] Kosongkan buffer & rekaman sinyal agar jendela HRV, timer 'Durasi', dan
            # ekspor Excel dimulai bersamaan dari saat tombol Start ditekan.
            if isinstance(self.source, ESP32Reader):
                self.source.buffer.clear()
                self.source.full_record.clear()
            self._set_status(f'▶ ESP32 | Profil: {self.user_profile.get().upper()}')

        self.running = True
        self.btn_start.config(state='disabled', bg=BTN_OFF)
        self.btn_stop .config(state='normal',   bg=R_COLOR)
        self._rt_job = self.root.after(RT_INTERVAL_MS, self._rt_tick)

    def _update_elapsed(self, detik=None):
        # Memperbarui label durasi perekaman (mm:ss dan total detik).
        if detik is None:
            detik = time.time() - self.t_start if self.t_start else 0
        detik = max(0, int(detik))
        self.lbl_elapsed.config(
            text=f'⏱ Durasi: {detik//60:02d}:{detik%60:02d} ({detik} dtk)')

    def _rt_tick(self):
        # Satu siklus timer real-time. Jadwal berikutnya baru dibuat SETELAH frame selesai
        # diproses, sehingga bila pemrosesan lambat, frame tidak menumpuk (tidak ngelag).
        self._rt_job = None
        if not self.running: return
        self._update_elapsed()
        try:
            self._rt_frame(None)
        except Exception as e:
            print('Error frame real-time:', e)
        if self.running:
            self._rt_job = self.root.after(RT_INTERVAL_MS, self._rt_tick)

    def cmd_stop(self):
        if not self.running: return
        self.running = False
        if self._rt_job is not None:
            try: self.root.after_cancel(self._rt_job)
            except Exception: pass
            self._rt_job = None
        self.btn_start.config(state='normal',   bg=BTN_ACCENT)
        self.btn_stop .config(state='disabled', bg=BTN_OFF)
        self._set_status('■ Dihentikan | Data siap diekspor.')

    def cmd_clear(self):
        # Mereset seluruh state aplikasi ke kondisi awal (buffer, riwayat, mode, panel kanan).
        self.cmd_stop()
        if self.source and hasattr(self.source,'buffer'):
            self.source.buffer.clear()
            if hasattr(self.source, 'full_record'): self.source.full_record.clear()
        self.export_hrv = []; self.export_mtrx = []
        self.hr_history.clear(); self.t_history.clear()
        self.cached_fast_feats = self.cached_fast_info = None
        self.cached_std_feats  = self.cached_std_info  = None
        self.active_hrv_mode = 'belum_cukup'
        self.dataset_sig = None; self.mode = 'esp32'
        self._update_elapsed(0)
        self._close_playback()
        self.btn_show_playback.config(state='disabled', bg=BTN_OFF, text='▶ Tampilkan Playback')
        self._rebuild_tab1(); self._rebuild_tab2()
        self._reset_right_panel()
        self._set_status('↺ Sistem dibersihkan.')

    def cmd_import_csv(self):
        # Memuat dataset EKG eksternal (CSV Kaggle/PhysioNet atau Excel hasil ekspor
        # sistem ini) untuk mode playback: sinyal di-resample ke FS sistem (360 Hz)
        # bila frekuensi sampling aslinya berbeda, agar tetap kompatibel dengan
        # parameter algoritma Pan-Tompkins (Toro) dan filter (Tya) yang sudah ditetapkan.
        fnm = filedialog.askopenfilename(
            title='Pilih File Dataset EKG (Kaggle/PhysioNet) atau Hasil Ekspor I-ECG (.xlsx)',
            filetypes=[('CSV / Excel Files','*.csv *.xlsx *.xls'),
                       ('CSV Files','*.csv'),
                       ('Excel Files (Hasil Ekspor I-ECG)','*.xlsx *.xls'),
                       ('All Files','*.*')])
        if not fnm: return
        try:
            self.cmd_stop()
            dr = DatasetReader(fnm)
            sinyal_asli = dr.full_record
            is_excel = os.path.splitext(fnm)[1].lower() in ('.xlsx', '.xls')

            fs_asli = getattr(dr, 'fs_hint', None)

            if fs_asli is None:
                # [FIX-2] FS tidak terdeteksi dari data: tanyakan ke pengguna (tidak ditebak dari
                # nama berkas, karena mis. 'rekaman_100.csv' MIT-BIH sebenarnya bersampling 360 Hz).
                fs_asli = simpledialog.askinteger(
                    'Frekuensi Sampling Dataset',
                    'Frekuensi sampling asli dataset (Hz)?\n(MIT-BIH = 360, hasil ekspor I-ECG = 360)',
                    initialvalue=FS, minvalue=50, maxvalue=5000, parent=self.root)
                if fs_asli is None:
                    self._set_status('Import dibatalkan.')
                    return

            if fs_asli != FS and fs_asli > 0:
                # Resampling sinyal (interpolasi Fourier) agar jumlah sampel per detik
                # sesuai FS sistem (360 Hz), tanpa mengubah durasi total sinyal.
                n_target = int(len(sinyal_asli) * FS / fs_asli)
                sinyal_asli = signal.resample(sinyal_asli, max(n_target, 10))

            self.dataset_sig = sinyal_asli
            total_sampel     = len(self.dataset_sig)
            total_detik      = total_sampel / FS
            total_mnt        = int(total_detik // 60)
            total_sisa       = total_detik % 60

            self.mode = 'playback'
            self.current_playback_idx = 0

            max_start = max(0, total_sampel - WINDOW_DISP_PLAYBACK)
            self.slider_play.config(from_=0, to=max_start)
            self.slider_play.set(0)
            self.lbl_play_pos.config(text='0.0 s')
            self.lbl_play_end.config(text=f'{total_detik:.1f} s')

            self._tampilkan_slider()

            self.btn_show_playback.config(state='normal', bg=R_COLOR, text='✕ Tutup Playback')

            sumber_txt = 'Hasil Ekspor I-ECG (.xlsx)' if is_excel else 'CSV Kaggle/PhysioNet'
            self._set_status(
                f'📂 {os.path.basename(fnm)} | Sumber: {sumber_txt} | '
                f'FS: {fs_asli}Hz → {FS}Hz | '
                f'{total_sampel:,} sampel | '
                f'{total_mnt} mnt {total_sisa:.1f} dtk | '
                f'Geser slider untuk playback.'
            )
            self._render_playback_frame(0)

            messagebox.showinfo(
                'Import Dataset Berhasil',
                f'File          : {os.path.basename(fnm)}\n'
                f'Sumber        : {sumber_txt}\n'
                f'FS terdeteksi : {fs_asli} Hz  →  sistem pakai {FS} Hz\n'
                f'Jumlah sampel : {total_sampel:,} sampel\n'
                f'Durasi        : {total_mnt} menit {total_sisa:.1f} detik\n'
                f'                ({total_detik:.1f} detik total)\n\n'
                f'Geser slider ◄► untuk memutar di seluruh durasi.\n'
                f'Analisis XAI tersedia di panel kanan.'
            )
        except Exception as e:
            messagebox.showerror('Gagal Import CSV/Excel', str(e))

    def cmd_export(self):
        # Mengekspor seluruh riwayat perekaman ke satu berkas Excel dengan 4 sheet:
        # sinyal mentah, hasil HRV+XAI (Toro), metrik kualitas filter (Tya), dan referensi.
        if not self.export_hrv:
            messagebox.showinfo('Info','Belum ada data rekaman untuk diekspor.')
            return
        fnm = filedialog.asksaveasfilename(
            defaultextension='.xlsx',
            initialfile=f'IECG_{self.user_profile.get().upper()}_{int(time.time())}.xlsx',
            title='Simpan Data Excel',
            filetypes=[('Excel Workbook','*.xlsx')])
        if not fnm: return

        df_hrv  = pd.DataFrame(self.export_hrv)
        df_mtrx = pd.DataFrame(self.export_mtrx)
        sig_data = list(getattr(self.source,'full_record',[])) if self.source else []
        csv_note = ''
        # [FIX-7] Batas Excel = 1.048.576 baris (±48 menit @360 Hz). Bila sinyal lebih panjang,
        # sinyal mentah disimpan ke CSV terpisah dan sheet 1 dilewati agar ekspor tidak gagal.
        if len(sig_data) > 1048000:
            csv_path = os.path.splitext(fnm)[0] + '_sinyal_raw.csv'
            try:
                pd.DataFrame(sig_data).to_csv(csv_path, index=False)
                csv_note = f'\n\nSinyal raw terlalu panjang untuk Excel -> disimpan terpisah:\n{csv_path}'
            except Exception as e:
                csv_note = f'\n\nGagal menyimpan CSV sinyal: {e}'
            sig_data = []
        df_sig  = pd.DataFrame(sig_data) if sig_data else pd.DataFrame()
        df_ref  = pd.DataFrame([{'Kode':k,'Sitasi':v} for k,v in REFERENCES.items()])
        try:
            with pd.ExcelWriter(fnm, engine='openpyxl') as writer:
                if not df_sig.empty:
                    df_sig.to_excel(writer, sheet_name='1_Sinyal_Raw', index=False)
                df_hrv .to_excel(writer, sheet_name='2_HRV_XAI',    index=False)
                df_mtrx.to_excel(writer, sheet_name='3_Metrik_Filter', index=False)
                df_ref .to_excel(writer, sheet_name='4_Referensi',   index=False)
            messagebox.showinfo('✅ Ekspor Berhasil',
                                f'Tersimpan:\n{fnm}{csv_note}\n\n4 Sheet: Sinyal, HRV+XAI, Metrik Filter, Referensi\n\n'
                                f'💡 Tip: file ini bisa di-import lagi lewat tombol\n'
                                f'"Import Dataset CSV (Kaggle)" untuk melihat ulang sinyalnya.')
        except Exception as e:
            messagebox.showerror('Error', str(e))

    def cmd_esp32(self):
        # Membuka jendela popup untuk memilih port COM dan menghubungkan ke ESP32.
        if self.running: self.cmd_stop()
        pop = tk.Toplevel(self.root)
        pop.title('Koneksi ESP32'); pop.geometry('420x230')
        pop.configure(bg=BG_MAIN); pop.grab_set()
        tk.Label(pop, text='Hubungkan ESP32 / AD8232',
                 font=(UI_FONT,11,'bold'), bg=BG_MAIN, fg=HEADER_BG).pack(pady=(14,4))
        ports = [p.device for p in serial.tools.list_ports.comports()] or ['(tidak ada)']
        sel = tk.StringVar(value=ports[0])
        tk.Label(pop, text='Port COM:', font=(UI_FONT,9), bg=BG_MAIN).pack()
        menu = tk.OptionMenu(pop, sel, *ports)
        menu.config(font=(UI_FONT,10), bg='white', fg=TEXT_DARK, activebackground=ACCENT_SOFT,
                    relief='flat', bd=0, highlightthickness=1, highlightbackground=BORDER_CLR,
                    width=18, cursor='hand2')
        menu.pack(pady=4)
        res = tk.Label(pop, text='', font=(UI_FONT,9,'bold'), bg=BG_MAIN); res.pack(pady=4)
        def do_conn():
            res.config(text='Menghubungkan...', fg=WARN_CLR); pop.update()
            # Tutup koneksi ESP32 lama (bila ada) agar port tidak terkunci & thread lama berhenti
            if isinstance(self.source, ESP32Reader):
                self.source.stop()
            rd = ESP32Reader(port=sel.get())
            if rd.connect():
                rd.start(); self.source=rd; self.mode='esp32'
                res.config(text=f'✓ Terhubung: {sel.get()}', fg=OK_CLR)
                self._set_status(f'🔌 ESP32 terhubung: {sel.get()}')
                pop.after(1500, pop.destroy)
            else:
                res.config(text='✗ Gagal — cek kabel & port (tutup Serial Monitor Arduino)', fg=BAD_CLR)
        TombolBulat(pop, 'Hubungkan', do_conn, font=(UI_FONT,10,'bold'), bg=BTN_ACCENT,
                    hover=BTN_HOVER, lebar=160).pack(pady=4)

    def _on_playback_scroll(self, val):
        # Dipanggil saat slider playback digeser: memindahkan posisi baca dataset
        # dan menggambar ulang frame pada posisi baru tersebut.
        if self.mode == 'playback' and self.dataset_sig is not None:
            start = int(float(val))
            pos_s = start / FS
            self.lbl_play_pos.config(text=f'{pos_s:.1f} s')
            self._render_playback_frame(start)

    def _toggle_playback_visibility(self):
        if self.mode == 'playback':
            self._close_playback()
        else:
            self._reopen_playback()

    def _close_playback(self):
        self.f_play.pack_forget()
        if self.mode == 'playback':
            self.mode = 'esp32'
        if self.dataset_sig is not None:
            self.btn_show_playback.config(state='normal', bg=BTN_OFF, text='▶ Tampilkan Playback')

    def _reopen_playback(self):
        if self.dataset_sig is None:
            messagebox.showinfo('Info', 'Belum ada data rekaman/dataset yang tersimpan untuk diputar.')
            return
        if self.running:
            self.cmd_stop()

        self.mode = 'playback'
        total_sampel = len(self.dataset_sig)
        max_start = max(0, total_sampel - WINDOW_DISP_PLAYBACK)
        self.slider_play.config(from_=0, to=max_start)

        idx = min(self.current_playback_idx, max_start)
        self.slider_play.set(idx)
        self.lbl_play_pos.config(text=f'{idx/FS:.1f} s')
        self.lbl_play_end.config(text=f'{total_sampel/FS:.1f} s')

        self._tampilkan_slider()
        self._render_playback_frame(idx)
        self._set_status('📂 Playback ditampilkan kembali dari posisi terakhir.')
        self.btn_show_playback.config(state='normal', bg=R_COLOR, text='✕ Tutup Playback')

    def _render_playback_frame(self, start_idx):
        # Mengambil potongan sinyal dataset pada posisi start_idx untuk jendela tampilan
        # (disp) dan jendela HRV (hrv_raw), memilih jendela 60 atau 300 detik secara otomatis.
        if self.dataset_sig is None: return
        self.current_playback_idx = start_idx
        end_idx = min(start_idx + WINDOW_DISP_PLAYBACK, len(self.dataset_sig))
        disp    = self.dataset_sig[start_idx:end_idx]
        if len(disp) < FS: return

        available_sec = end_idx / FS
        if available_sec >= STANDARD_HRV_WIN_SEC:
            hrv_start   = end_idx - FS * STANDARD_HRV_WIN_SEC
            hrv_win_sec = STANDARD_HRV_WIN_SEC
            hrv_mode    = 'standard'
        elif available_sec >= FAST_HRV_WIN_SEC:
            hrv_start   = end_idx - FS * FAST_HRV_WIN_SEC
            hrv_win_sec = FAST_HRV_WIN_SEC
            hrv_mode    = 'ultra_short'
        else:
            hrv_start   = 0
            hrv_win_sec = end_idx / FS
            hrv_mode    = 'belum_cukup'   # [FIX-5]

        hrv_raw = (
            self.dataset_sig[hrv_start:end_idx]
            if hrv_mode != 'belum_cukup'
            else None
        )
        self.active_hrv_mode = hrv_mode
        # [v5b] Status bar selalu mengikuti posisi slider (sebelumnya hanya diperbarui saat < 60 dtk,
        #       sehingga pesan '... mulai detik ke-60' tertinggal setelah slider digeser).
        pos_txt = f'Playback {start_idx/FS:.1f}–{end_idx/FS:.1f} dtk'
        if hrv_mode == 'belum_cukup':
            self._set_status(f'{pos_txt} — HRV dihitung mulai detik ke-{FAST_HRV_WIN_SEC}')
        elif hrv_mode == 'ultra_short':
            self._set_status(f'{pos_txt} — HRV ultra-short-term, jendela {FAST_HRV_WIN_SEC} dtk (estimasi awal)')
        else:
            self._set_status(f'{pos_txt} — HRV short-term, jendela {STANDARD_HRV_WIN_SEC} dtk')
        self._process_and_draw(
            disp=disp,
            hrv_raw=hrv_raw,
            is_realtime=False,
            skip_hrv=False,
            hrv_win_sec=hrv_win_sec,
            hrv_mode=hrv_mode
        )

    def _select_hrv_window(self, raw_full):
        """
        Memilih jendela HRV berdasarkan durasi data yang tersedia:
          - < 60 dtk  : belum_cukup (HRV tidak dihitung)
          - 60–299 dtk: ultra_short (jendela 60 detik)
          - >= 300 dtk : standard   (jendela 300 detik)
        Mengembalikan (hrv_raw, hrv_win_sec, hrv_mode).
        """
        durasi_tersedia = len(raw_full) / FS
        if durasi_tersedia >= STANDARD_HRV_WIN_SEC:
            hrv_raw = raw_full[-FS * STANDARD_HRV_WIN_SEC:]
            return hrv_raw, STANDARD_HRV_WIN_SEC, 'standard'
        if durasi_tersedia >= FAST_HRV_WIN_SEC:
            hrv_raw = raw_full[-FS * FAST_HRV_WIN_SEC:]
            return hrv_raw, FAST_HRV_WIN_SEC, 'ultra_short'
        # [FIX-5] Data < 60 dtk: HRV tidak dihitung (sesuai Tabel 3.9.2 proposal).
        return None, durasi_tersedia, 'belum_cukup'

    def _fs_warning(self):
        # [v4] Pesan peringatan bila laju sampling efektif ESP32 menyimpang dari FS.
        fe = self.source.eff_fs() if hasattr(self.source, 'eff_fs') else None
        if fe is not None and abs(fe-FS)/FS > FS_TOLERANCE:
            return (f'⚠ Laju sampling efektif {fe:.0f} Hz (seharusnya {FS} Hz): HR dan HRV TIDAK VALID. '
                    f'Periksa firmware, kabel USB, dan baud rate.')
        return None

    def _rt_frame(self, _frame_idx):
        self._rt_frame_inner(_frame_idx)
        if self.running and self.source:
            w = self._fs_warning()
            if w: self._set_status(w)

    def _rt_frame_inner(self, _frame_idx):
        # Dipanggil oleh _rt_tick() tiap RT_INTERVAL_MS saat mode real-time berjalan.
        # Dua timer terpisah: fast (setiap 2 dtk) untuk jendela 60 dtk,
        # standard (setiap 5 dtk) untuk jendela 300 dtk, agar CPU tidak terbebani.
        if not self.running or not self.source: return
        if getattr(self.source, 'lead_off', False):   # [FIX-L]
            self._set_status('⚠ Elektroda lepas / tidak menempel — periksa pemasangan elektroda')
        raw_full = self.source.get_data()
        if len(raw_full) < FS * 2: return

        disp = raw_full[-min(WINDOW_DISP, len(raw_full)):]
        hrv_raw, hrv_win_sec, hrv_mode = self._select_hrv_window(raw_full)

        if hrv_mode == 'belum_cukup':
            self.active_hrv_mode = 'belum_cukup'
            self._set_status(f'⏳ Mengumpulkan data… {hrv_win_sec:.0f}/{FAST_HRV_WIN_SEC} dtk (HRV mulai dihitung setelah {FAST_HRV_WIN_SEC} dtk)')
            self._process_and_draw(
                disp=disp,
                hrv_raw=None,
                is_realtime=True,
                skip_hrv=True,
                hrv_win_sec=0,
                hrv_mode='belum_cukup'
            )
            return

        now = time.time()
        if hrv_mode == 'standard':
            skip_hrv = (now - self.last_std_hrv_calc_t) < STANDARD_HRV_RECALC_SEC
            if not skip_hrv:
                self.last_std_hrv_calc_t = now
        else:
            skip_hrv = (now - self.last_fast_hrv_calc_t) < FAST_HRV_RECALC_SEC
            if not skip_hrv:
                self.last_fast_hrv_calc_t = now

        self.active_hrv_mode = hrv_mode
        if not getattr(self.source, 'lead_off', False):
            self._set_status(
                f'▶ ESP32 — HRV short-term, jendela {STANDARD_HRV_WIN_SEC} dtk' if hrv_mode == 'standard'
                else f'▶ ESP32 — HRV ultra-short-term, jendela {FAST_HRV_WIN_SEC} dtk (estimasi awal)')
        self._process_and_draw(
            disp=disp,
            hrv_raw=hrv_raw,
            is_realtime=True,
            skip_hrv=skip_hrv,
            hrv_win_sec=hrv_win_sec,
            hrv_mode=hrv_mode
        )

    def _process_and_draw(self, disp, hrv_raw, is_realtime=True, skip_hrv=False,
                          hrv_win_sec=0, hrv_mode='belum_cukup'):
        # Fungsi inti yang menyatukan seluruh pipeline setiap frame:
        #   1) Denoiser.process()   -> pemfilteran (Tya), menghasilkan 5 tahap sinyal
        #   2) PanTompkins.detect() -> deteksi puncak R pada sinyal bersih (Toro)
        #   3) Analyzer.analyze()   -> fitur HRV + klasifikasi XAI (Toro), dihitung
        #                              pada jendela 60 dtk (ultra_short) atau 300 dtk (standard)
        #   4) Update seluruh elemen grafik & panel kanan sesuai hasil di atas.
        stages, metrics = self.denoiser.process(disp)
        clean_disp = stages['wavelet']
        peaks_disp = self.pt.detect(clean_disp)
        x = np.arange(len(disp))

        if hrv_raw is not None and not skip_hrv:
            # Jendela HRV dihitung terpisah dari jendela tampilan (disp), karena HRV
            # butuh durasi lebih panjang agar puncak R yang terdeteksi cukup banyak
            # untuk statistik yang bermakna. Disimpan ke cache sesuai mode aktif.
            hrv_stg, _ = self.denoiser.process(hrv_raw)
            hrv_peaks  = self.pt.detect(hrv_stg['wavelet'])
            feats_baru, info_baru = self.analyzer.analyze(
                hrv_stg['wavelet'], hrv_peaks,
                profile=self.user_profile.get(),
                window_sec_actual=hrv_win_sec
            )
            if feats_baru and info_baru:
                info_baru['hrv_mode'] = hrv_mode
                if hrv_mode == 'standard':
                    self.cached_std_feats = feats_baru
                    self.cached_std_info  = info_baru
                elif hrv_mode == 'ultra_short':
                    self.cached_fast_feats = feats_baru
                    self.cached_fast_info  = info_baru

        # Ambil cache sesuai mode aktif — 300 dtk diprioritaskan bila sudah tersedia
        if hrv_mode == 'standard':
            feats = self.cached_std_feats
            info  = self.cached_std_info
        elif hrv_mode == 'ultra_short':
            feats = self.cached_fast_feats
            info  = self.cached_fast_info
        else:
            feats = None
            info  = None

        # Tab yang sedang terlihat: hanya figure pada tab ini yang digambar ulang (hemat CPU).
        sel = self.notebook.index(self.notebook.select())

        if self.ax1 and self.ln_clean:
            self.ln_clean.set_data(x, clean_disp)
            self.ax1.set_title(
                f'Sinyal EKG Bersih (Wavelet) — {len(disp)/FS:.0f} detik',
                fontsize=10, fontweight='bold', color=HEADER_BG, pad=7)
            if self.sc_r:
                if self.show_rpeak_tab1.get() and len(peaks_disp):
                    self.sc_r.set_offsets(np.column_stack([peaks_disp, clean_disp[peaks_disp]]))
                    self.sc_r.set_visible(True)
                else:
                    self.sc_r.set_visible(False)
            if len(clean_disp):
                pad = max((np.max(clean_disp)-np.min(clean_disp))*0.18, 0.15)
                self.ax1.set_xlim(0, len(disp))
                self.ax1.set_ylim(np.min(clean_disp)-pad, np.max(clean_disp)+2*pad)   # ruang legenda di atas

        if self.ax2 and not skip_hrv and info and len(info['rr_ms']) > 1:
            # Judul histogram dinamis sesuai jendela aktif
            mode_label = (
                f'Short-Term ({STANDARD_HRV_WIN_SEC} dtk)'
                if hrv_mode == 'standard'
                else f'Ultra-Short-Term ({hrv_win_sec:.0f} dtk)'
            )
            self.ax2.cla()
            self._style_ax(self.ax2, f'Distribusi R-R Interval — {mode_label}', 'Frekuensi')
            self.ax2.set_xlabel('R-R Interval (ms)', fontsize=8, color=TEXT_MUTED)
            rr = info['rr_ms']
            self.ax2.hist(rr, bins=min(15,len(rr)), color=LINE_RR, alpha=0.85, ec='white', lw=0.7)
            self.ax2.axvline(np.mean(rr), color=R_COLOR, ls='--', lw=1.5,
                             label=f'Mean={np.mean(rr):.0f} ms')
            self.ax2.legend(fontsize=8, edgecolor=BORDER_CLR, framealpha=0.95)

        if self.ax3 and self.ln_hr and is_realtime and not skip_hrv and feats:
            elapsed = round(time.time()-self.t_start, 1)
            if self._hr_hint is not None: self._hr_hint.set_visible(False)
            self.hr_history.append(feats['HR'])
            self.t_history .append(elapsed)
            self.ln_hr.set_data(np.array(self.t_history), np.array(self.hr_history))
            self.ax3.set_xlim(max(0,elapsed-120), elapsed+2)
            ha = np.array(self.hr_history)
            if len(ha): self.ax3.set_ylim(max(30,ha.min()-10), min(200,ha.max()+15))

        # Menggambar ulang tiap tahap filter yang sedang aktif di Tab 2 (pekerjaan Tya).
        # Hanya dikerjakan bila Tab 2 sedang terlihat.
        if sel == 1:
            sig_list = [stages['raw'],stages['notch'],stages['bandpass'],stages['ma'],stages['wavelet']]
            for pi, oi in enumerate(self._active_t):
                if pi >= len(self.lines_tab2): break
                rs = sig_list[oi]
                self.lines_tab2[pi].set_data(x, rs)
                if len(rs):
                    p2 = max((np.max(rs)-np.min(rs))*0.15, 0.1)
                    self.axes_tab2[pi].set_xlim(0, len(disp))
                    self.axes_tab2[pi].set_ylim(np.min(rs)-p2, np.max(rs)+p2)
            self.canvas2.draw_idle()
        else:
            self.canvas1.draw_idle()

        if not skip_hrv and hrv_raw is not None and not feats and hrv_win_sec > 0:
            self.rv_window.config(text=f'{hrv_win_sec:.0f} dtk')
            self._set_text(self.rv_validity,
                           f'Mengumpulkan data... {hrv_win_sec:.0f} detik berlalu, '
                           f'menunggu minimal 4 puncak R untuk menghitung HRV.')

        if not skip_hrv and feats and info:
            self._update_right_toro(feats, info)
            self._update_right_tya(metrics)
            if is_realtime: self._log_data(feats, info, metrics)

    def _update_right_toro(self, f, info):
        # Menyalin hasil Analyzer (fitur HRV, label XAI, narasi, flag) ke widget panel kanan.
        self.rv_hr   .config(text=f"{f['HR']} bpm")
        self.rv_rr   .config(text=f"{f['Mean_RR']} ms")
        self.rv_sdnn .config(text=f"{f['SDNN']} ms")
        self.rv_rmss .config(text=f"{f['RMSSD']} ms")
        self.rv_pnn  .config(text=f"{f['pNN50']} %")
        self.rv_reg  .config(text=f"{f['Reg']} %")
        self.rv_nbeat.config(text=str(f['N_Beats']))
        self.rv_window.config(text=f"{f['Window_Sec']:.0f} dtk" if f['Window_Sec'] else '—')
        self._set_text(self.rv_validity, info['validity'])
        lbl = info['label']
        if 'RENTANG OPERASIONAL' in lbl or 'NORMAL' in lbl:
            clr = OK_CLR      # hijau — parameter baik
        elif 'PERINGATAN' in lbl or 'KELAINAN' in lbl or 'EVALUASI KESEHATAN' in lbl:
            clr = BAD_CLR     # merah — perlu perhatian
        elif 'ESTIMASI AWAL' in lbl:
            clr = WARN_CLR    # oranye-emas — estimasi, belum cukup durasi
        else:
            clr = OBS_CLR     # oranye — batas/observasi
        self.rv_label.config(text=lbl, fg=clr)
        skor_txt = f"Skor Kesesuaian: {info['pct']:.1f}%"
        if info['flags'] and info['pct'] >= 75:
            skor_txt += '  (label ditentukan oleh flag klinis)'
        self.rv_skor .config(text=skor_txt)
        self._set_narasi(self.rv_naratif, info.get('blok'), info['naratif'])
        self._set_text(self.rv_flags,
                       '\n\n'.join(info['flags']) if info['flags']
                       else '✅ Tidak ada flag klinis terdeteksi.')

    def _update_right_tya(self, metrics):
        # Menyalin metrik kualitas sinyal (SNR/PRD tahap wavelet & bandpass) ke panel kanan Tya.
        if not metrics: return
        self.rv_snr   .config(text=f"{metrics['wavelet'][0]} dB")
        self.rv_mse   .config(text=str(metrics['wavelet'][1]))
        self.rv_prd   .config(text=f"{metrics['wavelet'][2]} %")
        self.rv_snr_bp.config(text=f"{metrics['bandpass'][0]} dB")
        self.rv_prd_bp.config(text=f"{metrics['bandpass'][2]} %")

    def _log_data(self, f, info, metrics):
        # Mencatat satu baris data (fitur HRV+XAI Toro dan metrik filter Tya) ke
        # dua list terpisah, untuk kemudian diekspor bersama lewat cmd_export().
        t = round(time.time()-self.t_start, 1)
        self.export_hrv.append({
            'Waktu_s': t, 'Profil': self.user_profile.get().upper(),
            'HR_bpm': f['HR'], 'Mean_RR_ms': f['Mean_RR'],
            'SDNN_ms': f['SDNN'], 'RMSSD_ms': f['RMSSD'],
            'pNN50_%': f['pNN50'], 'Reg_%': f['Reg'],
            'N_Beats': f['N_Beats'], 'Win_sec': f['Window_Sec'],
            'Label': info['label'], 'Skor_%': info['pct'],
            'Flags': ' | '.join(info['flags']) if info['flags'] else '—',
            'Validitas': info['validity'],
            'Narasi_XAI': info['naratif'],
        })
        self.export_mtrx.append({
            'Waktu_s': t,
            'SNR_Notch': metrics['notch'][0],   'PRD_Notch': metrics['notch'][2],
            'SNR_BP':    metrics['bandpass'][0], 'PRD_BP':   metrics['bandpass'][2],
            'SNR_MA':    metrics['ma'][0],       'PRD_MA':   metrics['ma'][2],
            'SNR_Wave':  metrics['wavelet'][0],  'PRD_Wave': metrics['wavelet'][2],
        })

    def _set_narasi(self, widget, blok, plain=''):
        # Mengisi Text read-only dengan blok narasi berwarna: list (tag, teks).
        widget.config(state='normal')
        widget.delete('1.0','end')
        if blok:
            for tag, txt in blok:
                widget.insert('end', txt, tag)
        else:
            widget.insert('end', plain)
        widget.config(state='disabled')

    def _set_text(self, widget, txt):
        # Fungsi bantu untuk mengisi widget Tkinter Text yang bersifat read-only (disabled).
        widget.config(state='normal')
        widget.delete('1.0','end')
        widget.insert('end', txt)
        widget.config(state='disabled')

    def _reset_right_panel(self):
        for a in ['rv_hr','rv_rr','rv_sdnn','rv_rmss','rv_pnn','rv_reg','rv_nbeat','rv_window']:
            getattr(self, a).config(text='—')
        self.rv_label.config(text='Menunggu sinyal...', fg=TEXT_DARK)
        self.rv_skor .config(text='Skor Kesesuaian: —')
        for w in [self.rv_validity, self.rv_naratif, self.rv_flags]:
            self._set_text(w, '—')
        for a in ['rv_snr','rv_mse','rv_prd','rv_snr_bp','rv_prd_bp']:
            getattr(self, a).config(text='—')

    def _set_status(self, msg):
        self.lbl_status.config(text=f'Status: {msg}')

    def on_close(self):
        self.cmd_stop()
        if isinstance(self.source, ESP32Reader):
            self.source.stop()
        plt.close('all'); self.root.destroy()


if __name__ == '__main__':
    root = tk.Tk()
    try:   # ikon jendela (ikut terbawa di installer .exe; saat dijalankan dari kode diambil dari installer/)
        import sys
        _base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
        for _ico in (os.path.join(_base, 'iecg.ico'), os.path.join(_base, '..', 'installer', 'iecg.ico')):
            if os.path.exists(_ico): root.iconbitmap(_ico); break
    except Exception: pass
    _maksimalkan(root)
    try:
        import ctypes; ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except: pass
    app = ECGApp(root)
    root.protocol('WM_DELETE_WINDOW', app.on_close)
    root.mainloop()
