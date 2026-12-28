# ================================================================
# Evaluasi deteksi puncak R I-ECG terhadap anotasi MIT-BIH Arrhythmia Database
# (Skenario 1, Bab III). Memakai Denoiser (Tya) + PanTompkins (Toro) dari ecg_app.py
# tanpa GUI. Metrik: Se, PPV, F1 (Persamaan 2.21-2.23), toleransi +-150 ms.
#
# Contoh:
#   python evaluasi_mitbih.py                       # adaptif & tetap, rekaman utuh
#   python evaluasi_mitbih.py --mode adaptif --jendela 300
#   python evaluasi_mitbih.py --faktor 0.05 0.10 0.15 0.20   # sensitivitas ambang tetap
# Struktur folder: <data>/rekaman/<no>.csv (Waktu_s, ECG_mV) dan <data>/anotasi/<no>_anotasi.csv
# ================================================================
import argparse, glob, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ecg_app as app

# Simbol anotasi detak MIT-BIH (anotasi non-detak seperti '+', '~', '|', 'x', '!' tidak dihitung)
BEAT_SYMBOLS = set('NLRBAaJSVrFejnE/fQ?')
PACED = {'102', '104', '107', '217'}   # rekaman ber-pacemaker (dikecualikan pada protokol EC57)

# [Koreksi data] Kolom Simbol pada MITBIH_CSV/anotasi hasil konversi TERTUKAR untuk sebagian simbol.
# Bukti (jumlah per rekaman cocok dengan statistik resmi MIT-BIH):
#   '(' muncul hanya di 102/104/217 (= f, fusi detak pacu, 982 total)
#   'f' muncul di 201/219/118/108/231 (= x, gelombang P tidak terkonduksi, 193 total)
#   'n' 16 di 223 (= e, escape nodal); '[' 472 di 207 (= ! gelombang flutter)
#   ']' / 'e' di 207 mengapit episode (VFL (= [ dan ], awal/akhir VF); '=' (= " komentar); 'u' (= + ritme)
# Tabel ini mengembalikan simbol ke kode MIT-BIH yang benar sebelum evaluasi.
KOREKSI_SIMBOL = {'(': 'f', 'f': 'x', 'n': 'e', '[': '!', ']': '[', 'e': ']', '=': '"', 'u': '+'}


def baca_anotasi(path):
    an = pd.read_csv(path, keep_default_na=False)
    an['Simbol'] = an['Simbol'].astype(str).map(lambda c: KOREKSI_SIMBOL.get(c, c))
    return an


def segmen_vf(an):
    # Episode flutter/fibrilasi ventrikel: dari anotasi ritme '(VFL'/'(VF' sampai anotasi ritme berikutnya,
    # digabung dengan pasangan '[' ... ']'. Pada protokol EC57 segmen ini tidak dinilai.
    seg, mulai = [], None
    rit = an[an['Keterangan_Aux'].astype(str).str.startswith('(')]
    for smp, aux in zip(rit['Sampel'], rit['Keterangan_Aux'].astype(str)):
        if mulai is not None: seg.append((mulai, smp)); mulai = None
        if aux.startswith('(VF'): mulai = smp
    if mulai is not None: seg.append((mulai, 10**12))
    buka = None
    for smp, sym in zip(an['Sampel'], an['Simbol']):
        if sym == '[': buka = smp
        elif sym == ']' and buka is not None: seg.append((buka, smp)); buka = None
    return seg


def dalam_segmen(x, seg):
    m = np.zeros(len(x), bool)
    for a, b in seg: m |= (x >= a) & (x <= b)
    return m


def deteksi(x, pt, den, jendela_sec):
    # jendela_sec = 0 -> rekaman diproses utuh; >0 -> per jendela (meniru GUI, mis. 300 dtk)
    seg = len(x) if jendela_sec <= 0 else int(jendela_sec*app.FS)
    det = []
    for s in range(0, len(x), seg):
        w = x[s:s+seg]
        if len(w) < app.FS*2: continue
        st, _ = den.process(w)
        det.extend((pt.detect(st['wavelet']) + s).tolist())
    return np.array(sorted(set(det)), dtype=int)


