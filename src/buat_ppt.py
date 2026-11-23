from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN

def create_presentation():
    prs = Presentation()
    
    # Set ukuran layar ke 16:9 (Widescreen)
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    
    # Warna
    COLOR_TITLE = RGBColor(0, 51, 102)  # Biru Gelap
    COLOR_TEXT = RGBColor(51, 51, 51)   # Hitam Keabu-abuan

    # --- FUNGSI BANTU ---
    def add_slide(title, content_list, is_two_cols=False):
        slide = prs.slides.add_slide(prs.slide_layouts[6]) # Layout kosong
        
        # Tambah Judul
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(12), Inches(1))
        tf = title_box.text_frame
        p = tf.add_paragraph()
        p.text = title
        p.font.bold = True
        p.font.size = Pt(28)
        p.font.color.rgb = COLOR_TITLE
        
        # Tambah Konten
        if not is_two_cols:
            body_box = slide.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(12), Inches(5.5))
            tf = body_box.text_frame
            tf.word_wrap = True
            for text in content_list:
                p = tf.add_paragraph()
                p.text = text
                p.font.size = Pt(18)
                p.font.color.rgb = COLOR_TEXT
                p.space_after = Pt(10)
        else:
            # Kolom Kiri
            box_left = slide.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(5.8), Inches(5.5))
            tf_left = box_left.text_frame
            tf_left.word_wrap = True
            for text in content_list[0]:
                p = tf_left.add_paragraph()
                p.text = text
                p.font.size = Pt(18)
                p.font.color.rgb = COLOR_TEXT
                p.space_after = Pt(10)
                
            # Kolom Kanan
            box_right = slide.shapes.add_textbox(Inches(6.8), Inches(1.5), Inches(5.8), Inches(5.5))
            tf_right = box_right.text_frame
            tf_right.word_wrap = True
            for text in content_list[1]:
                p = tf_right.add_paragraph()
                p.text = text
                p.font.size = Pt(18)
                p.font.color.rgb = COLOR_TEXT
                p.space_after = Pt(10)
        return slide

    # --- SLIDE 1: JUDUL ---
    slide1 = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide1.shapes.add_textbox(Inches(1), Inches(2), Inches(11.3), Inches(4))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.add_paragraph()
    p.text = "PERFORMA ALGORITMA PAN-TOMPKINS DAN ANALISIS HRV UNTUK EXPLAINABLE AI (XAI) DIAGNOSA KESEHATAN JANTUNG PADA SISTEM MONITORING ELEKTROKARDIOGRAM PORTABLE"
    p.font.size = Pt(24)
    p.font.bold = True
    p.font.color.rgb = COLOR_TITLE
    p.alignment = PP_ALIGN.CENTER
    
    p2 = tf.add_paragraph()
    p2.text = "\nItem 02 — Simulasi Core Algoritma/Method\nWhite Presentation\n\nYusuf Toro | 2305100074\nTeknik Elektro • Universitas Negeri Semarang\n2026"
    p2.font.size = Pt(18)
    p2.font.color.rgb = COLOR_TEXT
    p2.alignment = PP_ALIGN.CENTER

    # --- SLIDE 2: LATAR BELAKANG & GAP ---
    add_slide("LATAR BELAKANG & RESEARCH GAP", [
        ["Latar Belakang:\n- Penyakit kardiovaskular: pembunuh tertinggi global (20,5 juta kematian pada 2021).\n- Pemantauan EKG dini sangat krusial.\n- Sistem sebelumnya berbasis DNN (Black-box) yang sulit dijelaskan alasannya."],
        ["Tiga Celah Penelitian:\n1. Implementasi: Belum ada evaluasi Pan-Tompkins real-time di ESP32.\n2. Interpretabilitas: Belum ada XAI berbasis aturan yang ringan.\n3. Definisi Ambang: Pemisahan literatur klinis dengan ambang sistem."]
    ], is_two_cols=True)

    # --- SLIDE 3: ARSITEKTUR ---
    add_slide("ARSITEKTUR SISTEM I-ECG", [
        "Alur Akuisisi & Pemrosesan:",
        "Elektroda (RA, LA, RL) ➔ AD8232 (Analog front-end) ➔ ADS1115 (ADC 16-bit) ➔ ESP32 (I2C/USB serial) ➔ Python GUI",
        "\nPipeline di Python:",
        "1. Denoising (Notch, Bandpass, Moving Average, Wavelet)",
        "2. Pan-Tompkins (Deteksi QRS, refinement puncak R)",
        "3. HRV (Ekstraksi fitur domain waktu)",
        "4. XAI (Skor aturan, flag, narasi penjelasan)"
    ])

    # --- SLIDE 4: PIPELINE ---
    add_slide("PIPELINE ALGORITMA", [
        "TAHAP 1: DENOISING (Tya Rizsfa Dhemika)",
        "Raw ➔ Notch 50 Hz ➔ Bandpass 0.5-40 Hz ➔ Moving Average ➔ Wavelet db4\n",
        "TAHAP 2: PAN-TOMPKINS (Fokus Toro)",
        "Diferensiasi ➔ Pengkuadratan ➔ Moving-window Integration ➔ Adaptive Threshold ➔ Peak Refinement\n",
        "TAHAP 3: HRV + XAI (Fokus Toro)",
        "Ekstraksi HRV ➔ Skor kriteria ➔ Flag peringatan ➔ Label & Narasi alasan"
    ])

    # --- SLIDE 5: PAN-TOMPKINS ---
    add_slide("ALGORITMA PAN-TOMPKINS", [
        "Parameter: fs = 360 Hz | Refractory period = 200 ms (72 sampel)",
        "1. Filter Diferensial: Menonjolkan kemiringan QRS.",
        "2. Pengkuadratan: Membuat nilai non-negatif & kontras.",
        "3. Moving-window Integration: N = 54 sampel (~150 ms).",
        "4. Adaptive Thresholding: θ = 0.05 max(y_intg).",
        "5. Peak Refinement: Mencari titik absolut tertinggi (±50 ms).",
        "\nTujuan: Mencegah deteksi ganda dan menemukan titik puncak R secara presisi."
    ])

    # --- SLIDE 6: HRV ---
    add_slide("FITUR HRV DOMAIN WAKTU", [
        "• HR: Heart Rate (bpm)",
        "• Mean RR: Rata-rata interval antar puncak R (ms)",
        "• SDNN: Simpangan baku interval NN (ms)",
        "• RMSSD: Akar rata-rata kuadrat selisih RR berurutan (ms)",
        "• pNN50: Persentase selisih RR berurutan > 50 ms",
        "• CV/Regularitas: Rasio SDNN/Mean RR",
        "\nDUAL-WINDOW ANALYSIS:",
        "- 60 detik (Ultra-short-term): Pemantauan awal.",
        "- 300 detik (Short-term): Analisis utama sesuai standar Task Force ESC/NASPE 1996."
    ])

    # --- SLIDE 7: XAI ---
    add_slide("SISTEM XAI BERBASIS ATURAN", [
        ["SKOR KESESUAIAN:\n1. HR 60-100 bpm\n2. SDNN > 40 ms\n3. RMSSD > 30 ms\n4. Regularitas > 85%\n\n(Skor = Jumlah kriteria / 4 × 100%)"],
        ["FLAG PEMANTAUAN:\n- HR > 100 bpm: Takikardia\n- HR < 60 bpm: Bradikardia\n- SDNN < 20 ms: HRV rendah\n- Reg < 75%: Irama tidak teratur\n\n(Flag mengalahkan skor. Jika ada flag, label langsung 'Peringatan Awal')."]
    ], is_two_cols=True)

    # --- SLIDE 8: HASIL ---
    add_slide("HASIL AWAL & TARGET VALIDASI", [
        ["Status Implementasi:\n✔ Akuisisi EKG (ESP32 + AD8232 + ADS1115)\n✔ Dashboard Python & GUI\n✔ Deteksi R-peak & Ekstraksi HRV\n✔ Rule-based XAI dengan narasi\n✔ Mode playback dataset & real-time\n\nRepositori: github.com/ysftr411/I-ECG-UNNES-2026"],
        ["Target Performa (Mengacu Hamilton & Tompkins 1986):\n- Sensitivity (Se) ≥ 99%\n- Positive Predictive Value (PPV) ≥ 99%\n- F1-score ≥ 99%\n\nValidasi terhadap anotasi rujukan MIT-BIH Arrhythmia Database."]
    ], is_two_cols=True)

    # --- SLIDE 9: PENUTUP ---
    add_slide("KESIMPULAN & RENCANA SELANJUTNYA", [
        "Kesimpulan:",
        "1. Sistem I-ECG berhasil diintegrasikan (Hardware & Software).",
        "2. Algoritma Pan-Tompkins berjalan mendeteksi puncak R.",
        "3. Fitur HRV dihitung pada jendela 60s dan 300s.",
        "4. XAI berbasis aturan menyajikan skor, flag, dan alasan transparan.",
        "\nRencana (Item 03): Desain Wiring/Circuit PDF, Flowchart Prinsip Kerja, Dokumentasi Pengujian.",
        "\nTerima kasih.\nWassalamu'alaikum warahmatullahi wabarakatuh."
    ])

    # Simpan file
    prs.save('Presentasi_I-ECG_Toro.pptx')
    print("✅ Berhasil! File 'Presentasi_I-ECG_Toro.pptx' telah dibuat.")

if __name__ == '__main__':
    create_presentation()