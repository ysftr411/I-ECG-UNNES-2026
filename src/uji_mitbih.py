# ================================================================
# Jendela Pengujian MIT-BIH (Skenario 1, Bab III): impor semua rekaman, uji, lalu lihat grafiknya.
# Algoritma TIDAK ditulis ulang di sini. Filter dan Pan-Tompkins dipanggil dari ecg_app.py;
# pencocokan, protokol, dan metrik dipanggil dari evaluasi_mitbih.py (sama dengan versi terminal).
#
# Menjalankan:  python uji_mitbih.py
# Folder data:  <folder>/rekaman/<no>.csv  dan  <folder>/anotasi/<no>_anotasi.csv
# ================================================================
import glob, os, queue, sys, threading
import numpy as np
import pandas as pd
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ecg_app as app
import evaluasi_mitbih as ev
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

FS       = app.FS
TOL_SEC  = 0.150
TOL      = int(round(TOL_SEC*FS))
WIN_SEC  = 8                      # lebar jendela sinyal (detik)
MODE     = ['adaptif', 'tetap']
NAMA_MODE = {'adaptif': 'Ambang adaptif', 'tetap': 'Ambang tetap'}
LINGKUP  = [('48', 'Semua rekaman, durasi penuh'),
            ('44', 'Tanpa 4 rekaman pacemaker'),
            ('ec57', 'EC57: tanpa pacemaker & VF, mulai menit ke-5')]
WARNA    = {'adaptif': '#1D4ED8', 'tetap': '#EA580C'}
C_TP, C_FP, C_FN = '#15803D', '#DC2626', '#7C3AED'


def nama_konfigurasi(mode):
    return mode if mode == 'adaptif' else f'tetap_{app.PT_THR_FACTOR:g}'


def cari_folder(path):
    # Menerima folder dataset itu sendiri atau folder induknya.
    for p in (path, os.path.join(path, 'MITBIH_CSV'), os.path.join(path, 'data', 'MITBIH_CSV')):
        if os.path.isdir(os.path.join(p, 'rekaman')) and os.path.isdir(os.path.join(p, 'anotasi')):
            return p
    return None


def folder_bawaan():
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (here, os.path.join(here, '..')):
        f = cari_folder(p)
        if f: return os.path.normpath(f)
    return None


def daftar_rekaman(folder):
    # Hanya rekaman yang mempunyai pasangan anotasi yang dapat dinilai.
    ada, tanpa = [], []
    for f in sorted(glob.glob(os.path.join(folder, 'rekaman', '*.csv'))):
        r = os.path.splitext(os.path.basename(f))[0]
        (ada if os.path.exists(os.path.join(folder, 'anotasi', f'{r}_anotasi.csv')) else tanpa).append(r)
    return ada, tanpa


def uji_rekaman(folder, rec):
    # Satu rekaman: filter sekali, deteksi dengan dua jenis ambang, lalu nilai dengan dua protokol.
    x, an, vf = ev.muat_rekaman(folder, rec)
    tahap, _  = app.Denoiser().process(x)
    ref_all   = an['Sampel'].values.astype(int)
    simbol    = dict(zip(ref_all.tolist(), an['Simbol']))
    hasil = {'bersih': tahap['wavelet'].astype(np.float32), 'vf': vf, 'n': len(x), 'nilai': {}}
    for mode in MODE:
        det_all = app.PanTompkins(mode=mode).detect(tahap['wavelet'])
        for pr in ('semua', 'ec57'):
            if pr == 'ec57' and rec in ev.PACED: continue
            ref, det    = ev.batasi_protokol(ref_all, det_all, vf, TOL, pr)
            cocok, used = ev.pasangkan(ref, det, TOL)
            tp = int(cocok.sum())
            hasil['nilai'][(mode, pr)] = dict(
                baris=ev.baris_hasil(nama_konfigurasi(mode), pr, rec, tp, len(det)-tp, len(ref)-tp),
                ref=ref, tp=det[used], fp=det[~used], fn=ref[~cocok],
                simbol=[simbol[int(r)] for r in ref])
    return hasil


def tahap_pan_tompkins(ecg):
    # Keluaran tiap tahap untuk digambar; rumusnya sama dengan tahap 1-3 PanTompkins.detect().
    b     = np.array([1, 2, 0, -2, -1])*(1/8)*FS
    turun = np.convolve(ecg, b, mode='same')
    nw    = int(0.15*FS)
    return turun, turun**2, np.convolve(turun**2, np.ones(nw)/nw, mode='same')


def gabung_segmen(seg):
    # Episode VF/VFL ditandai dua kali pada anotasi (ritme dan kurung), jadi yang bertumpuk digabung.
    keluar = []
    for a, b in sorted(seg):
        if keluar and a <= keluar[-1][1]: keluar[-1] = (keluar[-1][0], max(b, keluar[-1][1]))
        else: keluar.append((a, b))
    return keluar


def mmss(detik):
    return f'{int(detik)//60:02d}:{detik % 60:04.1f}'.replace('.', ',')


def angka(n):
    return f'{int(n):,}'.replace(',', '.')


def persen(v, d=2):
    return f'{v:.{d}f}'.replace('.', ',')