def pasangkan(ref, det, tol):
    # Pencocokan satu-satu: tiap anotasi dipasangkan dengan deteksi terdekat yang belum dipakai
    # dalam jendela +-tol sampel. Keluaran: penanda anotasi yang terpasang dan deteksi yang terpakai.
    # TP = pasangan; FN = anotasi tanpa pasangan (~cocok); FP = sisa deteksi (~used).
    used = np.zeros(len(det), bool); cocok = np.zeros(len(ref), bool)
    for n, r in enumerate(ref):
        lo, hi = np.searchsorted(det, r-tol), np.searchsorted(det, r+tol, side='right')
        idx = [i for i in range(lo, hi) if not used[i]]
        if idx:
            i = min(idx, key=lambda k: abs(det[k]-r)); used[i] = True; cocok[n] = True
    return cocok, used


def cocokkan(ref, det, tol):
    tp = int(pasangkan(ref, det, tol)[0].sum())
    return tp, len(det)-tp, len(ref)-tp


def metrik(tp, fp, fn):
    se  = tp/(tp+fn)*100 if tp+fn else 0.0
    ppv = tp/(tp+fp)*100 if tp+fp else 0.0
    f1  = 2*se*ppv/(se+ppv) if se+ppv else 0.0
    return se, ppv, f1


def muat_rekaman(folder, rec):
    # Sinyal (mV), tabel anotasi detak (Sampel, Simbol), dan episode VF/VFL satu rekaman.
    x  = pd.read_csv(os.path.join(folder, 'rekaman', f'{rec}.csv'))['ECG_mV'].values.astype(float)
    an = baca_anotasi(os.path.join(folder, 'anotasi', f'{rec}_anotasi.csv'))
    return x, an[an['Simbol'].isin(BEAT_SYMBOLS)], segmen_vf(an)


def batasi_protokol(ref, det, vf, tol, protokol):
    # Protokol EC57: hanya penilaiannya yang dibatasi (deteksi tetap memproses seluruh rekaman);
    # deteksi di tepi jendela penilaian diberi kelonggaran toleransi.
    if protokol != 'ec57': return ref, det
    ref = ref[(ref >= 300*app.FS) & ~dalam_segmen(ref, vf)]
    det = det[(det >= 300*app.FS - tol) & ~dalam_segmen(det, [(s0 - tol, s1 + tol) for s0, s1 in vf])]
    return ref, det


def baris_hasil(nama, protokol, rec, tp, fp, fn):
    se, ppv, f1 = metrik(tp, fp, fn)
    return dict(Konfigurasi=nama, Protokol=protokol, Rekaman=rec, Pacemaker=rec in PACED,
                Anotasi=tp+fn, Deteksi=tp+fp, TP=tp, FP=fp, FN=fn,
                Se=round(se, 2), PPV=round(ppv, 2), F1=round(f1, 2))


def ringkas_hasil(rows, nama, protokol):
    # Ringkasan gross (jumlah seluruh detak) dan rerata antar-rekaman untuk satu konfigurasi.
    df = pd.DataFrame([r for r in rows if r['Konfigurasi'] == nama])
    grup_list, keluar = [], []
    if 'semua' in protokol:
        d = df[df.Protokol == 'semua']; t = d[~d.Pacemaker]
        grup_list += [(f'Semua: {len(d)} rekaman', d), (f'Semua: {len(t)} rekaman tanpa pacemaker', t)]
    if 'ec57' in protokol:
        d = df[df.Protokol == 'ec57']
        grup_list += [(f'EC57: {len(d)} rekaman, tanpa VF/VFL, mulai menit ke-5', d)]
    for grup, d in grup_list:
        if not len(d): continue
        tp, fp, fn = d.TP.sum(), d.FP.sum(), d.FN.sum()
        se, ppv, f1 = metrik(tp, fp, fn)
        keluar.append({'Konfigurasi': nama, 'Kelompok': grup, 'TP': tp, 'FP': fp, 'FN': fn,
                       'Se gross (%)': round(se, 2), 'PPV gross (%)': round(ppv, 2), 'F1 gross (%)': round(f1, 2),
                       'Se rerata (%)': round(d.Se.mean(), 2), 'Se SD': round(d.Se.std(), 2),
                       'PPV rerata (%)': round(d.PPV.mean(), 2), 'PPV SD': round(d.PPV.std(), 2),
                       'F1 rerata (%)': round(d.F1.mean(), 2), 'F1 SD': round(d.F1.std(), 2)})
    return keluar


