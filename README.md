# Higher Than Ever Multimedia (HTE) - MCR Dashboard

**Versi:** 2.1
**Sistem Operasi:** Windows (direkomendasikan Windows 10/11 atau Windows Server)
**Bahasa Pemrograman:** Python 3, HTML5, Vanilla JavaScript, CSS3

Aplikasi **MCR Dashboard** adalah sebuah sistem pemantauan (*monitoring*) dan kendali (*control*) terpusat yang dirancang khusus untuk ekosistem *Master Control Room* (MCR). Aplikasi ini menggabungkan fitur pembacaan jaringan SNMP, pembacaan resource hardware (PC Agent), pengontrolan perangkat *broadcasting*, dan akses lokal (NAS) menjadi satu antarmuka Web interaktif yang modern, estetik, dan *realtime*.

---

## 🚀 Spesifikasi Teknis

### 1. Arsitektur Backend (Server)
- **File Utama:** `server_obs.py` dan `_backend.py`
- **Metode Komunikasi:** HTTP Polling JSON REST API (`/data`, `/api/config`, dll)
- **Kecepatan Proses (Tick Rate):** 0.5 Detik (Super responsif)
- **Pengambilan Data (Data Fetching):** 
  - Jaringan WAN/Router: Membaca trafik melalui protokol **SNMP v3** (`snmpwalk.exe`).
  - Broadcast Devices: Melakukan ICMP/Ping beruntun dengan status latensi.
  - PC MCR: Menerima data metrik hardware melalui koneksi dari masing-masing PC Agent.
- **Konfigurasi:** Semua konfigurasi perangkat keras (IP, Mac, Nama, Grup) disimpan dalam file `server_config.json`.

### 2. Arsitektur PC Agent (Client)
- **File Utama:** `mcr_agent.py`
- **Dependencies:** `psutil`, `wmi`, `nvidia-smi`
- **Cara Kerja:** Berjalan di *background* setiap PC *client*. Menarik informasi metrik (CPU, GPU, Suhu Core, RAM, Net Speed) setiap 0.5 detik tanpa memblokir sistem, lalu menyajikannya ke server MCR.
- **Deteksi Otomatis:** Agent memiliki deteksi *software broadcasting* (vMix, Resolume, OBS, Premiere, dsb) untuk melihat berapa persen pemakaian memori dari software tersebut secara spesifik.

### 3. Arsitektur Frontend (Web UI)
- **Tema & Visual:** Desain antarmuka *Dark Mode* dan *Light Mode* berbasis "Glassmorphism" yang bersih tanpa menggunakan *framework* berat (Vanilla CSS).
- **Grafik Animasi:** Menggunakan HTML5 `<canvas>` yang menggunakan teknik *DOM diffing* serta `requestAnimationFrame` untuk memastikan pergerakan grafik riwayat (History Graph) mulus di 60 FPS tanpa kedipan (*flicker*).

---

## 🌟 Fitur Utama

### 1. 📊 Live Dashboard & Dynamic Island
Layar utama yang merangkum keseluruhan performa sistem jaringan dan server.
- **Summary Dropdown:** Kartu statistik dapat di-klik untuk membuka *dropdown* melayang guna memeriksa ringkasan detail perangkat yang terhubung (Siapa yang sedang aktif/mati, dan berapa traffic kecepatannya).
- **Dynamic Island (Pop-up):** Seluruh notifikasi kritis (seperti perangkat yang putus koneksi atau CPU *overheat*) akan muncul dari atas layar bergaya modern tanpa menghalangi pandangan ruang utama.

### 2. 🖥️ System Monitor
Menampilkan daftar penuh komputer MCR, Blackmagic/Broadcast Device, serta trafik WAN/Internet secara spesifik.
- **Accordion Graphs:** Setiap komponen Hardware (CPU, RAM, GPU, PING) jika diklik akan memunculkan grafik pergerakan yang dinamis.
- **Critical Alerts:** Status akan otomatis berubah merah menyala dan berbunyi (beep) jika terdeteksi penggunaan RAM/CPU di atas 90% atau PC mati mendadak.

### 3. 🕹️ System Control
- **ATEM Switcher Routing:** Dapat melakukan *routing* dan penggantian input secara remote langsung dari web jika terintegrasi dengan Blackmagic ATEM.
- **PC Power Control:** Dapat mematikan PC (*Shutdown*) atau menyalakan PC dalam kondisi mati total (*Wake-On-LAN*) hanya dengan satu klik!

### 4. 📁 NAS Browser & File Log
Penyimpanan lokal (`S:\` drive) dapat ditelusuri via Web, tidak perlu lagi membuka *File Explorer* Windows!
- **Grid / List View:** Tampilan *Thumbnail* untuk foto.
- **Upload & Download:** Pengguna dapat memindahkan *file* dari perangkatnya ke dalam *server* NAS lewat jaringan.
- **Search Engine:** Filter pencarian *file* tanpa memuat ulang (reload) halaman.
- **Audit / Access Log:** Terdapat halaman khusus (Riwayat Akses) yang mencatat IP mana yang telah membuka direktori, men-download, atau mengubah file di dalam NAS.

### 5. ⚙️ Device Manager (CMS)
Jika ingin menambahkan Komputer baru atau merubah alamat IP PC, Anda tidak perlu membuka *source code*. Semuanya sudah tersedia di halaman **Device Manager** dengan fitur "Edit/Add/Delete".

### 6. 🌐 Multi-Bahasa
Mendukung perpindahan antarmuka web ke dalam Bahasa Indonesia (ID) dan Bahasa Inggris (EN) secara spontan hanya dengan satu tombol klik.