class JendelaUji:
    def __init__(self, root):
        self.root = root
        root.title('I-ECG | Pengujian MIT-BIH')
        root.configure(bg=app.BG_MAIN)
        self.S = max(1.0, root.winfo_fpixels('1i')/96)   # skala layar Windows (125%, 150%)
        root.minsize(1100, 640)
        app._pilih_font(root); app._maksimalkan(root)
        self.F = app.UI_FONT

        self.folder, self.daftar, self.hasil = None, [], {}
        self.rec = None; self.pos = 0
        self.antre = queue.Queue(); self.berjalan = False; self.batal = threading.Event()
        self.urut = ('Rekaman', False)
        self.v_mode    = tk.StringVar(value='adaptif')
        self.v_lingkup = tk.StringVar(value='48')

        self._bangun()
        f = folder_bawaan()
        if f: self._buka_folder(f)
        else: self._status('Klik "Impor Folder MIT-BIH", lalu pilih folder MITBIH_CSV.')
        self._segarkan()

    # ------------------------------------------------------------ tampilan
    def _bangun(self):
        r, F = self.root, self.F
        atas = tk.Frame(r, bg=app.HEADER_BG, height=int(52*self.S)); atas.pack(fill='x'); atas.pack_propagate(False)
        tk.Label(atas, text='  I-ECG', font=(F, 15, 'bold'), bg=app.HEADER_BG, fg='white').pack(side='left')
        tk.Label(atas, text=' PENGUJIAN DETEKSI PUNCAK R  ·  MIT-BIH', font=(F, 10, 'bold'),
                 bg=app.HEADER_BG, fg='#93C5FD').pack(side='left')
        tk.Frame(r, bg=app.BTN_ACCENT, height=3).pack(fill='x')

        alat = tk.Frame(r, bg='white', highlightthickness=1, highlightbackground=app.BORDER_CLR)
        alat.pack(fill='x')
        baris = tk.Frame(alat, bg='white'); baris.pack(fill='x', padx=10, pady=8)

        def tombol(teks, cmd, utama=False):
            b = app.TombolBulat(baris, teks, cmd, font=(F, 9, 'bold'), padx=13, pady=7,
                                bg=app.BTN_ACCENT if utama else app.BTN_SECOND,
                                fg='white' if utama else app.TEXT_DARK,
                                hover=app.BTN_HOVER if utama else '#D6E0F0')
            b.pack(side='left', padx=(0, 8)); return b
        self.b_impor  = tombol('Impor Folder MIT-BIH', self._pilih_folder)
        self.b_semua  = tombol('▶ Uji Semua', lambda: self._mulai(self.daftar), True)
        self.b_satu   = tombol('Uji yang Dipilih', lambda: self._mulai(self._terpilih()))
        self.b_henti  = tombol('■ Hentikan', self.batal.set)
        self.b_excel  = tombol('Ekspor Excel', self._ekspor)
        self.b_gambar = tombol('Simpan Grafik', self._simpan_grafik)

        baris2 = tk.Frame(alat, bg='white'); baris2.pack(fill='x', padx=10, pady=(0, 8))
        def pilihan(judul, var, opsi):
            tk.Label(baris2, text=judul, font=(F, 9, 'bold'), bg='white', fg=app.TEXT_MUTED).pack(side='left', padx=(0, 6))
            for nilai, teks in opsi:
                tk.Radiobutton(baris2, text=teks, variable=var, value=nilai, command=self._ganti_pilihan,
                               font=(F, 9), fg=app.TEXT_DARK, image=app._gambar_centang(False, app.BTN_ACCENT, 'white', True),
                               selectimage=app._gambar_centang(True, app.BTN_ACCENT, 'white', True),
                               compound='left', indicatoron=False, bg='white', activebackground='white',
                               selectcolor='white', relief='flat', offrelief='flat', overrelief='flat', bd=0,
                               highlightthickness=0, cursor='hand2').pack(side='left', padx=(0, 10))
        pilihan('Metode:', self.v_mode, NAMA_MODE.items())
        tk.Frame(baris2, bg=app.BORDER_CLR, width=1, height=18).pack(side='left', padx=(4, 14))
        pilihan('Dinilai pada:', self.v_lingkup, LINGKUP)

        bawah = tk.Frame(r, bg='#E8EEF7'); bawah.pack(side='bottom', fill='x')
        self.l_status = tk.Label(bawah, font=(F, 9), bg='#E8EEF7', fg='#334155', anchor='w', padx=12, pady=5)
        self.l_status.pack(side='left', fill='x', expand=True)

        gaya = ttk.Style(); gaya.theme_use('default')
        gaya.configure('Uji.Horizontal.TProgressbar', background=app.BTN_ACCENT, troughcolor='#D6DEEA', borderwidth=0)
        self.bar = ttk.Progressbar(bawah, length=240, style='Uji.Horizontal.TProgressbar')
        self.bar.pack(side='right', padx=12)

        badan = tk.Frame(r, bg=app.BG_MAIN); badan.pack(fill='both', expand=True, padx=12, pady=10)

        # --- tabel rekaman ---
        kiri = tk.Frame(badan, bg='white', highlightthickness=1, highlightbackground=app.BORDER_CLR)
        kiri.pack(side='left', fill='y', padx=(0, 10))
        tk.Label(kiri, text='HASIL PER REKAMAN', font=(F, 10, 'bold'), bg=app.HEADER_BG, fg='white', pady=7).pack(fill='x')
        tk.Label(kiri, text='Klik baris untuk melihat sinyalnya. Klik judul kolom untuk mengurutkan.',
                 font=(F, 8), bg='white', fg=app.TEXT_MUTED).pack(anchor='w', padx=8, pady=4)
        gaya.configure('Uji.Treeview', font=(F, 9), rowheight=int(23*self.S), background='white', fieldbackground='white',
                       foreground=app.TEXT_DARK, borderwidth=0)
        gaya.configure('Uji.Treeview.Heading', font=(F, 9, 'bold'), background=app.BTN_SECOND,
                       foreground=app.TEXT_DARK, relief='flat', padding=4)
        gaya.map('Uji.Treeview', background=[('selected', app.BTN_ACCENT)], foreground=[('selected', 'white')])
        kotak = tk.Frame(kiri, bg='white'); kotak.pack(fill='both', expand=True)
        kolom = [('Rekaman', 80), ('Detak', 56), ('FP', 46), ('FN', 46), ('Se', 58), ('PPV', 58), ('F1', 58)]
        self.tabel = ttk.Treeview(kotak, columns=[k for k, _ in kolom], show='headings', style='Uji.Treeview')
        for k, w in kolom:
            self.tabel.heading(k, text=k, command=lambda k=k: self._urutkan(k))
            self.tabel.column(k, width=int(w*self.S), anchor='center', stretch=False)
        self.tabel.tag_configure('lemah', background='#FEF3C7')
        self.tabel.tag_configure('redup', foreground='#94A3B8')
        gulir = ttk.Scrollbar(kotak, command=self.tabel.yview); self.tabel.configure(yscrollcommand=gulir.set)
        self.tabel.pack(side='left', fill='y', expand=True); gulir.pack(side='right', fill='y')
        self.tabel.bind('<<TreeviewSelect>>', self._pilih_baris)
        tk.Label(kiri, text='Baris kuning: F1 di bawah 99%.  pacu: pacemaker, tidak dinilai.', font=(F, 8), bg='white',
                 fg=app.TEXT_MUTED).pack(anchor='w', padx=8, pady=4)

        # --- tab grafik ---
        gaya.configure('TNotebook', background=app.BG_MAIN, borderwidth=0)
        gaya.configure('TNotebook.Tab', padding=[16, 7], font=(F, 10, 'bold'), background='#E2E8F0',
                       foreground='#334155', borderwidth=0)
        gaya.map('TNotebook.Tab', background=[('selected', app.BTN_ACCENT)], foreground=[('selected', 'white')])
        self.nb = ttk.Notebook(badan); self.nb.pack(side='left', fill='both', expand=True)
        self.fig, self.kanvas, self.wadah = {}, {}, {}
        for k, judul in [('ringkas', 'Ringkasan'), ('sinyal', 'Sinyal & Kesalahan'),
                         ('tahap', 'Tahap Pan-Tompkins'), ('banding', 'Adaptif vs Tetap')]:
            w = tk.Frame(self.nb, bg='white', highlightthickness=1, highlightbackground=app.BORDER_CLR,
                         highlightcolor=app.BORDER_CLR)
            self.nb.add(w, text=f'  {judul}  '); self.wadah[k] = w
            if k == 'ringkas': self._bangun_ubin(w)
            if k in ('sinyal', 'tahap'): self._bangun_navigasi(w, k)
            self.fig[k] = Figure(figsize=(8, 5), dpi=100, facecolor='white')
            self.kanvas[k] = FigureCanvasTkAgg(self.fig[k], master=w)
            self.kanvas[k].get_tk_widget().configure(highlightthickness=0, bg='white')
            self.kanvas[k].get_tk_widget().pack(fill='both', expand=True)
            self.kanvas[k].mpl_connect('resize_event', lambda e, k=k: self._jarak_ulang(k))
        self.nb.bind('<<NotebookTabChanged>>', lambda e: self._gambar_tab())
        self.kanvas['ringkas'].mpl_connect('motion_notify_event', self._sorot_ringkas)
        self.kanvas['ringkas'].mpl_connect('button_press_event', self._klik_ringkas)
        self.kanvas['banding'].mpl_connect('motion_notify_event', self._sorot_ringkas)
        self.kanvas['banding'].mpl_connect('button_press_event', self._klik_ringkas)
        self.kanvas['sinyal'].mpl_connect('button_press_event', self._klik_linimasa)

    def _bangun_ubin(self, w):
        f = tk.Frame(w, bg='white'); f.pack(fill='x', padx=12, pady=(12, 2))
        self.ubin = {}
        for i, (k, judul) in enumerate([('Se', 'Sensitivitas (Se)'), ('PPV', 'Presisi (PPV)'), ('F1', 'F1-score'),
                                        ('TP', 'Benar (TP)'), ('FP', 'Salah deteksi (FP)'), ('FN', 'Terlewat (FN)')]):
            u = tk.Frame(f, bg=app.ACCENT_SOFT if i < 3 else app.SURFACE_ALT, highlightthickness=1,
                         highlightbackground=app.BORDER_CLR)
            u.grid(row=0, column=i, sticky='ew', padx=(0 if i == 0 else 4, 0 if i == 5 else 4))
            f.columnconfigure(i, weight=1, uniform='u')
            tk.Label(u, text=judul, font=(self.F, 9), bg=u['bg'], fg=app.TEXT_MUTED).pack(anchor='w', padx=10, pady=(7, 0))
            self.ubin[k] = tk.Label(u, text='–', font=(self.F, 17, 'bold'), bg=u['bg'], fg=app.TEXT_DARK)
            self.ubin[k].pack(anchor='w', padx=10, pady=(0, 6))
        self.l_ket = tk.Label(w, font=(self.F, 9), bg='white', fg=app.TEXT_MUTED, anchor='w', justify='left')
        self.l_ket.pack(fill='x', padx=13, pady=(4, 0))

    def _bangun_navigasi(self, w, k):
        f = tk.Frame(w, bg='white'); f.pack(side='bottom', fill='x', padx=10, pady=(2, 8))
        def t(teks, cmd):
            app.TombolBulat(f, teks, cmd, font=(self.F, 9, 'bold'), bg=app.BTN_SECOND, fg=app.TEXT_DARK,
                            hover='#D6E0F0', padx=11, pady=6).pack(side='left', padx=(0, 6))
        t('◀ Kesalahan sebelumnya', lambda: self._lompat(-1))
        t('Kesalahan berikutnya ▶', lambda: self._lompat(1))
        l = tk.Label(f, text='00:00,0', font=(self.F, 10, 'bold'), bg='white', fg=app.BTN_ACCENT, width=8)
        l.pack(side='left')
        s = app.SliderPlayback(f, self._geser); s.pack(side='left', fill='x', expand=True, padx=6)
        self.nav = getattr(self, 'nav', {}); self.nav[k] = (l, s)

    def _status(self, teks): self.l_status.config(text=teks)

    # ------------------------------------------------------------ impor dan pengujian
    def _pilih_folder(self):
        p = filedialog.askdirectory(title='Pilih folder MITBIH_CSV (berisi folder rekaman dan anotasi)')
        if not p: return
        f = cari_folder(p)
        if not f:
            messagebox.showerror('Folder tidak sesuai', 'Folder harus berisi subfolder "rekaman" dan "anotasi".')
            return
        self._buka_folder(f); self._segarkan()

    def _buka_folder(self, f):
        self.folder = f; self.daftar, tanpa = daftar_rekaman(f)
        self.hasil = {}; self.rec = None; self.pos = 0
        ket = f'  |  {len(tanpa)} dilewati karena tanpa anotasi: {", ".join(tanpa)}' if tanpa else ''
        self._status(f'{len(self.daftar)} rekaman siap diuji dari {f}{ket}')

    def _terpilih(self):
        pilih = self.tabel.selection()
        if not pilih: messagebox.showinfo('Belum ada pilihan', 'Pilih satu atau beberapa baris pada tabel dulu.')
        return [r for r in self.daftar if r in pilih]

    def _mulai(self, daftar):
        if self.berjalan or not daftar: return
        self.berjalan = True; self.batal.clear(); self.gagal = []
        for r in daftar: self.hasil.pop(r, None)
        self.bar.config(maximum=len(daftar), value=0)
        self._segarkan()
        threading.Thread(target=self._kerja, args=(self.folder, list(daftar)), daemon=True).start()
        self.root.after(60, self._pantau)

    def _kerja(self, folder, daftar):
        # Thread terpisah agar jendela tidak membeku; hasil dikirim lewat antrean.
        for r in daftar:
            if self.batal.is_set(): break
            try: self.antre.put((r, uji_rekaman(folder, r)))
            except Exception as e: self.antre.put((r, e))
        self.antre.put(None)

    def _pantau(self):
        baru = False
        try:
            while True:
                m = self.antre.get_nowait()
                if m is None:
                    self.berjalan = False; break
                r, h = m; baru = True
                self.bar.step(1) if self.bar['value'] + 1 < self.bar['maximum'] else self.bar.config(value=self.bar['maximum'])
                if isinstance(h, Exception): self.gagal.append(f'{r} ({h})')
                else: self.hasil[r] = h
                self._status(f'Menguji: rekaman {r} selesai ({len(self.hasil)} dari {len(self.daftar)} sudah ada hasilnya)')
        except queue.Empty: pass
        if self.berjalan:
            if baru: self._segarkan()
            self.root.after(120, self._pantau); return
        self.bar.config(value=0)
        teks = f'{"Dihentikan" if self.batal.is_set() else "Selesai"}: {len(self.hasil)} dari {len(self.daftar)} rekaman sudah diuji.'
        if self.gagal:
            teks += f' Gagal: {len(self.gagal)}'
            messagebox.showwarning('Sebagian rekaman gagal', '\n'.join(self.gagal))
        self._status(teks); self._segarkan()

    # ------------------------------------------------------------ data untuk tampilan
    def _nilai(self, rec, mode=None):
        ling = self.v_lingkup.get()
        if rec not in self.hasil or (ling != '48' and rec in ev.PACED): return None
        return self.hasil[rec]['nilai'].get((mode or self.v_mode.get(), 'ec57' if ling == 'ec57' else 'semua'))

    def _total(self, mode=None):
        b = [n['baris'] for n in (self._nilai(r, mode) for r in self.daftar) if n]
        tp, fp, fn = (sum(x[k] for x in b) for k in ('TP', 'FP', 'FN'))
        return len(b), tp, fp, fn, ev.metrik(tp, fp, fn)

    def _semua_baris(self):
        return [self.hasil[r]['nilai'][(m, p)]['baris'] for m in MODE for r in self.daftar if r in self.hasil
                for p in ('semua', 'ec57') if (m, p) in self.hasil[r]['nilai']]

    # ------------------------------------------------------------ penyegaran
    def _ganti_pilihan(self): self._segarkan()

    def _segarkan(self):
        for b, aktif in [(self.b_impor, not self.berjalan), (self.b_semua, self.daftar and not self.berjalan),
                         (self.b_satu, self.daftar and not self.berjalan), (self.b_henti, self.berjalan),
                         (self.b_excel, self.hasil and not self.berjalan), (self.b_gambar, self.hasil and not self.berjalan)]:
            warna = app.BTN_ACCENT if b is self.b_semua else app.BTN_SECOND
            b.config(state='normal' if aktif else 'disabled', bg=warna if aktif else '#B6C2D2')
        self._isi_tabel(); self._gambar_tab()

    def _isi_tabel(self):
        baris = []
        for r in self.daftar:
            n = self._nilai(r)
            if n:
                b = n['baris']
                baris.append((r, [r, b['Anotasi'], b['FP'], b['FN'], b['Se'], b['PPV'], b['F1']]))
            else: baris.append((r, None))
        k, balik = self.urut
        i = list(self.tabel['columns']).index(k)
        isi    = sorted([b for b in baris if b[1]], key=lambda b: b[1][i], reverse=balik)
        kosong = [b for b in baris if not b[1]]
        baris  = sorted(baris, key=lambda b: b[0], reverse=balik) if i == 0 else isi + kosong
        pilih = self.tabel.selection()
        self.tabel.delete(*self.tabel.get_children())
        for r, v in baris:
            if v:
                self.tabel.insert('', 'end', iid=r, tags=('lemah',) if v[6] < 99 else (),
                                  values=[r, angka(v[1]), v[2], v[3]] + [persen(p) for p in v[4:]])
            else:
                ket = 'tidak dinilai' if r in self.hasil else 'belum'
                self.tabel.insert('', 'end', iid=r, tags=('redup',), values=[r, '–', '–', '–', '–', '–', '–'] if ket == 'belum'
                                  else [r, 'pacu', '–', '–', '–', '–', '–'])
        for h in self.tabel['columns']:
            self.tabel.heading(h, text=h + ((' ▼' if balik else ' ▲') if h == k else ''))
        pilih = [p for p in pilih if self.tabel.exists(p)]
        if pilih: self.tabel.selection_set(pilih); self.tabel.see(pilih[0])

    def _urutkan(self, k):
        lama, balik = self.urut
        # Klik pertama langsung menampilkan yang terburuk: FP/FN terbanyak atau nilai terendah.
        self.urut = (k, not balik) if k == lama else (k, k in ('FP', 'FN', 'Detak'))
        self._isi_tabel()

    def _pilih_baris(self, _e=None):
        s = self.tabel.selection()
        if len(s) != 1 or s[0] == self.rec: return
        self._buka_rekaman(s[0])

    def _buka_rekaman(self, rec, pindah=True):
        self.rec = rec; self.pos = 0
        if self.tabel.exists(rec) and self.tabel.selection() != (rec,):
            self.tabel.selection_set(rec); self.tabel.see(rec)
        n = self._nilai(rec)
        if n:   # mulai dari kesalahan pertama bila ada
            e = self._kesalahan()
            self.pos = self._batas(e[0] - WIN_SEC*FS//2) if len(e) else self._batas(int(n['ref'][0]) - FS)
        if pindah and rec in self.hasil and self._tab() not in ('sinyal', 'tahap'): self.nb.select(self.wadah['sinyal'])
        else: self._gambar_tab()

    def _tab(self): return list(self.wadah)[self.nb.index(self.nb.select())]

    def _gambar_tab(self):
        if not hasattr(self, 'nav'): return
        if self.rec is None and self.hasil: self.rec = next(r for r in self.daftar if r in self.hasil)
        t = self._tab()
        self.titik = []
        {'ringkas': self._g_ringkas, 'sinyal': self._g_sinyal, 'tahap': self._g_tahap, 'banding': self._g_banding}[t]()

    # ------------------------------------------------------------ alat bantu gambar
    def _gaya(self, ax, judul, y=''):
        ax.set_title(judul, fontsize=10, fontweight='bold', loc='left', color=app.TEXT_DARK, pad=8)
        ax.set_ylabel(y, fontsize=8.5, color=app.TEXT_MUTED)
        ax.tick_params(labelsize=8, colors=app.TEXT_MUTED, length=0)
        ax.grid(True, axis='y', color=app.GRID_CLR, lw=0.8); ax.set_axisbelow(True)
        for s in ('top', 'right', 'left'): ax.spines[s].set_visible(False)
        ax.spines['bottom'].set_color(app.BORDER_CLR)

    def _jarak(self, f, kiri=62, kanan=16, atas=34, bawah=34, sela=52):
        # Jarak tepi dihitung dalam piksel agar label tetap terbaca di layar kecil.
        f.jarak = (kiri, kanan, atas, bawah, sela)
        kiri, kanan, atas, bawah, sela = (v*f.dpi/100 for v in f.jarak)
        f.subplots_adjust(left=kiri/f.bbox.width, right=1-kanan/f.bbox.width,
                          top=1-atas/f.bbox.height, bottom=bawah/f.bbox.height)
        n = len(f.axes)
        if n > 1:
            tinggi = (f.bbox.height - atas - bawah - sela*(n-1))/n
            f.subplots_adjust(hspace=sela/max(tinggi, 20))

    def _jarak_ulang(self, k):
        if self.fig[k].axes: self._jarak(self.fig[k], *self.fig[k].jarak)

    def _kosong(self, k, teks):
        f = self.fig[k]; f.clf()
        f.text(0.5, 0.5, teks, ha='center', va='center', fontsize=11, color=app.TEXT_MUTED)
        self.kanvas[k].draw_idle()

    def _sumbu_rekaman(self, ax, recs):
        ax.set_xlim(-0.7, len(recs)-0.3); ax.set_xticks(range(len(recs)))
        ax.set_xticklabels(recs, rotation=90, fontsize=7.5)

    # ------------------------------------------------------------ tab Ringkasan
    def _g_ringkas(self):
        n, tp, fp, fn, (se, ppv, f1) = self._total()
        for k, v in dict(Se=se, PPV=ppv, F1=f1).items(): self.ubin[k].config(text=persen(v)+'%' if n else '–')
        for k, v in dict(TP=tp, FP=fp, FN=fn).items(): self.ubin[k].config(text=angka(v) if n else '–')
        if not n:
            self.l_ket.config(text='')
            return self._kosong('ringkas', 'Belum ada hasil.\nTekan "Uji Semua" untuk menguji seluruh rekaman.'
                                if self.daftar else 'Impor folder MIT-BIH dulu.')
        self.l_ket.config(text=f'{NAMA_MODE[self.v_mode.get()]}, gabungan {n} rekaman ({angka(tp+fn)} detak acuan), toleransi ±150 ms.\n'
                               'Arahkan kursor ke titik untuk melihat angkanya, klik untuk membuka sinyalnya.')
        recs = [r for r in self.daftar if self._nilai(r)]
        b = [self._nilai(r)['baris'] for r in recs]; x = np.arange(len(recs))
        f = self.fig['ringkas']; f.clf()
        a1 = f.add_subplot(2, 1, 1); a2 = f.add_subplot(2, 1, 2)
        y = np.array([q['F1'] for q in b])
        self._gaya(a1, 'F1-score tiap rekaman', 'F1 (%)')
        a1.scatter(x, y, s=46, color=WARNA[self.v_mode.get()], edgecolors='white', linewidths=1.2, zorder=3)
        a1.axhline(f1, color=app.TEXT_MUTED, lw=1, ls='--', zorder=1)
        bawah = max(0, min(97.5, y.min() - 1.5)); a1.set_ylim(bawah, 100 + (100-bawah)*0.08)
        label = []                        # hanya rekaman terlemah yang diberi label, tanpa saling menimpa
        for i in np.argsort(y)[:6]:
            if y[i] >= 99 or any(abs(i-k) < 6 and abs(y[i]-y[k]) < 0.12*(100-bawah) for k in label): continue
            label.append(i)
            a1.annotate(f'{recs[i]}: {persen(y[i], 1)}', (i, y[i]), xytext=(0, 7 if y[i] < bawah + 0.3*(100-bawah) else -15),
                        textcoords='offset points', fontsize=8, color=app.TEXT_DARK, ha='center')
        a1.text(1, 1.03, f'garis putus-putus: gabungan {persen(f1)}%', transform=a1.transAxes, ha='right',
                fontsize=8, color=app.TEXT_MUTED)
        fpv, fnv = [np.array([q[k] for q in b]) for k in ('FP', 'FN')]
        self._gaya(a2, 'Jumlah kesalahan tiap rekaman', 'Detak')
        a2.bar(x, fpv, 0.68, color=C_FP, label='Salah deteksi (FP)', edgecolor='white', linewidth=0.8)
        a2.bar(x, fnv, 0.68, bottom=fpv, color=C_FN, label='Terlewat (FN)', edgecolor='white', linewidth=0.8)
        a2.yaxis.set_major_locator(MaxNLocator(5, integer=True)); a2.set_ylim(0, max(1, (fpv+fnv).max())*1.1)
        a2.legend(fontsize=8, ncol=2, loc='lower right', bbox_to_anchor=(1.005, 0.99), frameon=False)
        for a in (a1, a2):
            self._sumbu_rekaman(a, recs)
            self.titik.append((a, recs, [f"Rekaman {r}\nSe {persen(q['Se'])}%   PPV {persen(q['PPV'])}%   F1 {persen(q['F1'])}%\n"
                                         f"TP {angka(q['TP'])}   FP {q['FP']}   FN {q['FN']}" for r, q in zip(recs, b)]))
        self._pasang_sorot('ringkas')

    def _pasang_sorot(self, k):
        f = self.fig[k]; self._jarak(f, bawah=40, sela=66)
        self.kotak_info = f.text(0, 0, '', fontsize=8.5, color='white', va='bottom', visible=False, zorder=20,
                                 bbox=dict(boxstyle='round,pad=0.5', fc=app.HEADER_BG, ec='none'))
        self.kanvas[k].draw_idle()

    def _indeks(self, e):
        for a, recs, info in self.titik:
            if e.inaxes is a and e.xdata is not None:
                i = int(round(e.xdata))
                if 0 <= i < len(recs): return recs[i], info[i]
        return None

    def _sorot_ringkas(self, e):
        if not self.titik: return
        h = self._indeks(e); k = self._tab(); kot = self.kotak_info
        if h is None:
            if kot.get_visible(): kot.set_visible(False); self.kanvas[k].draw_idle()
            return
        if kot.get_visible() and kot.get_text() == h[1]: return
        fx, fy = e.x/self.fig[k].bbox.width, e.y/self.fig[k].bbox.height
        kot.set_text(h[1]); kot.set_visible(True)
        kot.set_ha('left' if fx < 0.65 else 'right'); kot.set_position((fx + (0.015 if fx < 0.65 else -0.015), min(fy, 0.86)))
        self.kanvas[k].draw_idle()

    def _klik_ringkas(self, e):
        h = self._indeks(e) if self.titik else None
        if h: self._buka_rekaman(h[0])

    # ------------------------------------------------------------ tab Sinyal dan Tahap
    def _batas(self, p):
        return int(min(max(p, 0), max(0, self.hasil[self.rec]['n'] - WIN_SEC*FS)))

    def _kesalahan(self):
        n = self._nilai(self.rec) if self.rec else None
        return np.sort(np.concatenate([n['fp'], n['fn']])).astype(int) if n else np.array([], int)

    def _geser(self, p):
        if self.rec in self.hasil: self.pos = self._batas(p); self._gambar_tab()

    def _lompat(self, arah):
        e = self._kesalahan()
        if not len(e): return self._status(f'Rekaman {self.rec or ""}: tidak ada kesalahan pada pilihan ini.')
        w = WIN_SEC*FS
        # Lompat ke kesalahan di luar jendela yang sedang terlihat.
        c = e[e >= self.pos + w] if arah > 0 else e[e < self.pos]
        if not len(c): return self._status(f'Rekaman {self.rec}: tidak ada kesalahan lagi ke arah itu.')
        self.pos = self._batas(int(c[0] if arah > 0 else c[-1]) - w//2); self._gambar_tab()

    def _siap(self, k):
        if self.rec is None or self.rec not in self.hasil:
            self._kosong(k, f'Rekaman {self.rec} belum diuji.\nTekan "Uji Semua" atau "Uji yang Dipilih".' if self.rec
                         else 'Belum ada hasil.\nTekan "Uji Semua" untuk menguji seluruh rekaman.')
            return None
        n = self._nilai(self.rec)
        if n is None:
            self._kosong(k, f'Rekaman {self.rec} memakai pacemaker, jadi tidak dinilai pada pilihan ini.\n'
                            'Pilih "Semua rekaman" untuk melihatnya.'); return None
        h = self.hasil[self.rec]; self.pos = self._batas(self.pos)
        l, s = self.nav[k]; s.config(from_=0, to=max(1, h['n'] - WIN_SEC*FS)); s.set(self.pos)
        l.config(text=mmss(self.pos/FS))
        return h, n

    def _waktu(self, ax):
        a, b = self.pos/FS, self.pos/FS + WIN_SEC
        ax.set_xlim(a, b); ax.set_xticks(np.arange(np.ceil(a), b + 0.01, 1))
        ax.xaxis.set_major_formatter(lambda v, _: f'{int(v)//60:02d}:{int(v)%60:02d}')

    def _dalam(self, v): return v[(v >= self.pos) & (v < self.pos + WIN_SEC*FS)]

    def _g_sinyal(self):
        d = self._siap('sinyal')
        if not d: return
        h, n = d; b = n['baris']; ecg = h['bersih']
        f = self.fig['sinyal']; f.clf()
        gs = f.add_gridspec(2, 1, height_ratios=[4.2, 1])
        ax, al = f.add_subplot(gs[0]), f.add_subplot(gs[1])
        i = np.arange(self.pos, min(len(ecg), self.pos + WIN_SEC*FS)); y = ecg[i]
        self._gaya(ax, f"Rekaman {self.rec}  ·  F1 {persen(b['F1'])}%   (TP {angka(b['TP'])}, FP {b['FP']}, FN {b['FN']})", 'mV')
        ax.plot(i/FS, y, color='#475569', lw=1.1, zorder=2)
        lo, hi = float(y.min()), float(y.max()); rt = max(hi-lo, 0.2)
        ax.set_ylim(lo - 0.10*rt, hi + 0.30*rt)
        tr = ax.get_xaxis_transform()
        # Kunci jawaban: huruf anotasi dokter di tepi atas, tepat di atas detaknya
        for r, s in zip(n['ref'], n['simbol']):
            if self.pos <= r < self.pos + WIN_SEC*FS:
                ax.text(r/FS, 0.965, s, transform=tr, ha='center', va='top', fontsize=9, fontweight='bold', color=app.TEXT_DARK)
                ax.plot([r/FS]*2, [0.90, 0.875], transform=tr, color='#94A3B8', lw=1)
        for v, m, c, nama, uk in [(n['tp'], '^', C_TP, 'Benar (TP)', 60), (n['fp'], 'X', C_FP, 'Salah deteksi (FP)', 95),
                                  (n['fn'], 'o', C_FN, 'Terlewat (FN)', 110)]:
            p = self._dalam(v)
            ax.scatter(p/FS, ecg[p], marker=m, s=uk, zorder=5, label=nama, linewidths=2 if m == 'o' else 1,
                       facecolors='none' if m == 'o' else c, edgecolors=c if m == 'o' else 'white')
        self._arsir(ax, h)
        self._waktu(ax)
        ax.text(1, 1.02, 'huruf di atas = anotasi dokter (N normal, V ventrikel, A atrium)', transform=ax.transAxes,
                ha='right', fontsize=8, color=app.TEXT_MUTED)
        ax.legend(fontsize=8, ncol=3, loc='upper center', bbox_to_anchor=(0.5, -0.07), frameon=False)
        # Linimasa seluruh rekaman: letak semua kesalahan dan jendela yang sedang dilihat
        self._gaya(al, 'Letak kesalahan sepanjang rekaman (klik untuk melompat)')
        al.grid(False); al.set_ylim(-0.6, 1.6); al.set_yticks([1, 0]); al.set_yticklabels(['FP', 'FN'])
        al.axvspan(self.pos/FS/60, (self.pos/FS + WIN_SEC)/60, color='#93C5FD', alpha=0.6, lw=1)
        al.vlines(n['fp']/FS/60, 0.65, 1.35, color=C_FP, lw=1.2); al.vlines(n['fn']/FS/60, -0.35, 0.35, color=C_FN, lw=1.2)
        al.set_xlim(0, h['n']/FS/60); al.set_xlabel('menit', fontsize=8, color=app.TEXT_MUTED)
        self.linimasa = al
        self._jarak(f, atas=32, bawah=40, sela=84); self.kanvas['sinyal'].draw_idle()

    def _arsir(self, ax, h):
        # Bagian yang tidak punya anotasi detak (VF/VFL) dan, pada EC57, yang tidak dinilai.
        ec57 = self.v_lingkup.get() == 'ec57'
        bagian = [(a, b, 'episode VF/VFL: ' + ('tidak dinilai' if ec57 else 'dokter tidak menandai detak')) for a, b in gabung_segmen(h['vf'])]
        if ec57: bagian.append((0, 300*FS, '5 menit pertama: tidak dinilai'))
        for a, b, teks in bagian:
            a, b = max(a, self.pos), min(b, self.pos + WIN_SEC*FS)
            if a < b:
                ax.axvspan(a/FS, b/FS, color='#EEF2F7', zorder=0, lw=0)
                if b - a > 2.5*FS:
                    ax.text((a+b)/2/FS, 0.02, teks, transform=ax.get_xaxis_transform(), ha='center',
                            fontsize=8, color=app.TEXT_MUTED)

    def _klik_linimasa(self, e):
        if getattr(self, 'linimasa', None) is not None and e.inaxes is self.linimasa and self.rec in self.hasil:
            t = e.xdata*60*FS; k = self._kesalahan()
            # Dekat dengan garis kesalahan (0,3 menit): menempel ke garis itu
            if len(k) and np.min(np.abs(k-t)) < 0.3*60*FS: t = k[np.argmin(np.abs(k-t))]
            self._geser(int(t) - WIN_SEC*FS//2)

    def _g_tahap(self):
        d = self._siap('tahap')
        if not d: return
        h, n = d; ecg = h['bersih']
        a, z = max(0, self.pos-FS), min(len(ecg), self.pos + (WIN_SEC+1)*FS)   # +1 detik agar tepi jendela benar
        seg = ecg[a:z].astype(float); t = np.arange(a, z)/FS
        turun, kuadrat, mwi = tahap_pan_tompkins(seg)
        det = np.sort(np.concatenate([n['tp'], n['fp']])).astype(int); det = self._dalam(det)
        f = self.fig['tahap']; f.clf()
        for i, (v, judul, y, c) in enumerate([
                (seg,     f'Rekaman {self.rec}: sinyal bersih dan puncak R hasil program', 'mV', app.LINE_CLN),
                (turun,   '1. Turunan: menonjolkan lereng curam QRS', 'mV/s', '#0D9488'),
                (kuadrat, '2. Kuadrat: semua positif, QRS makin dominan', '(mV/s)²', '#B45309'),
                (mwi,     '3. Integrasi jendela bergerak (150 ms): satu bukit untuk tiap QRS, lalu dibandingkan dengan ambang', '(mV/s)²', '#7C3AED')]):
            ax = f.add_subplot(4, 1, i+1); self._gaya(ax, judul, y); ax.yaxis.set_major_locator(MaxNLocator(3))
            for p in det: ax.axvline(p/FS, color='#CBD5E1', lw=0.9, zorder=1)
            ax.plot(t, v, color=c, lw=1.2, zorder=2)
            m = (t >= self.pos/FS) & (t < self.pos/FS + WIN_SEC); lo, hi = v[m].min(), v[m].max(); g = max(hi-lo, 1e-6)
            ax.set_ylim(lo-0.08*g, hi+0.15*g)
            if i == 0: ax.scatter(det/FS, ecg[det], marker='^', s=50, color=app.R_COLOR, edgecolors='white', zorder=5)
            self._waktu(ax)
            if i < 3: ax.set_xticklabels([])
        self._jarak(f, atas=30, bawah=28, sela=34); self.kanvas['tahap'].draw_idle()

    # ------------------------------------------------------------ tab Adaptif vs Tetap
    def _g_banding(self):
        recs = [r for r in self.daftar if self._nilai(r)]
        if not recs: return self._kosong('banding', 'Belum ada hasil.\nTekan "Uji Semua" untuk menguji seluruh rekaman.')
        f = self.fig['banding']; f.clf(); a1 = f.add_subplot(2, 1, 1); a2 = f.add_subplot(2, 1, 2)
        x = np.arange(len(recs))
        q = {m: [self._nilai(r, m)['baris'] for r in recs] for m in MODE}
        F1 = {m: np.array([b['F1'] for b in q[m]]) for m in MODE}
        self._gaya(a1, 'F1-score tiap rekaman pada kedua metode', 'F1 (%)')
        a1.vlines(x, np.minimum(F1['adaptif'], F1['tetap']), np.maximum(F1['adaptif'], F1['tetap']), color='#CBD5E1', lw=2, zorder=1)
        for m, tanda in (('tetap', 's'), ('adaptif', 'o')):
            a1.scatter(x, F1[m], s=42, marker=tanda, color=WARNA[m], edgecolors='white', linewidths=1, zorder=3, label=NAMA_MODE[m])
        bawah = max(0, min(97.5, min(v.min() for v in F1.values()) - 1.5)); a1.set_ylim(bawah, 100 + (100-bawah)*0.08)
        a1.legend(fontsize=8, ncol=2, loc='lower right', bbox_to_anchor=(1.005, 0.99), frameon=False)
        self._sumbu_rekaman(a1, recs)
        info = [f"Rekaman {r}\nAdaptif: F1 {persen(p['F1'])}%  FP {p['FP']}  FN {p['FN']}\nTetap: F1 {persen(s['F1'])}%  FP {s['FP']}  FN {s['FN']}"
                for r, p, s in zip(recs, q['adaptif'], q['tetap'])]
        self.titik.append((a1, recs, info))
        # Tabel gabungan
        a2.axis('off'); a2.set_title(f'Gabungan {len(recs)} rekaman', fontsize=10, fontweight='bold', loc='left', color=app.TEXT_DARK, pad=8)
        isi = []
        for m in MODE:
            _, tp, fp, fn, (se, ppv, f1) = self._total(m)
            isi.append([NAMA_MODE[m], angka(tp), angka(fp), angka(fn), persen(se)+'%', persen(ppv)+'%', persen(f1)+'%'])
        tb = a2.table(cellText=isi, colLabels=['Metode', 'TP', 'FP', 'FN', 'Se', 'PPV', 'F1'], cellLoc='center',
                      bbox=[0, 0.42, 1, 0.55], colWidths=[0.22]+[0.13]*6)
        tb.auto_set_font_size(False); tb.set_fontsize(9.5)
        for (i, j), c in tb.get_celld().items():
            c.set_edgecolor(app.BORDER_CLR); c.set_facecolor(app.BTN_SECOND if i == 0 else 'white')
            c.get_text().set_color(app.TEXT_DARK); c.get_text().set_fontweight('bold' if i == 0 or j == 0 else 'normal')
        d = F1['adaptif'] - F1['tetap']
        a2.text(0, 0.28, f'Adaptif lebih tinggi pada {int((d > 0).sum())} rekaman, tetap lebih tinggi pada {int((d < 0).sum())}, '
                         f'sama pada {int((d == 0).sum())}.\nSe = detak dokter yang ditemukan program. '
                         'PPV = deteksi program yang memang detak. F1 = gabungan keduanya.',
                transform=a2.transAxes, fontsize=9, color=app.TEXT_DARK, va='top', linespacing=1.7)
        self._pasang_sorot('banding')

    # ------------------------------------------------------------ simpan
    def _tabel_kesalahan(self):
        baris = []
        for m in MODE:
            for r in self.daftar:
                n = self.hasil.get(r, {}).get('nilai', {}).get((m, 'semua'))
                if not n: continue
                sim = dict(zip(n['ref'].tolist(), n['simbol']))
                for jenis, v in (('FP', n['fp']), ('FN', n['fn'])):
                    baris += [dict(Konfigurasi=nama_konfigurasi(m), Rekaman=r, Jenis=jenis, Sampel=int(p),
                                   Waktu_s=round(p/FS, 3), Simbol_Dokter=sim[int(p)] if jenis == 'FN' else '') for p in v]
        d = pd.DataFrame(baris, columns=['Konfigurasi', 'Rekaman', 'Jenis', 'Sampel', 'Waktu_s', 'Simbol_Dokter'])
        return d.sort_values(['Konfigurasi', 'Rekaman', 'Sampel'])

    def _ekspor(self):
        p = filedialog.asksaveasfilename(defaultextension='.xlsx', filetypes=[('Excel', '*.xlsx')],
                                         initialfile='hasil_evaluasi_mitbih.xlsx')
        if p: self._tulis(lambda: self.tulis_excel(p), p)

    def tulis_excel(self, p):
        rows = self._semua_baris()
        ringkas = sum((ev.ringkas_hasil(rows, nama_konfigurasi(m), ['semua', 'ec57']) for m in MODE), [])
        ev.simpan_excel(p, ringkas, rows, 0, TOL_SEC, self._tabel_kesalahan())

    def _simpan_grafik(self):
        t = self._tab()
        p = filedialog.asksaveasfilename(defaultextension='.png', filetypes=[('PNG', '*.png'), ('PDF', '*.pdf')],
                                         initialfile=f'mitbih_{t}' + (f'_{self.rec}' if t in ('sinyal', 'tahap') else ''))
        if p: self._tulis(lambda: self.fig[t].savefig(p, dpi=300), p)

    def _tulis(self, aksi, p):
        try: aksi(); self._status(f'Tersimpan: {p}')
        except OSError as e: messagebox.showerror('Gagal menyimpan', f'{e}\n\nTutup dulu bila file itu sedang dibuka di Excel.')


def main():
    try:   # sebelum jendela dibuat, agar huruf tajam di layar Windows yang diperbesar
        import ctypes; ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception: pass
    root = tk.Tk()
    try: root.iconbitmap(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'installer', 'iecg.ico'))
    except Exception: pass
    j = JendelaUji(root)
    def tutup(): j.batal.set(); root.destroy()
    root.protocol('WM_DELETE_WINDOW', tutup)
    root.mainloop()


if __name__ == '__main__':
    main()