def simpan_excel(path, ringkas, rows, jendela=0, toleransi=0.150, kesalahan=None):
    param = pd.DataFrame([
        ('Jendela pemrosesan (dtk, 0 = utuh)', jendela), ('Toleransi (ms)', toleransi*1000),
        ('FS (Hz)', app.FS), ('Simbol detak', ''.join(sorted(BEAT_SYMBOLS))),
        ('Pembeda gelombang T', app.PT_TWAVE_REJECT), ('Search-back k', app.PT_SEARCHBACK_K),
        ('Inisialisasi SPKI/NPKI (dtk)', app.PT_INIT_SEC)], columns=['Parameter', 'Nilai'])
    with pd.ExcelWriter(path, engine='openpyxl') as w:
        pd.DataFrame(ringkas).to_excel(w, sheet_name='Ringkasan', index=False)
        pd.DataFrame(rows).to_excel(w, sheet_name='Per_Rekaman', index=False)
        if kesalahan is not None: kesalahan.to_excel(w, sheet_name='Kesalahan', index=False)
        param.to_excel(w, sheet_name='Parameter', index=False)


def main():
    ap = argparse.ArgumentParser()
    here = os.path.dirname(os.path.abspath(__file__))
    data_default = next((p for p in (os.path.join(here, 'MITBIH_CSV'), os.path.join(here, '..', 'MITBIH_CSV'),
                                   os.path.join(here, '..', 'data', 'MITBIH_CSV'))
                         if os.path.isdir(p)), 'MITBIH_CSV')
    ap.add_argument('--data', default=data_default)
    ap.add_argument('--mode', choices=['adaptif', 'tetap', 'keduanya'], default='keduanya')
    ap.add_argument('--jendela', type=float, default=0, help='detik; 0 = rekaman utuh')
    ap.add_argument('--toleransi', type=float, default=0.150, help='detik (default 0,150)')
    ap.add_argument('--faktor', type=float, nargs='*', default=None,
                    help='daftar PT_THR_FACTOR untuk mode tetap (analisis sensitivitas)')
    ap.add_argument('--protokol', choices=['semua', 'ec57', 'keduanya'], default='keduanya',
                    help="semua = 48 rekaman penuh; ec57 = tanpa rekaman pacemaker, tanpa episode VF/VFL, "
                         "penilaian mulai detik ke-300 (5 menit pertama = periode belajar)")
    ap.add_argument('--keluaran', default='hasil_evaluasi_mitbih.xlsx')
    a = ap.parse_args()

    files = sorted(glob.glob(os.path.join(a.data, 'rekaman', '*.csv')))
    if not files: sys.exit(f'Tidak ada rekaman di {a.data}/rekaman')
    tol = int(round(a.toleransi*app.FS))
    den = app.Denoiser()

    konfigurasi = []
    if a.mode in ('adaptif', 'keduanya'): konfigurasi.append(('adaptif', None))
    if a.mode in ('tetap', 'keduanya'):
        for fk in (a.faktor or [app.PT_THR_FACTOR]): konfigurasi.append(('tetap', fk))

    data = {}
    for f in files:
        rec = os.path.splitext(os.path.basename(f))[0]
        x, an, vf = muat_rekaman(a.data, rec)
        data[rec] = (x, an['Sampel'].values.astype(int), vf)

    protokol = ['semua', 'ec57'] if a.protokol == 'keduanya' else [a.protokol]

    rows, ringkas = [], []
    for mode, fk in konfigurasi:
        nama = mode if fk is None else f'tetap_{fk:g}'
        if fk is not None: app.PT_THR_FACTOR = fk
        pt = app.PanTompkins(mode=mode)
        for rec, (x, ref_all, vf) in data.items():
            det_all = deteksi(x, pt, den, a.jendela)   # algoritma selalu memproses seluruh rekaman
            for pr in protokol:
                if pr == 'ec57' and rec in PACED: continue
                ref, det = batasi_protokol(ref_all, det_all, vf, tol, pr)
                tp, fp, fn = cocokkan(ref, det, tol)
                rows.append(baris_hasil(nama, pr, rec, tp, fp, fn))
                se, ppv, f1 = metrik(tp, fp, fn)
                print(f'{nama:10s} {pr:5s} {rec}  Se={se:6.2f}  PPV={ppv:6.2f}  F1={f1:6.2f}', flush=True)
        ringkas += ringkas_hasil(rows, nama, protokol)

    rk = pd.DataFrame(ringkas)
    simpan_excel(a.keluaran, ringkas, rows, a.jendela, a.toleransi)
    print('\n' + rk.to_string(index=False))
    print(f'\nTersimpan: {a.keluaran}')


if __name__ == '__main__':
    main()
