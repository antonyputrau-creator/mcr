"""
MCR PC Agent v2.0
Jalankan di setiap PC yang ingin dimonitor.
Mengirim data CPU, RAM, GPU (multi), NET, dan daftar aplikasi ke MCR Server.

Requirements:
    pip install psutil wmi
"""

import http.server
import json
import time
import threading
import socket
import subprocess
import sys

try:
    import psutil
except ImportError:
    print("[ERROR] psutil belum terinstall. Jalankan: pip install psutil")
    sys.exit(1)

# CONFIG
AGENT_PORT  = 8081
AGENT_NAME  = socket.gethostname()
UPDATE_SEC  = 2
MAX_PROCS   = 15

# Try OpenHardwareMonitor WMI
try:
    import wmi
    _WMI = wmi.WMI(namespace="root\\OpenHardwareMonitor")
    _USE_OHM = True
    print("[INFO] OpenHardwareMonitor WMI: OK")
except Exception:
    _USE_OHM = False
    print("[INFO] OpenHardwareMonitor tidak tersedia.")

# Try nvidia-smi
try:
    subprocess.check_output(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader,nounits"],
                            timeout=3, stderr=subprocess.DEVNULL)
    _HAS_NVIDIA = True
    print("[INFO] nvidia-smi: OK")
except Exception:
    _HAS_NVIDIA = False
    print("[INFO] nvidia-smi tidak tersedia.")

_state = {}
_state_lock = threading.Lock()
_net_prev = psutil.net_io_counters()
_net_prev_time = time.time()


def get_gpu_data():
    gpus = []
    if _HAS_NVIDIA:
        try:
            out = subprocess.check_output(
                ["nvidia-smi",
                 "--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total",
                 "--format=csv,noheader,nounits"],
                timeout=3, stderr=subprocess.DEVNULL
            )
            for line in out.decode().strip().splitlines():
                parts = [x.strip() for x in line.split(",")]
                if len(parts) >= 5:
                    name, temp, load, mem_used, mem_total = parts[:5]
                    try:
                        mem_pct = round(int(mem_used) / int(mem_total) * 100, 1)
                    except Exception:
                        mem_pct = 0
                    gpus.append({"name": name, "temp": temp + "C",
                                 "load": load + "%", "mem": mem_used + "/" + mem_total + " MB"})
        except Exception:
            pass
    if not gpus and _USE_OHM:
        try:
            hw_names = {h.Identifier: h.Name for h in _WMI.Hardware() if "GPU" in h.HardwareType}
            sensors  = _WMI.Sensor()
            for hid, hname in hw_names.items():
                temp = next((s.Value for s in sensors if hid in s.Identifier and "Temperature" in s.SensorType and "GPU Core" in s.Name), None)
                load = next((s.Value for s in sensors if hid in s.Identifier and "Load" in s.SensorType and "GPU Core" in s.Name), None)
                mem  = next((s.Value for s in sensors if hid in s.Identifier and "GPU Memory Used" in s.Name), None)
                gpus.append({"name": hname,
                             "temp": (str(round(temp)) + "C") if temp is not None else "--",
                             "load": (str(round(load)) + "%") if load is not None else "--",
                             "mem":  (str(round(mem))  + " MB") if mem is not None else "--"})
        except Exception:
            pass
    if not gpus:
        gpus = [{"name": "GPU (data N/A)", "temp": "--", "load": "--", "mem": "--"}]
    return gpus


def get_top_apps():
    procs = []
    try:
        for p in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_info']):
            try:
                info = p.info
                mem_mb = info['memory_info'].rss / 1024 / 1024 if info['memory_info'] else 0
                procs.append({"name": info['name'], "cpu": str(round(info['cpu_percent'], 1)) + "%", "ram": str(round(mem_mb)) + " MB"})
            except Exception:
                pass
        procs.sort(key=lambda x: float(x['cpu'].replace('%', '')), reverse=True)
    except Exception:
        pass
    return procs[:MAX_PROCS]


def get_net_speed():
    global _net_prev, _net_prev_time
    try:
        curr  = psutil.net_io_counters()
        now   = time.time()
        dt    = now - _net_prev_time
        down_raw = max(0, (curr.bytes_recv - _net_prev.bytes_recv) / dt) if dt > 0 else 0
        up_raw   = max(0, (curr.bytes_sent - _net_prev.bytes_sent) / dt) if dt > 0 else 0
        _net_prev = curr; _net_prev_time = now
        return down_raw, up_raw
    except Exception:
        return 0, 0


def fmt_speed(bps):
    if bps >= 1e9: return str(round(bps/1e9, 2)) + " Gbps"
    if bps >= 1e6: return str(round(bps/1e6, 1)) + " Mbps"
    if bps >= 1e3: return str(round(bps/1e3, 1)) + " Kbps"
    return str(round(bps)) + " bps"


def collect():
    psutil.cpu_percent(interval=None)
    time.sleep(1)
    while True:
        try:
            cpu_pct  = psutil.cpu_percent(interval=None)
            cpu_freq = psutil.cpu_freq()
            cpu_ghz  = (str(round(cpu_freq.current/1000, 2)) + " GHz") if cpu_freq else "-- GHz"
            ram      = psutil.virtual_memory()
            ram_str  = str(round(ram.used/1024**3, 1)) + "/" + str(round(ram.total/1024**3, 1)) + " GB (" + str(round(ram.percent, 1)) + "%)"
            down_raw, up_raw = get_net_speed()
            net_str  = "D: " + fmt_speed(down_raw) + " | U: " + fmt_speed(up_raw)
            gpus = get_gpu_data()
            apps = get_top_apps()
            data = {
                "hostname": AGENT_NAME,
                "cpu":      str(round(cpu_pct, 1)) + "%",
                "cpu_ghz":  cpu_ghz,
                "ram":      ram_str,
                "gpu":      gpus[0]["name"] if gpus else "--",
                "gpus":     gpus,
                "apps":     apps,
                "net":      net_str,
                "down_raw": down_raw,
                "up_raw":   up_raw,
                "timestamp": time.time()
            }
            with _state_lock:
                _state.update(data)
        except Exception as e:
            print("[COLLECT ERROR]", e)
        time.sleep(UPDATE_SEC)


class AgentHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass
    def do_GET(self):
        if self.path in ('/stats', '/data', '/'):
            with _state_lock:
                body = json.dumps(_state, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404); self.end_headers()


def main():
    print("=" * 50)
    print("  MCR PC AGENT v2.0  --  " + AGENT_NAME)
    print("  Port : " + str(AGENT_PORT))
    print("  URL  : http://localhost:" + str(AGENT_PORT) + "/stats")
    print("=" * 50)
    t = threading.Thread(target=collect, daemon=True)
    t.start()
    print("[INFO] Collector started. HTTP server listening on port " + str(AGENT_PORT) + " ...")
    server = http.server.HTTPServer(('0.0.0.0', AGENT_PORT), AgentHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("[INFO] Agent dihentikan.")


if __name__ == '__main__':
    main()
