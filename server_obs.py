import asyncio
import json
import os
import re
import socket
import struct
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from http.server import HTTPServer, BaseHTTPRequestHandler
from pysnmp.hlapi.asyncio import get_cmd, SnmpEngine, UsmUserData, usmHMACSHAAuthProtocol, usmAesCfb128Protocol, UdpTransportTarget, ContextData, ObjectType, ObjectIdentity

MCR_NAME    = "Higher Than Ever Multimedia"
MCR_VERSION = "2.0.0"
SERVER_IP   = "192.168.223.12"
SERVER_HOST = "0.0.0.0"
SERVER_PORT = 8080
AGENT_PORT  = 8081
MAX_HISTORY = 60

LOGO_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.png")
NAS_ROOT  = "S:\\"

import json
import os
import time

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server_config.json")

def load_config():
    global DEVICES, PC_MAC_ADDRESSES, ATEM_SWITCHERS
    default_config = {
        "DEVICES": {
            "WAN": {
                "GOOGLE DNS":     {"ip": "8.8.8.8",           "type": "INTERNET"},
                "YOUTUBE":        {"ip": "youtube.com",        "type": "INTERNET"},
                "RUIJIE RG209GC": {"ip": "192.168.223.1",     "type": "ROUTER"},
                "MIKROTIK RB750": {"ip": "10.10.88.1",        "type": "ROUTER"},
                "HSP":            {"ip": "192.168.71.1",       "type": "WAN"},
                "IFORTE":         {"ip": "103.182.201.202",    "type": "WAN"},
            },
            "PC": {
                "MAC MINI CG 1": {"ip": "192.168.223.151", "role": "CG"},
                "CG 2":          {"ip": "192.168.223.64",  "role": "CG"},
                "RESOLUME-PC":   {"ip": "192.168.223.113", "role": "RESOLUME"},
                "DIRECTOR":      {"ip": "192.168.223.120", "role": "DIRECTOR"},
                "STREAMING":     {"ip": "192.168.223.14",  "role": "STREAMING"},
            },
            "DEVICE": {
                "TELEVISION HD":     {"ip": "192.168.223.102", "type": "DISPLAY"},
                "CONSTELLATION 4K":  {"ip": "192.168.223.200", "type": "BLACKMAGIC"},
                "ATEM MINI PRO ISO": {"ip": "192.168.223.11",  "type": "ATEM"},
                "STREAM ENCODER":    {"ip": "192.168.223.21",  "type": "ENCODER"},
            }
        },
        "PC_MAC_ADDRESSES": {
            "192.168.223.14":  "7C-10-C9-1E-09-1B",
            "192.168.223.113": "DC-EA-E7-2C-EB-EE",
            "192.168.223.151": "",
            "192.168.223.64":  "",
            "192.168.223.120": "",
        },
        "ATEM_SWITCHERS": {
            "ATEM MINI PRO ISO": {
                "ip": "192.168.223.11", "port": 9910, "me_count": 1,
                "sources": {0:"Black", 1:"HDMI 1", 2:"HDMI 2", 3:"HDMI 3", 4:"HDMI 4", 1000:"Color Bars", 2001:"Color 1", 2002:"Color 2", 3010:"Media Player 1"}
            },
            "ATEM CONSTELLATION 4K": {
                "ip": "192.168.223.200", "port": 9910, "me_count": 4,
                "sources": {0:"Black", 1:"Input 1", 2:"Input 2", 3:"Input 3", 4:"Input 4", 5:"Input 5", 6:"Input 6", 7:"Input 7", 8:"Input 8", 9:"Input 9", 10:"Input 10", 11:"Input 11", 12:"Input 12", 13:"Input 13", 14:"Input 14", 15:"Input 15", 16:"Input 16", 1000:"Color Bars", 2001:"Color 1", 2002:"Color 2", 3010:"Media Player 1", 3020:"Media Player 2"}
            }
        }
    }
    
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                DEVICES = data.get("DEVICES", default_config["DEVICES"])
                PC_MAC_ADDRESSES = data.get("PC_MAC_ADDRESSES", default_config["PC_MAC_ADDRESSES"])
                ATEM_SWITCHERS = data.get("ATEM_SWITCHERS", default_config["ATEM_SWITCHERS"])
                return
        except Exception as e:
            print(f"[CONFIG ERROR] Failed to load config: {e}. Using defaults.")
    
    DEVICES = default_config["DEVICES"]
    PC_MAC_ADDRESSES = default_config["PC_MAC_ADDRESSES"]
    ATEM_SWITCHERS = default_config["ATEM_SWITCHERS"]
    save_config({"DEVICES": DEVICES, "PC_MAC_ADDRESSES": PC_MAC_ADDRESSES, "ATEM_SWITCHERS": ATEM_SWITCHERS})

def save_config(config_data):
    global DEVICES, PC_MAC_ADDRESSES, ATEM_SWITCHERS
    if os.path.exists(CONFIG_FILE):
        import shutil
        shutil.copy2(CONFIG_FILE, CONFIG_FILE + ".bak")
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config_data, f, indent=4)
        DEVICES = config_data.get("DEVICES", DEVICES)
        PC_MAC_ADDRESSES = config_data.get("PC_MAC_ADDRESSES", PC_MAC_ADDRESSES)
        ATEM_SWITCHERS = config_data.get("ATEM_SWITCHERS", ATEM_SWITCHERS)
        return True
    except Exception as e:
        print(f"[CONFIG ERROR] Failed to save: {e}")
        return False

# Initialize globals
DEVICES = {}
PC_MAC_ADDRESSES = {}
ATEM_SWITCHERS = {}
load_config()

state = {
    "server":  {"name": MCR_NAME, "ip": SERVER_IP, "version": MCR_VERSION, "status": "ONLINE", "timestamp": 0},
    "WAN": [], "PC": [], "DEVICE": [],
    "summary": {"total": 0, "online": 0, "offline": 0, "pc_total_down": 0, "pc_total_up": 0, "pc_total_net": "D: 0 Mbps | U: 0 Mbps"},
    "alerts": [],
}

ping_history = {}
cpu_history  = {}
ram_history  = {}
down_history = {}
up_history   = {}
ruijie_snmp_cache = {"wan0": {"in": 0, "out": 0, "time": 0}, "wan1": {"in": 0, "out": 0, "time": 0}, "wan2": {"in": 0, "out": 0, "time": 0}}
alert_state  = {}
control_log  = []

ALERT_CONFIG = {"offline_delay": 5, "cpu_warning": 75, "cpu_critical": 90, "ram_warning": 75, "ram_critical": 90, "repeat_delay": 30}

def push_history(hist_dict, key, value):
    if key not in hist_dict: hist_dict[key] = []
    hist_dict[key].append(value)
    if len(hist_dict[key]) > MAX_HISTORY:
        hist_dict[key].pop(0)
    return list(hist_dict[key])

def format_speed(bps):
    if bps >= 1_000_000_000: return f"{bps/1_000_000_000:.2f} Gbps"
    if bps >= 1_000_000:     return f"{bps/1_000_000:.1f} Mbps"
    if bps >= 1_000:         return f"{bps/1_000:.1f} Kbps"
    return f"{bps:.0f} bps"

def log_control(action, target, message, status):
    entry = {"timestamp": time.time(), "action": action, "target": target, "message": message, "status": "SUCCESS" if status else "FAILED"}
    control_log.insert(0, entry)
    if len(control_log) > 100: control_log.pop()
    print(f"[CONTROL] {action} -> {target} | {status}")

def send_wol(mac_address):
    try:
        mac_address = mac_address.replace("-", "").replace(":", "")
        if len(mac_address) != 12: return False
        packet = bytes.fromhex("FF" * 6 + mac_address * 16)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(packet, ("192.168.223.255", 9))
        sock.close()
        print(f"[WOL] Sent -> {mac_address}")
        return True
    except Exception as e:
        print(f"[WOL ERROR] {e}")
        return False

def shutdown_pc(ip):
    try:
        url = f"http://{ip}:8081/shutdown"
        urllib.request.urlopen(url, timeout=2)
        return True
    except Exception as e:
        print(f"[SHUTDOWN ERROR] {ip} -> {e}")
        return False

try:
    snmp_engine = SnmpEngine()
    ruijie_user = UsmUserData('media789', 'hte789789', 'hte789789', authProtocol=usmHMACSHAAuthProtocol, privProtocol=usmAesCfb128Protocol)
except Exception:
    snmp_engine = None
    ruijie_user = None

async def fetch_ruijie_snmp():
    async def get_oid(oid_str):
        try:
            cmd = [
                r"C:\MCR-SNMP\snmpwalk.exe",
                "-r:192.168.223.1", "-v:3",
                "-sn:Servermedia789789", "-ap:SHA", "-aw:Hte789789",
                "-pp:AES128", "-pw:Hte789789",
                f"-os:{oid_str}", f"-op:{oid_str}"
            ]
            process = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            stdout, _ = await process.communicate()
            text = stdout.decode("utf-8", errors="ignore")
            match = re.search(r'Value=\s*([0-9a-fA-FxX]+)', text)
            if match:
                val_str = match.group(1)
                if val_str.startswith(('0x', '0X')): return int(val_str, 16)
                else: return int(val_str)
        except Exception: pass
        return None

    wan_oids = {
        "wan0": {"in": ".1.3.6.1.2.1.31.1.1.1.6.8", "out": ".1.3.6.1.2.1.31.1.1.1.10.8"},
        "wan1": {"in": ".1.3.6.1.2.1.31.1.1.1.6.7", "out": ".1.3.6.1.2.1.31.1.1.1.10.7"},
        "wan2": {"in": ".1.3.6.1.2.1.31.1.1.1.6.6", "out": ".1.3.6.1.2.1.31.1.1.1.10.6"}
    }
    
    results = {"wan0": {"dl": 0, "ul": 0}, "wan1": {"dl": 0, "ul": 0}, "wan2": {"dl": 0, "ul": 0}, "cpu": "--%", "ram": "--%"}
    now = time.time()
    
    for wan, oids in wan_oids.items():
        v_in = await get_oid(oids["in"])
        v_out = await get_oid(oids["out"])
        
        if v_in is not None and v_out is not None:
            prev = ruijie_snmp_cache[wan]
            if prev["time"] > 0:
                dt = now - prev["time"]
                if dt > 0:
                    diff_in = v_in - prev["in"] if v_in >= prev["in"] else (18446744073709551615 - prev["in"]) + v_in
                    diff_out = v_out - prev["out"] if v_out >= prev["out"] else (18446744073709551615 - prev["out"]) + v_out
                    dl_mbps = round(((diff_in * 8) / dt) / 1_000_000, 2)
                    ul_mbps = round(((diff_out * 8) / dt) / 1_000_000, 2)
                    results[wan]["dl"] = dl_mbps
                    results[wan]["ul"] = ul_mbps
            ruijie_snmp_cache[wan] = {"in": v_in, "out": v_out, "time": now}
            
    return results

async def do_ping(category, name, ip):
    if not ip: return (category, name, ip, "NO IP", False, 150)
    try:
        process = await asyncio.create_subprocess_exec(
            "ping", "-n", "1", "-w", "300", ip,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        stdout, _ = await process.communicate()
        text  = stdout.decode("utf-8", errors="ignore")
        match = re.search(r"time[=<](\d+)ms", text, re.IGNORECASE)
        if match:
            ms = int(match.group(1))
            return (category, name, ip, f"{ms} ms", True, ms)
    except Exception: pass
    return (category, name, ip, "TIMEOUT", False, 150)

def fetch_pc_stats(ip):
    try:
        url     = f"http://{ip}:{AGENT_PORT}/stats"
        request = urllib.request.Request(url, headers={"User-Agent": "MCR-Information-System"})
        with urllib.request.urlopen(request, timeout=0.5) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception: return None

def atem_switch_source(ip, port, me_index, source_id):
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(3.0)
        session_prop = 0x53AB
        syn_body = b'\x01\x00\x00\x00\x00\x00\x00\x00'
        syn_len  = 12 + len(syn_body)
        b0 = (0x02 << 3) | ((syn_len >> 8) & 0x07)
        b1 = syn_len & 0xFF
        syn_pkt = struct.pack('>BBHHHHH', b0, b1, session_prop, 0, 0, 0, 0) + syn_body
        sock.sendto(syn_pkt, (ip, port))
        data, _ = sock.recvfrom(2048)
        if len(data) < 12:
            return False, "SYN-ACK too short"
        server_session = struct.unpack('>H', data[2:4])[0]
        server_pkt_id  = struct.unpack('>H', data[10:12])[0]
        ack_b0  = (0x10 << 3)
        ack_pkt = struct.pack('>BBHHHHH', ack_b0, 12, server_session, server_pkt_id, 0, 0, 1)
        sock.sendto(ack_pkt, (ip, port))
        sock.settimeout(0.25)
        last_srv_id = server_pkt_id
        my_pkt_id   = 1
        for _ in range(120):
            try:
                pkt, _ = sock.recvfrom(4096)
                if len(pkt) >= 12:
                    last_srv_id = struct.unpack('>H', pkt[10:12])[0]
                    my_pkt_id  += 1
                    ack_p = struct.pack('>BBHHHHH', ack_b0, 12, server_session, last_srv_id, 0, 0, my_pkt_id)
                    sock.sendto(ack_p, (ip, port))
            except socket.timeout: break
        cmd_name       = b'CPgI'
        cmd_data       = struct.pack('>BBH', me_index & 0xFF, 0, source_id & 0xFFFF)
        cmd_block_len  = 8 + len(cmd_data)
        cmd_block      = struct.pack('>HH', cmd_block_len, 0) + cmd_name + cmd_data
        my_pkt_id     += 1
        pkt_len        = 12 + len(cmd_block)
        cmd_b0         = (0x01 << 3) | ((pkt_len >> 8) & 0x07)
        cmd_b1         = pkt_len & 0xFF
        cmd_pkt        = struct.pack('>BBHHHHH', cmd_b0, cmd_b1, server_session, last_srv_id, 0, 0, my_pkt_id) + cmd_block
        sock.settimeout(2.0)
        sock.sendto(cmd_pkt, (ip, port))
        try: sock.recvfrom(1024)
        except socket.timeout: pass
        return True, "OK"
    except Exception as e:
        print(f"[ATEM ERROR] {ip}: {e}")
        return False, str(e)
    finally:
        if sock:
            try: sock.close()
            except: pass

def browse_nas(path):
    try:
        if not path: path = NAS_ROOT
        abs_path = os.path.abspath(path)
        nas_abs  = os.path.abspath(NAS_ROOT)
        if not abs_path.lower().startswith(nas_abs.lower()):
            return {"error": "Access denied", "path": path, "items": []}
        if not os.path.exists(abs_path):
            return {"error": "Path not found", "path": path, "items": []}
        if not os.path.isdir(abs_path):
            return {"error": "Not a directory", "path": path, "items": []}
        entries = []
        with os.scandir(abs_path) as it:
            entries = sorted(it, key=lambda e: (not e.is_dir(), e.name.lower()))
        items = []
        for entry in entries:
            try:
                stat = entry.stat()
                items.append({"name": entry.name, "path": entry.path, "is_dir": entry.is_dir(),
                               "size": stat.st_size if not entry.is_dir() else 0,
                               "modified": stat.st_mtime,
                               "modified_str": time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime))})
            except:
                items.append({"name": entry.name, "path": entry.path, "is_dir": entry.is_dir(), "size": 0, "modified": 0, "modified_str": ""})
        parent = str(os.path.dirname(abs_path))
        if abs_path.lower() == nas_abs.lower(): parent = None
        return {"path": abs_path, "parent": parent, "items": items, "count": len(items)}
    except Exception as e:
        return {"error": str(e), "path": path, "items": []}

def add_alert(level, alert_type, category, name, item, message):
    key = f"{alert_type}:{category}:{name}"
    now = time.time()
    prev = alert_state.get(key)
    if prev and now - prev.get("last_alert", 0) < ALERT_CONFIG["repeat_delay"]: return
    if key not in alert_state: alert_state[key] = {}
    alert_state[key]["last_alert"] = now
    alert = {"id": int(now*1000), "level": level, "type": alert_type, "category": category,
             "device": name, "ip": item.get("ip",""), "message": message, "timestamp": now}
    state["alerts"].insert(0, alert)
    state["alerts"] = state["alerts"][:200]
    print(f"[ALERT] {level} | {name} | {message}")

def process_alert(key, category, name, online, item):
    now = time.time()
    if key not in alert_state: alert_state[key] = {"offline_since": None, "offline_alert": False}
    current = alert_state[key]
    if not online:
        if current["offline_since"] is None: current["offline_since"] = now
        if now - current["offline_since"] >= ALERT_CONFIG["offline_delay"] and not current.get("offline_alert"):
            current["offline_alert"] = True
            add_alert("CRITICAL", "OFFLINE", category, name, item, f"{name} OFFLINE")
        return
    if current.get("offline_alert"):
        downtime = now - current["offline_since"] if current["offline_since"] else 0
        add_alert("RECOVERY", "RECOVERED", category, name, item, f"{name} RECOVERED setelah {downtime:.1f}s")
    current["offline_since"] = None; current["offline_alert"] = False
    if category != "PC": return
    cpu = item.get("cpu_value", 0); ram = item.get("ram_value", 0)
    if   cpu >= ALERT_CONFIG["cpu_critical"]: add_alert("CRITICAL", "CPU", category, name, item, f"CPU {cpu:.1f}%")
    elif cpu >= ALERT_CONFIG["cpu_warning"]:  add_alert("WARNING",  "CPU", category, name, item, f"CPU tinggi {cpu:.1f}%")
    if   ram >= ALERT_CONFIG["ram_critical"]: add_alert("CRITICAL", "RAM", category, name, item, f"RAM {ram:.1f}%")
    elif ram >= ALERT_CONFIG["ram_warning"]:  add_alert("WARNING",  "RAM", category, name, item, f"RAM tinggi {ram:.1f}%")

async def monitor():
    global state
    print("[MONITOR] Started")
    while True:
        tasks = [do_ping(cat, name, cfg.get("ip","")) for cat, devs in DEVICES.items() for name, cfg in devs.items()]
        
        pc_ips = [cfg.get("ip","") for cat, devs in DEVICES.items() if cat == "PC" for name, cfg in devs.items() if cfg.get("ip","")]
        pc_stats_results = {}
        async def fetch_pc(ip):
            try: pc_stats_results[ip] = await asyncio.to_thread(fetch_pc_stats, ip)
            except: pc_stats_results[ip] = None

        ping_results, ruijie_data, _ = await asyncio.gather(
            asyncio.gather(*tasks),
            fetch_ruijie_snmp(),
            asyncio.gather(*(fetch_pc(ip) for ip in pc_ips))
        )
        
        
        new_state = {
            "server": {"name": MCR_NAME, "ip": SERVER_IP, "version": MCR_VERSION, "status": "ONLINE", "timestamp": time.time()},
            "WAN": [], "PC": [], "DEVICE": [],
            "summary": {"total": 0, "online": 0, "offline": 0, "pc_total_down": 0, "pc_total_up": 0, "pc_total_net": "D: 0 Mbps | U: 0 Mbps"},
            "alerts": state.get("alerts", []),
        }
        total_down = 0; total_up = 0
        for cat, name, ip, ping_value_str, online, time_ms in ping_results:
            key = f"{cat}:{name}"
            
            ping_hist = push_history(ping_history, key, 0)
            if online: ping_hist[-1] = time_ms
            
            item = {"name": name, "ip": ip, "online": online, "ping": ping_value_str, "ping_history": list(ping_hist)}
            
            # Inject Ruijie data if applicable
            if cat == "WAN" and "RUIJIE" in name.upper() and ruijie_data:
                item["wan_data"] = ruijie_data
                item["ping"] = f"{item['ping']} (W0: {ruijie_data['wan0']['dl']}Mbps / {ruijie_data['wan0']['ul']}Mbps)"
                item["cpu"] = ruijie_data.get("cpu", "--%")
                item["ram"] = ruijie_data.get("ram", "--%")
                item["cpu_value"] = 0
                item["ram_value"] = 0
                
            if cat == "PC":
                cpu_hist = push_history(cpu_history, key, 0); ram_hist = push_history(ram_history, key, 0)
                down_hist= push_history(down_history,key, 0); up_hist  = push_history(up_history,  key, 0)
                item.update({"agent":"OFFLINE","cpu":"--","cpu_ghz":"--","cpu_temp":"--","ram":"--","gpu":"--","net":"","cpu_value":0,"ram_value":0, "up_value":0, "down_value":0, "gpus":[], "apps":[]})
                if online:
                    stats = pc_stats_results.get(ip)
                    if stats:
                        item["agent"]="ONLINE"; item["cpu"]=stats.get("cpu","--%"); item["cpu_ghz"]=stats.get("cpu_ghz","-- GHz")
                        item["cpu_temp"]=stats.get("cpu_temp","--")
                        item["ram"]=stats.get("ram","--%"); item["gpu"]=stats.get("gpu","--")
                        item["gpus"]=stats.get("gpus",[]); item["apps"]=stats.get("apps",[])
                        try:    cv = float(str(stats.get("cpu","0")).replace("%",""))
                        except: cv = 0
                        rm = re.search(r"\((\d+(?:\.\d+)?)%\)", str(stats.get("ram","0")))
                        rv = float(rm.group(1)) if rm else 0
                        try:    db=float(stats.get("down_raw",0)); ub=float(stats.get("up_raw",0))
                        except: db=ub=0
                        total_down+=db; total_up+=ub; item["cpu_value"]=cv; item["ram_value"]=rv
                        item["down_value"]=db; item["up_value"]=ub
                        item["net"] = f"D: {format_speed(db)} | U: {format_speed(ub)}"
                        cpu_hist[-1]=cv; ram_hist[-1]=rv; down_hist[-1]=db/1_000_000; up_hist[-1]=ub/1_000_000
                    else:
                        item["agent"]="OFFLINE"; item["cpu"]="AGENT OFF"; item["ram"]="Jalankan Agent"
                item["cpu_history"]=cpu_hist; item["ram_history"]=ram_hist; item["down_history"]=down_hist; item["up_history"]=up_hist
                process_alert(key, cat, name, online, item)
            new_state[cat].append(item)
        all_devs = new_state["WAN"]+new_state["PC"]+new_state["DEVICE"]
        total    = len(all_devs); online_c = sum(1 for x in all_devs if x.get("online"))
        new_state["summary"].update({"total":total,"online":online_c,"offline":total-online_c,
            "pc_total_down":total_down,"pc_total_up":total_up,
            "pc_total_net":f"D: {format_speed(total_down)} | U: {format_speed(total_up)}"})
        state = new_state
        await asyncio.sleep(1)



HTML = r"""
<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Higher Than Ever Multimedia</title>
<link rel="icon" type="image/png" href="/logo.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
<style>
:root{
  --sb-w:248px;--tb-h:60px;
  --bg:#0b0c14;--sb-bg:#0f1020;--sb-border:rgba(255,255,255,0.06);
  --card:rgba(255,255,255,0.035);--card-hover:rgba(255,255,255,0.055);
  --border:rgba(255,255,255,0.08);
  --accent:#7c6dfa;--accent2:#00c9ff;
  --text:#e2e4f0;--muted:#6b6d82;
  --online:#22d87a;--offline:#ff4455;--warning:#ffad33;--blue:#4dabf7;
  --cpu:#ffd43b;--ram:#4dabf7;--down:#22d87a;--up:#ff7f5c;
}
body.light{
  --bg:#f0f2fa;--sb-bg:#fff;--sb-border:rgba(0,0,0,0.07);
  --card:rgba(255,255,255,0.85);--card-hover:rgba(255,255,255,1);
  --border:rgba(0,0,0,0.1);--text:#1a1c2e;--muted:#5a6080;
  --online:#16a34a;--offline:#dc2626;--warning:#d97706;
  --accent:#6050e0;--accent2:#0090c0;
}
*{box-sizing:border-box;margin:0;padding:0;}
html,body{width:100%;height:100%;font-family:'Inter',sans-serif;background:var(--bg);color:var(--text);overflow:hidden;}
.app{display:block;height:100vh;width:100vw;}

.glass-dropdown {
  position: absolute; top: 70px; left: 22px; width: 280px; 
  background: rgba(15,16,32,0.85); backdrop-filter: blur(24px); -webkit-backdrop-filter: blur(24px);
  border: 1px solid rgba(255,255,255,0.1); border-radius: 16px; 
  box-shadow: 0 20px 40px rgba(0,0,0,0.5), inset 0 1px 0 rgba(255,255,255,0.1);
  display: flex; flex-direction: column; overflow: hidden;
  opacity: 0; pointer-events: none; transform: translateY(-10px); transition: all 0.3s cubic-bezier(0.175,0.885,0.32,1.275); z-index: 9999;
}
.glass-dropdown.active { opacity: 1; pointer-events: auto; transform: translateY(0); }
body.light .glass-dropdown { background: rgba(255,255,255,0.85); border: 1px solid rgba(0,0,0,0.1); box-shadow: 0 20px 40px rgba(0,0,0,0.15), inset 0 1px 0 rgba(255,255,255,0.5); }

.sb-nav{padding:12px;overflow-y:auto;display:flex;flex-direction:column;gap:4px;max-height:60vh;}
.sb-nav::-webkit-scrollbar{width:3px;}
.sb-nav::-webkit-scrollbar-thumb{background:var(--border);}
.nav-item{display:flex;align-items:center;gap:12px;padding:10px 14px;border-radius:12px;font-size:12px;font-weight:700;cursor:pointer;color:var(--text);transition:all .2s;text-decoration:none;user-select:none;border:1px solid transparent;}
.nav-item:hover{background:rgba(255,255,255,0.06);}
body.light .nav-item:hover{background:rgba(0,0,0,0.04);}
.nav-item.active{background:linear-gradient(135deg,rgba(124,109,250,.2),rgba(0,201,255,.1));color:var(--accent);border-color:rgba(124,109,250,.3);box-shadow:0 4px 12px rgba(124,109,250,0.15);}
.nav-icon{font-size:16px;width:24px;text-align:center;flex-shrink:0;}
.nav-sub{display:flex;align-items:center;gap:8px;padding:8px 14px 8px 50px;border-radius:10px;font-size:11px;font-weight:600;cursor:pointer;color:var(--muted);transition:all .2s;text-decoration:none;user-select:none;}
.nav-sub:hover{background:rgba(255,255,255,0.04);color:var(--text);}
body.light .nav-sub:hover{background:rgba(0,0,0,0.03);color:var(--text);}
.nav-sub.active{color:var(--accent2);}
.nav-section{font-size:10px;font-weight:800;letter-spacing:1.5px;color:var(--muted);padding:14px 14px 6px;text-transform:uppercase;}
.nav-divider{height:1px;background:rgba(255,255,255,0.06);margin:6px 0;}
body.light .nav-divider{background:rgba(0,0,0,0.06);}
.sb-footer{padding:12px;border-top:1px solid rgba(255,255,255,0.06);background:rgba(0,0,0,0.1);}
body.light .sb-footer{border-top:1px solid rgba(0,0,0,0.06);background:rgba(0,0,0,0.02);}
.theme-toggle{display:flex;align-items:center;width:44px;height:24px;background:rgba(255,255,255,0.1);border-radius:12px;position:relative;cursor:pointer;transition:all .3s;}
body.light .theme-toggle{background:rgba(0,0,0,0.1);}
.theme-knob{position:absolute;top:2px;left:2px;width:20px;height:20px;background:#fff;border-radius:50%;transition:all .3s;}
body.light .theme-knob{left:22px;background:var(--accent);}
/* Fix expand button in light mode */
.expand-btn{background:rgba(0,0,0,0.08)!important;border:1px solid var(--border)!important;color:var(--text)!important;border-radius:6px;padding:2px 7px;cursor:pointer;font-size:11px;font-weight:800;flex-shrink:0;transition:all .15s;}
.expand-btn:hover{background:var(--accent)!important;color:#fff!important;border-color:var(--accent)!important;}
/* Monitor grid: prevent height stretching */
.device-grid{display:grid;grid-template-columns:repeat(auto-fill, minmax(220px, 1fr));gap:12px;align-items:start;}
.pc-grid{display:grid;grid-template-columns:repeat(auto-fill, minmax(360px, 1fr));gap:16px;align-items:start;}
.sys-status{display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:10px;background:var(--card);border:1px solid var(--border);margin-bottom:8px;}
.sys-dot{width:8px;height:8px;border-radius:50%;background:var(--online);box-shadow:0 0 10px var(--online);animation:blink 2s infinite;flex-shrink:0;}
@keyframes blink{0%,100%{opacity:1;}50%{opacity:.4;}}
.sys-label{font-size:11px;font-weight:700;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}

/* MAIN */
.main{flex:1;display:flex;flex-direction:column;min-width:0;height:100vh;overflow:hidden;}
.topbar{height:var(--tb-h);min-height:var(--tb-h);display:flex;align-items:center;justify-content:space-between;padding:0 22px;border-bottom:1px solid var(--border);background:rgba(11,12,20,.88);backdrop-filter:blur(20px);z-index:50;}
body.light .topbar{background:rgba(238,240,248,.92);}
.page-title{font-size:15px;font-weight:800;letter-spacing:.5px;}
.topbar-right{display:flex;align-items:center;gap:12px;}
.net-badge{font-family:'JetBrains Mono',monospace;font-size:11px;color:var(--muted);padding:4px 10px;background:var(--card);border:1px solid var(--border);border-radius:999px;white-space:nowrap;}
.clock-time{font-family:'JetBrains Mono',monospace;font-size:14px;font-weight:700;text-align:right;}
.clock-date{font-size:9px;color:var(--muted);text-align:right;}
.content{flex:1;overflow-y:auto;padding:18px 22px;}
.content::-webkit-scrollbar{width:5px;}
.content::-webkit-scrollbar-thumb{background:var(--border);border-radius:4px;}
.page{display:none;}.page.active{display:block;}

/* CARDS */
.card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:16px;margin-bottom:14px;transition:background .2s;}
.card:last-child{margin-bottom:0;}
.card:hover{background:var(--card-hover);}
.card-title{font-size:12px;font-weight:800;letter-spacing:.5px;display:flex;align-items:center;gap:8px;margin-bottom:14px;}
.card-icon{font-size:15px;}
.card-count{font-size:10px;font-weight:700;color:var(--muted);padding:3px 8px;background:var(--border);border-radius:999px;margin-left:auto;}

/* STATS */
.stat-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:14px;}
.stat-card{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:14px 16px;transition:transform .2s,background .2s;}
.stat-card:hover{transform:translateY(-2px);background:var(--card-hover);}
.stat-label{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.8px;color:var(--muted);}
.stat-value{font-size:28px;font-weight:900;margin-top:8px;letter-spacing:-1px;font-family:'JetBrains Mono',monospace;}
.stat-card.s-online .stat-value{color:var(--online);}
.stat-card.s-offline .stat-value{color:var(--offline);}
.stat-card.s-down .stat-value{color:var(--accent2);}
.stat-card.s-up .stat-value{color:var(--warning);}

/* LAYOUT */
.two-col{display:grid;grid-template-columns:repeat(auto-fit, minmax(450px, 1fr));gap:16px;margin-bottom:16px;}
.two-col>.card{margin-bottom:0;}

/* DEVICE CARDS */
.device-grid{display:grid;grid-template-columns:repeat(auto-fill, minmax(220px, 1fr));gap:12px;}
.device-card{padding:11px 13px;border-radius:11px;background:rgba(255,255,255,.03);border:1px solid var(--border);border-left:3px solid var(--border);transition:all .2s;}
.device-card.online{border-left-color:var(--online);}
.device-card.offline{border-left-color:var(--offline);}
.device-card:hover{transform:translateY(-1px);background:rgba(255,255,255,.05);}
.dc-top{display:flex;justify-content:space-between;align-items:flex-start;gap:6px;}
.dc-name{font-size:12px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.dc-ip{font-family:'JetBrains Mono',monospace;font-size:9px;color:var(--muted);margin-top:2px;}
.dc-ping{font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);margin-top:8px;}
.badge{font-size:9px;font-weight:800;padding:3px 7px;border-radius:999px;white-space:nowrap;flex-shrink:0;}
.badge-online{color:var(--online);background:rgba(34,216,122,.12);}
.badge-offline{color:var(--offline);background:rgba(255,68,85,.12);}

/* PC CARDS */
.pc-grid{display:grid;grid-template-columns:repeat(auto-fill, minmax(360px, 1fr));gap:16px;}
.pc-card{padding:18px;border-radius:16px;background:var(--card);border:1px solid var(--border);border-top:3px solid var(--border);transition:background .2s;display:flex;flex-direction:column;justify-content:space-between;height:100%;}
.pc-card.online{border-top-color:var(--online);}
.pc-card.offline{border-top-color:var(--offline);}
.pc-card:hover{background:var(--card-hover);}
.pc-header{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:12px;}
.pc-name{font-size:13px;font-weight:800;}
.pc-ip{font-family:'JetBrains Mono',monospace;font-size:9px;color:var(--muted);margin-top:2px;}
.pc-metrics{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-bottom:10px;}
.metric{padding:8px 10px;border-radius:9px;background:rgba(255,255,255,.04);border:1px solid var(--border);}
.metric-label{font-size:8px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;color:var(--muted);}
.metric-value{font-family:'JetBrains Mono',monospace;font-size:11px;font-weight:700;margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.metric.m-warn{background:rgba(255,173,51,.1);border-color:rgba(255,173,51,.25);}
.metric.m-crit{background:rgba(255,68,85,.12);border-color:rgba(255,68,85,.3);animation:mblink .8s infinite;}
@keyframes mblink{0%,100%{opacity:1;}50%{opacity:.5;}}
.graph-row{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-bottom:10px;}
.graph-wrap{border-radius:8px;background:rgba(0,0,0,.2);border:1px solid var(--border);padding:4px 6px 3px;}
.graph-label{font-size:8px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.4px;margin-bottom:2px;}
.graph-wrap canvas{display:block;width:100%;height:32px;}

/* ALERTS */
.alert-list{display:flex;flex-direction:column;gap:6px;}
.alert-item{display:flex;align-items:flex-start;gap:10px;padding:10px 12px;border-radius:10px;background:var(--card);border:1px solid var(--border);border-left:3px solid var(--border);}
.alert-item.alert-critical{border-left-color:var(--offline);}
.alert-item.alert-warning{border-left-color:var(--warning);}
.alert-item.alert-recovery{border-left-color:var(--online);}
.alert-icon{font-size:15px;margin-top:1px;flex-shrink:0;}
.alert-body{flex:1;min-width:0;}
.alert-title{font-size:11px;font-weight:800;}
.alert-msg{font-size:10px;color:var(--muted);margin-top:2px;}
.alert-time{font-family:'JetBrains Mono',monospace;font-size:9px;color:var(--muted);margin-top:3px;}
.empty-state{text-align:center;padding:28px;color:var(--muted);font-size:13px;background:var(--card);border:1px solid var(--border);border-radius:12px;}
.clear-btn{padding:5px 12px;border-radius:8px;border:1px solid rgba(255,68,85,.25);background:rgba(255,68,85,.1);color:var(--offline);font-family:inherit;font-size:10px;font-weight:800;cursor:pointer;margin-left:auto;transition:all .2s;}
.clear-btn:hover{background:rgba(255,68,85,.2);}

/* ATEM */
.atem-header{display:flex;align-items:center;gap:10px;margin-bottom:14px;flex-wrap:wrap;}
.atem-select{flex:1;min-width:180px;padding:8px 12px;border-radius:10px;background:rgba(255,255,255,.06);border:1px solid var(--border);color:var(--text);font-family:'Inter',sans-serif;font-size:12px;font-weight:700;cursor:pointer;outline:none;transition:border-color .2s;}
.atem-select:focus{border-color:var(--accent);}
.atem-me-sel{padding:8px 12px;border-radius:10px;background:rgba(255,255,255,.06);border:1px solid var(--border);color:var(--text);font-family:'Inter',sans-serif;font-size:12px;font-weight:700;cursor:pointer;outline:none;min-width:80px;}
.atem-ip{font-family:'JetBrains Mono',monospace;font-size:11px;color:var(--accent2);padding:8px 12px;background:rgba(0,201,255,.06);border:1px solid rgba(0,201,255,.18);border-radius:10px;white-space:nowrap;}
.source-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(110px,1fr));gap:8px;margin-bottom:12px;}
.source-btn{padding:10px 8px;border-radius:10px;border:1px solid var(--border);background:var(--card);color:var(--text);cursor:pointer;font-family:'Inter',sans-serif;transition:all .2s;text-align:center;}
.source-btn:hover{background:rgba(124,109,250,.15);border-color:rgba(124,109,250,.35);}
.source-btn.active{background:rgba(124,109,250,.28);border-color:var(--accent);box-shadow:0 0 18px rgba(124,109,250,.3);}
.source-btn:active{transform:scale(.95);}
.source-id{font-size:9px;font-weight:700;color:var(--muted);font-family:'JetBrains Mono',monospace;}
.source-name{font-size:11px;font-weight:700;margin-top:3px;}

/* PC CONTROL */
.ctrl-pc-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:10px;}
.ctrl-pc-card{padding:13px;border-radius:12px;background:var(--card);border:1px solid var(--border);border-left:3px solid var(--border);}
.ctrl-pc-card.online{border-left-color:var(--online);}
.ctrl-pc-card.offline{border-left-color:var(--offline);}
.ctrl-pc-name{font-size:12px;font-weight:800;}
.ctrl-pc-ip{font-family:'JetBrains Mono',monospace;font-size:9px;color:var(--muted);margin-top:2px;margin-bottom:6px;}
.ctrl-btns{display:flex;gap:6px;margin-top:8px;}
.btn-power{flex:1;padding:7px 6px;border-radius:8px;border:none;font-family:'Inter',sans-serif;font-size:10px;font-weight:800;cursor:pointer;transition:all .2s;letter-spacing:.3px;}
.btn-on{background:rgba(34,216,122,.12);color:var(--online);border:1px solid rgba(34,216,122,.25);}
.btn-on:hover{background:rgba(34,216,122,.22);}
.btn-off{background:rgba(255,68,85,.12);color:var(--offline);border:1px solid rgba(255,68,85,.25);}
.btn-off:hover{background:rgba(255,68,85,.22);}
.btn-power:active{transform:scale(.95);}
.inline-log{max-height:150px;overflow-y:auto;display:flex;flex-direction:column;gap:4px;margin-top:10px;border-top:1px solid var(--border);padding-top:10px;}
.log-entry{font-family:'JetBrains Mono',monospace;font-size:10px;padding:5px 10px;border-radius:6px;background:var(--card);border:1px solid var(--border);}
.log-entry.success{color:var(--online);}
.log-entry.error{color:var(--offline);}

/* NAS */
.nas-toolbar{display:flex;align-items:center;gap:8px;margin-bottom:14px;flex-wrap:wrap;}
.nas-path{flex:1;font-family:'JetBrains Mono',monospace;font-size:11px;padding:8px 14px;background:var(--card);border:1px solid var(--border);border-radius:10px;color:var(--accent2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.nas-btn{padding:8px 12px;border-radius:10px;border:1px solid var(--border);background:var(--card);color:var(--text);font-family:'Inter',sans-serif;font-size:11px;font-weight:700;cursor:pointer;transition:all .2s;white-space:nowrap;}
.nas-btn:hover{background:var(--card-hover);}
.nas-table{width:100%;border-collapse:collapse;font-size:11px;}
.nas-table thead tr{border-bottom:1px solid var(--border);}
.nas-table th{padding:8px 10px;text-align:left;font-size:9px;font-weight:800;text-transform:uppercase;letter-spacing:.7px;color:var(--muted);}
.nas-table td{padding:7px 10px;border-bottom:1px solid rgba(255,255,255,.03);}
.nas-row{transition:background .15s;cursor:default;}
.nas-row:hover{background:rgba(255,255,255,.04);}
.nas-row.dir-row{cursor:pointer;}
.nas-name{display:flex;align-items:center;gap:6px;}

.nas-grid{display:grid;grid-template-columns:repeat(auto-fill, minmax(100px, 1fr));gap:12px;padding:10px 0;}
.nas-tile{background:rgba(255,255,255,0.03);border:1px solid var(--border);border-radius:12px;padding:10px;text-align:center;cursor:pointer;transition:all 0.2s;display:flex;flex-direction:column;align-items:center;}
.nas-tile:hover{background:rgba(255,255,255,0.08);transform:translateY(-2px);}
.nas-tile-icon{font-size:32px;margin-bottom:8px;height:40px;display:flex;align-items:center;justify-content:center;}
.nas-tile-img{width:100%;height:64px;object-fit:cover;border-radius:6px;margin-bottom:8px;}
.nas-tile-name{font-size:10px;font-weight:700;word-break:break-all;line-height:1.3;max-height:26px;overflow:hidden;}

body.light .metric{background:rgba(0,0,0,0.04);border-color:rgba(0,0,0,0.1);}
body.light .graph-wrap{background:rgba(0,0,0,0.05);}
body.light .pc-card{background:rgba(255,255,255,0.9);}
body.light .device-card{background:rgba(255,255,255,0.8);}
body.light .atem-select,body.light .atem-me-sel{background:rgba(0,0,0,0.05);border-color:rgba(0,0,0,0.1);}
body.light .source-btn{background:rgba(255,255,255,0.9);}
body.light .nas-btn{background:rgba(255,255,255,0.8);border-color:rgba(0,0,0,0.1);}
body.light .ctrl-pc-card{background:rgba(255,255,255,0.9);}
.theme-topbar{display:flex;align-items:center;gap:4px;padding:4px;background:var(--card);border:1px solid var(--border);border-radius:10px;}

/* MINI DEVICES */
.mini-device-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;}
.mini-device{display:flex;align-items:center;gap:8px;padding:7px 10px;border-radius:9px;background:var(--card);border:1px solid var(--border);transition:background .2s;}
.mini-device:hover{background:var(--card-hover);}
.mini-dot{width:7px;height:7px;border-radius:50%;flex-shrink:0;}
.mini-device.online .mini-dot{background:var(--online);box-shadow:0 0 8px var(--online);}
.mini-device.offline .mini-dot{background:var(--offline);}
.mini-name{font-size:10px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.mini-ping{font-family:'JetBrains Mono',monospace;font-size:9px;color:var(--muted);}

/* RESPONSIVE & MOBILE MENU */
@media(max-width:1200px){.stat-grid{grid-template-columns:repeat(2,1fr);}.pc-grid{grid-template-columns:1fr;}.two-col{grid-template-columns:1fr;}.mini-device-grid{grid-template-columns:repeat(2,1fr);}}
@media(max-width:800px){
  :root{--sb-w:240px;}
  .app{flex-direction:column;}
  .sidebar{position:fixed;top:60px;left:0;width:100%;height:calc(100vh - 60px);transform:translateY(-100%);opacity:0;pointer-events:none;transition:all .3s cubic-bezier(0.4,0,0.2,1);z-index:9000;}
  .sidebar.mobile-open{transform:translateY(0);opacity:1;pointer-events:auto;}
  .mobile-header{display:flex;align-items:center;padding:0 16px;height:60px;background:var(--sb-bg);border-bottom:1px solid var(--sb-border);z-index:9001;cursor:pointer;}
  .sb-logo{display:none;} /* Hidden in sidebar, moved to mobile header */
  .content{height:calc(100vh - 60px);padding:12px;overflow-y:auto;}
}
@media(min-width:801px){
  .mobile-header{display:none;}
}

/* LIQUID GLASS MODAL */
.glass-modal{
  position:fixed;top:0;left:0;width:100vw;height:100vh;z-index:10000;
  background:rgba(0,0,0,0.4);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);
  display:flex;align-items:center;justify-content:center;
  opacity:0;pointer-events:none;transition:opacity 0.3s ease;
}
.glass-modal.active{opacity:1;pointer-events:auto;}
.glass-content{
  background:rgba(20,20,30,0.65);border:1px solid rgba(255,255,255,0.1);
  border-radius:24px;width:95%;max-width:860px;max-height:92vh;
  box-shadow:0 24px 64px rgba(0,0,0,0.5), inset 0 1px 0 rgba(255,255,255,0.1);
  display:flex;flex-direction:column;overflow:hidden;
  transform:scale(0.95) translateY(20px);transition:all 0.4s cubic-bezier(0.175, 0.885, 0.32, 1.275);
}
body.light .glass-content{background:rgba(255,255,255,0.75);box-shadow:0 24px 64px rgba(0,0,0,0.15), inset 0 1px 0 rgba(255,255,255,0.5);}
.glass-modal.active .glass-content{transform:scale(1) translateY(0);}
.glass-header{padding:20px 24px;border-bottom:1px solid rgba(255,255,255,0.06);display:flex;justify-content:space-between;align-items:center;}
body.light .glass-header{border-bottom:1px solid rgba(0,0,0,0.06);}
.glass-title{font-size:18px;font-weight:800;letter-spacing:0.5px;}
.glass-close{background:rgba(255,255,255,0.1);border:none;color:var(--text);width:32px;height:32px;border-radius:50%;cursor:pointer;font-weight:bold;transition:background 0.2s;}
.glass-close:hover{background:rgba(255,255,255,0.2);}
body.light .glass-close{background:rgba(0,0,0,0.05);} body.light .glass-close:hover{background:rgba(0,0,0,0.1);}
.glass-body{padding:0;overflow-y:auto;}
.glass-item{padding:16px 24px;border-bottom:1px solid rgba(255,255,255,0.04);display:flex;align-items:center;justify-content:space-between;transition:background 0.2s;}
.glass-item:hover{background:rgba(255,255,255,0.04);}
body.light .glass-item{border-bottom:1px solid rgba(0,0,0,0.04);} body.light .glass-item:hover{background:rgba(0,0,0,0.04);}
.glass-item-left{display:flex;align-items:center;gap:12px;}
.glass-item-icon{font-size:20px;}
.glass-item-name{font-size:14px;font-weight:700;}
.glass-item-sub{font-family:'JetBrains Mono',monospace;font-size:11px;color:var(--muted);margin-top:2px;}
.glass-item-right{font-family:'JetBrains Mono',monospace;font-size:13px;font-weight:600;}
.stat-card{cursor:pointer;transition:transform 0.2s, background 0.2s;}
.stat-card:hover{transform:translateY(-2px);background:var(--card-hover);}
.stat-card:active{transform:translateY(0) scale(0.98);}

/* ===================== DYNAMIC ISLAND ===================== */
.di-container{
  position:fixed;top:12px;left:50%;transform:translateX(-50%);
  z-index:9999;pointer-events:none;
  display:flex;flex-direction:column;align-items:center;gap:8px;
}
.di-pill{
  pointer-events:auto;
  background:#0a0a0f;
  border-radius:999px;
  overflow:hidden;
  cursor:pointer;
  /* collapsed state */
  width:126px;height:34px;
  display:flex;align-items:center;justify-content:center;
  transition:
    width 600ms cubic-bezier(0.34,1.4,0.64,1),
    height 600ms cubic-bezier(0.34,1.4,0.64,1),
    border-radius 600ms cubic-bezier(0.34,1.4,0.64,1),
    background 300ms ease;
  box-shadow:0 0 0 1.5px rgba(255,255,255,0.12),0 8px 32px rgba(0,0,0,0.7);
  position:relative;
}
body.light .di-pill{background:#1a1a22;box-shadow:0 0 0 1.5px rgba(0,0,0,0.15),0 8px 32px rgba(0,0,0,0.2);}
.di-pill.expanded{
  width:340px;height:auto;min-height:72px;
  border-radius:26px;
}
.di-pill.critical{box-shadow:0 0 0 1.5px rgba(255,68,85,0.5),0 8px 32px rgba(255,68,85,0.25);}
.di-pill.warning{box-shadow:0 0 0 1.5px rgba(255,173,51,0.5),0 8px 32px rgba(255,173,51,0.2);}
.di-pill.recovery{box-shadow:0 0 0 1.5px rgba(34,216,122,0.5),0 8px 32px rgba(34,216,122,0.2);}

/* collapsed inner */
.di-collapsed{
  position:absolute;inset:0;
  display:flex;align-items:center;justify-content:space-between;
  padding:0 10px;gap:8px;
  opacity:1;transition:opacity 200ms ease;
}
.di-pill.expanded .di-collapsed{opacity:0;pointer-events:none;}
.di-cam{width:9px;height:9px;border-radius:50%;background:#111;border:1.5px solid rgba(255,255,255,0.08);flex-shrink:0;}
.di-dot{
  width:8px;height:8px;border-radius:50%;flex-shrink:0;
  animation:diPulse 1.4s ease-in-out infinite;
}
.di-dot.c-critical{background:var(--offline);box-shadow:0 0 8px var(--offline);}
.di-dot.c-warning{background:var(--warning);box-shadow:0 0 8px var(--warning);}
.di-dot.c-recovery{background:var(--online);box-shadow:0 0 8px var(--online);}
@keyframes diPulse{0%,100%{transform:scale(1);opacity:1;}50%{transform:scale(1.4);opacity:.6;}}
.di-mini-text{
  font-size:10px;font-weight:800;letter-spacing:.3px;color:#fff;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:1;text-align:center;
}

/* expanded inner */
.di-expanded{
  width:100%;padding:14px 16px;
  opacity:0;pointer-events:none;
  transition:opacity 250ms ease 300ms;
  display:flex;gap:12px;align-items:flex-start;
}
.di-pill.expanded .di-expanded{opacity:1;pointer-events:auto;}
.di-icon{
  font-size:28px;flex-shrink:0;margin-top:2px;
  animation:diIconIn 400ms cubic-bezier(0.34,1.56,0.64,1) 250ms both;
}
@keyframes diIconIn{from{transform:scale(0) rotate(-20deg);}to{transform:scale(1) rotate(0deg);}}
.di-body{flex:1;min-width:0;}
.di-title{
  font-size:13px;font-weight:800;color:#fff;
  letter-spacing:.2px;line-height:1.3;
  animation:diTextIn 350ms cubic-bezier(0.34,1.3,0.64,1) 320ms both;
}
.di-msg{
  font-size:11px;color:rgba(255,255,255,.55);
  margin-top:3px;line-height:1.4;
  font-family:'JetBrains Mono',monospace;
  animation:diTextIn 350ms cubic-bezier(0.34,1.3,0.64,1) 370ms both;
}
.di-time{
  font-size:9px;color:rgba(255,255,255,.35);
  margin-top:5px;font-family:'JetBrains Mono',monospace;
  animation:diTextIn 350ms ease 420ms both;
}
@keyframes diTextIn{from{opacity:0;transform:translateY(6px);}to{opacity:1;transform:translateY(0);}}

/* queue badge */
.di-queue-badge{
  position:absolute;top:-3px;right:-3px;
  background:var(--offline);color:#fff;
  font-size:9px;font-weight:900;
  width:16px;height:16px;border-radius:50%;
  display:flex;align-items:center;justify-content:center;
  box-shadow:0 2px 6px rgba(255,68,85,.5);
  animation:qBadgeIn .3s cubic-bezier(0.34,1.56,0.64,1) both;
}
@keyframes qBadgeIn{from{transform:scale(0);}to{transform:scale(1);}}

/* enter/leave animation for the whole pill */
@keyframes diEnter{
  0%{opacity:0;transform:translateX(-50%) scaleX(.3) scaleY(.6);}
  60%{transform:translateX(-50%) scaleX(1.04) scaleY(1.04);}
  100%{opacity:1;transform:translateX(-50%) scaleX(1) scaleY(1);}
}
@keyframes diLeave{
  0%{opacity:1;transform:translateX(-50%) scale(1);}
  30%{transform:translateX(-50%) scale(1.04);}
  100%{opacity:0;transform:translateX(-50%) scaleX(.2) scaleY(.5);}
}
.di-container.entering{animation:diEnter 550ms cubic-bezier(0.34,1.2,0.64,1) both;}
.di-container.leaving{animation:diLeave 380ms cubic-bezier(0.55,0,1,0.45) both;}
</style>
</head>
<body class="dark">
<!-- DYNAMIC ISLAND (Omitted unchanged) -->
<div class="di-container" id="diContainer" style="display:none">
  <div class="di-pill" id="diPill" onclick="diToggle()">
    <div class="di-collapsed">
      <div class="di-cam"></div><div class="di-dot" id="diDot"></div><div class="di-mini-text" id="diMiniText">ALERT</div><div class="di-cam"></div>
    </div>
    <div class="di-expanded">
      <div class="di-icon" id="diIcon">&#128308;</div>
      <div class="di-body">
        <div class="di-title" id="diTitle">Alert</div><div class="di-msg" id="diMsg"></div><div class="di-time" id="diTimeEl"></div>
      </div>
    </div>
  </div>
</div>

<!-- LIQUID GLASS MODAL -->
<div class="glass-modal" id="glassModal" onclick="if(event.target===this) closeGlassModal()">
  <div class="glass-content">
    <div class="glass-header">
      <div class="glass-title" id="glassTitle">Devices</div>
      <button class="glass-close" onclick="closeGlassModal()">&times;</button>
    </div>
    <div class="glass-body" id="glassBody">
      <!-- Items populated here -->
    </div>
  </div>
</div>

<div class="app">
<!-- MOBILE HEADER -->
<div class="mobile-header" onclick="toggleMobileMenu()">
  <img src="/logo.png" alt="MCR" onerror="this.style.display='none'" style="height:32px;margin-right:12px;">
  <div>
      <div style="font-weight:800;letter-spacing:-0.5px;">Higher Than Ever Multimedia</div>
      <div style="font-size:10px;color:var(--muted);font-family:'JetBrains Mono',monospace;">v2.1 &bull; <span id="dynamic-ip"></span></div>
  </div>
</div>

<div class="glass-dropdown" id="mainDropdown">
  <nav class="sb-nav">
    <div class="sys-status" style="margin-bottom:12px; border:none; background:rgba(0,0,0,0.2);">
      <div id="sb-dot" class="sys-dot"></div>
      <div id="sb-label" class="sys-label">SYSTEM ONLINE</div>
    </div>
    <a class="nav-item active" data-page="dashboard" onclick="navigate('dashboard');toggleMainMenu();return false;" href="#">
      <span class="nav-icon">&#9776;</span><span>DASHBOARD</span>
    </a>
    <div class="nav-divider"></div>
    <div class="nav-section">MONITORING</div>
    <a class="nav-item" data-page="monitor" onclick="navigate('monitor');toggleMainMenu();return false;" href="#">
      <span class="nav-icon">&#128225;</span><span>SYSTEM MONITOR</span>
    </a>
    <a class="nav-sub" data-page="monitor-log" onclick="navigate('monitor-log');toggleMainMenu();return false;" href="#">
      &#128203; Riwayat Alert
    </a>
    <div class="nav-divider"></div>
    <div class="nav-section">KONTROL</div>
    <a class="nav-item" data-page="control" onclick="navigate('control');toggleMainMenu();return false;" href="#">
      <span class="nav-icon">&#127917;</span><span>SYSTEM CONTROL</span>
    </a>
    <a class="nav-sub" data-page="control-log" onclick="navigate('control-log');toggleMainMenu();return false;" href="#">
      &#128203; Riwayat Aksi
    </a>
    <div class="nav-divider"></div>
    <div class="nav-section">STORAGE &amp; CONFIG</div>
    <a class="nav-item" data-page="nas" onclick="navigate('nas');toggleMainMenu();return false;" href="#">
      <span class="nav-icon">&#128190;</span><span>NAS &mdash; S:\</span>
    </a>
    <a class="nav-item" data-page="devices" onclick="navigate('devices');toggleMainMenu();return false;" href="#">
      <span class="nav-icon">&#9881;</span><span>DEVICE MANAGER</span>
    </a>
  </nav>
  <div class="sb-footer">
    <div class="theme-toggle" onclick="toggleTheme()" title="Toggle Theme">
      <div class="theme-knob"></div>
    </div>
  </div>
</div>

<div class="main">
  <div class="topbar" style="position:relative; display:flex; justify-content:center; align-items:center;">
    <!-- Left: Logo for Dropdown only -->
    <div style="position:absolute; left:22px; display:flex; align-items:center; gap:10px;">
      <img src="/logo.png" alt="MCR" onerror="this.style.display='none'" style="width:38px; height:38px; border-radius:10px; object-fit:cover; cursor:pointer; transition:transform 0.2s;" onmouseover="this.style.transform='scale(1.05)'" onmouseout="this.style.transform='scale(1)'" onclick="toggleMainMenu()">
    </div>
    
    <!-- Center: Large Title -->
    <div style="text-align:center;">
      <div style="font-size:22px; font-weight:900; letter-spacing:1px; color:var(--text); text-shadow:0 0 20px rgba(124,109,250,0.5);">Higher Than Ever Multimedia</div>
      <div class="page-title" id="pageTitle" style="font-size:11px; color:var(--accent2); margin-top:2px;">DASHBOARD</div>
    </div>

    <!-- Right: Net badge + Search + Home + Theme -->
    <div style="position:absolute; right:22px; display:flex; align-items:center; gap:8px;">
      <span id="topNet" class="net-badge">D: 0 Mbps | U: 0 Mbps</span>
      <input type="text" id="globalSearch" placeholder="&#128269; Search..." onkeyup="doSearch()" style="padding:8px 14px; border-radius:20px; border:1px solid var(--border); background:rgba(255,255,255,0.05); color:var(--text); outline:none; font-family:'Inter', sans-serif; font-size:12px; width:160px; transition:all 0.2s;" onfocus="this.style.background='rgba(255,255,255,0.1)'; this.style.borderColor='var(--accent)';" onblur="this.style.background='rgba(255,255,255,0.05)'; this.style.borderColor='var(--border)';">
      <button onclick="navigate('dashboard')" title="Home" style="background:var(--card); border:1px solid var(--border); color:var(--text); width:36px; height:36px; border-radius:10px; cursor:pointer; font-size:16px; display:flex; align-items:center; justify-content:center; flex-shrink:0;">&#127968;</button>
      <div class="theme-topbar">
        <button class="theme-btn active" id="btn-dark" onclick="setTheme('dark')" title="Dark">&#9790;</button>
        <button class="theme-btn" id="btn-light" onclick="setTheme('light')" title="Light">&#9728;</button>
      </div>
    </div>
  </div>

  <div class="content">

    <!-- PAGE: DASHBOARD -->
    <div id="page-dashboard" class="page active">
      <div class="stat-grid">
        <div class="stat-card" onclick="openGlassModal('online')">
          <div class="stat-icon" style="color:var(--online)">&#10004;</div>
          <div class="stat-val" id="st-online">--</div>
          <div class="stat-label">ONLINE DEVICES</div>
        </div>
        <div class="stat-card" onclick="openGlassModal('offline')">
          <div class="stat-icon" style="color:var(--offline)">&#10006;</div>
          <div class="stat-val" id="st-offline">--</div>
          <div class="stat-label">OFFLINE DEVICES</div>
        </div>
        <div class="stat-card" onclick="openGlassModal('download')">
          <div class="stat-icon" style="color:var(--blue)">&#11015;</div>
          <div class="stat-val" id="st-down">--</div>
          <div class="stat-label">TOTAL DOWNLOAD</div>
        </div>
        <div class="stat-card" onclick="openGlassModal('upload')">
          <div class="stat-icon" style="color:var(--accent2)">&#11014;</div>
          <div class="stat-val" id="st-up">--</div>
          <div class="stat-label">TOTAL UPLOAD</div>
        </div>
      </div>
      <div class="two-col">
        <div class="card">
          <div class="card-title"><span class="card-icon">&#128225;</span>Semua Perangkat</div>
          <div id="d-devices" class="mini-device-grid"></div>
        </div>
        <div class="card">
          <div class="card-title">
            <span class="card-icon">&#128680;</span>Alert Terbaru
            <button class="clear-btn" onclick="clearAlerts()">Clear</button>
          </div>
          <div id="d-alerts" class="alert-list"></div>
        </div>
      </div>
    </div>

    <!-- PAGE: SYSTEM MONITOR -->
    <div id="page-monitor" class="page">
      <div class="two-col">
        <div class="card">
          <div class="card-title"><span class="card-icon">&#127760;</span>WAN / INTERNET<span id="m-wan-count" class="card-count">0</span></div>
          <div id="m-wan-list" class="device-grid"></div>
        </div>
        <div class="card">
          <div class="card-title"><span class="card-icon">&#127917;</span>BLACKMAGIC / DEVICE<span id="m-dev-count" class="card-count">0</span></div>
          <div id="m-dev-list" class="device-grid"></div>
        </div>
      </div>
      <div class="card">
        <div class="card-title"><span class="card-icon">&#128187;</span>MCR PC<span id="m-pc-count" class="card-count">0</span></div>
        <div id="m-pc-list" class="pc-grid"></div>
      </div>
    </div>

    <!-- PAGE: MONITOR LOG -->
    <div id="page-monitor-log" class="page">
      <div class="card">
        <div class="card-title" style="justify-content:space-between;">
          <span><span class="card-icon">&#128203;</span>Riwayat Alert &mdash; System Monitor</span>
          <button class="clear-btn" onclick="clearAlerts()">Clear All</button>
        </div>
        <div id="ml-list" class="alert-list">
          <div class="empty-state">Belum ada alert.</div>
        </div>
      </div>
    </div>

    <!-- PAGE: SYSTEM CONTROL -->
    <div id="page-control" class="page">
      <div class="card" style="margin-bottom:14px;">
        <div class="card-title"><span class="card-icon">&#128256;</span>ATEM SWITCHING</div>
        <div class="atem-header">
          <select id="atem-dev-sel" class="atem-select" onchange="onATEMChange()">
            <option>Loading...</option>
          </select>
          <select id="atem-me-sel" class="atem-me-sel">
            <option value="0">ME 1</option>
          </select>
          <div id="atem-ip" class="atem-ip">IP: &mdash;</div>
        </div>
        <div id="atem-sources" class="source-grid">
          <div class="empty-state">Pilih device ATEM di atas.</div>
        </div>
        <div id="atem-log" class="inline-log"></div>
      </div>
      <div class="card">
        <div class="card-title" style="justify-content:space-between;">
          <div style="display:flex; align-items:center; gap:8px;"><span class="card-icon">&#9211;</span>MCR PC &mdash; Power Control</div>
          <div style="display:flex; gap:8px;">
            <button class="btn-power btn-on" style="padding:6px 12px;" onclick="if(confirm('Nyalakan semua PC?')) pwrAll('on')">POWER ON ALL</button>
            <button class="btn-power btn-off" style="padding:6px 12px;" onclick="if(confirm('Matikan semua PC?')) pwrAll('off')">SHUTDOWN ALL</button>
          </div>
        </div>
        <div id="ctrl-pc-list" class="ctrl-pc-grid"></div>
        <div id="power-log" class="inline-log"></div>
      </div>
    </div>

    <!-- PAGE: CONTROL LOG -->
    <div id="page-control-log" class="page">
      <div class="card">
        <div class="card-title"><span class="card-icon">&#128203;</span>Riwayat Aksi &mdash; System Control</div>
        <div id="cl-list" class="alert-list">
          <div class="empty-state">Belum ada aksi kontrol.</div>
        </div>
      </div>
    </div>

    <!-- PAGE: NAS -->
    <div id="page-nas" class="page">
      <div class="card">
        <div class="card-title"><span class="card-icon">&#128190;</span>NAS File Browser &mdash; S:\</div>
        <div class="nas-toolbar">
          <button id="nas-back" class="nas-btn" style="display:none" onclick="nasBack()">&#8592; Back</button>
          <input type="text" id="nas-path" class="nas-path" value="S:\" onchange="browseNAS(this.value)" style="flex:1;font-family:'JetBrains Mono',monospace;font-size:11px;padding:8px 14px;background:var(--card);border:1px solid var(--border);border-radius:10px;color:var(--text);outline:none;">
          <button class="nas-btn" onclick="browseNAS('S:\\')">&#127968; Root</button>
          <button class="nas-btn" onclick="browseNAS(currentNASPath)">&#8635; Refresh</button>
          <button class="nas-btn" onclick="toggleNasView()" id="nas-view-btn">&#9638; Grid</button>
          <button class="nas-btn" onclick="document.getElementById('nas-upload-file').click()" style="margin-left:auto; background:var(--accent2); color:#000;">&#8673; Upload</button>
          <input type="file" id="nas-upload-file" style="display:none" onchange="uploadNAS(this)">
        </div>
        <div id="nas-content"><div class="empty-state">Loading...</div></div>
      </div>
    </div>

    <!-- PAGE: DEVICES -->
    <div id="page-devices" class="page">
      <div class="two-col">
        <div class="card">
          <div class="card-title" style="justify-content:space-between;">
            <span><span class="card-icon">&#9881;</span>Device Manager</span>
            <button onclick="openAddDevice()" style="padding:6px 14px; background:var(--accent); color:#fff; border:none; border-radius:8px; font-family:inherit; font-size:11px; font-weight:800; cursor:pointer;">+ Tambah Device</button>
          </div>
          <div id="dev-mgr-list"></div>
        </div>
        <div class="card">
          <div class="card-title"><span class="card-icon">&#128190;</span>Download PC Agent</div>
          <div style="display:flex;flex-direction:column;gap:10px;">
            <div style="padding:14px;background:rgba(255,255,255,0.04);border:1px solid var(--border);border-radius:10px;">
              <div style="font-weight:800;font-size:12px;margin-bottom:8px;">&#128187; Windows</div>
              <div style="font-size:11px;color:var(--muted);margin-bottom:10px;">Requires Python 3.x + psutil, wmi</div>
              <a href="/nas/download?path=C:\MCR-SNMP\mcr_agent.py" download="mcr_agent.py" style="display:inline-block;padding:8px 14px;background:var(--accent);color:#fff;text-decoration:none;border-radius:8px;font-size:11px;font-weight:800;margin-right:8px;">&#8595; mcr_agent.py</a>
              <a href="/nas/download?path=C:\MCR-SNMP\run_mcr_agent.bat" download="run_mcr_agent.bat" style="display:inline-block;padding:8px 14px;background:rgba(34,216,122,0.15);color:var(--online);border:1px solid var(--online);text-decoration:none;border-radius:8px;font-size:11px;font-weight:800;">&#8595; run_mcr_agent.bat</a>
            </div>
            <div style="padding:14px;background:rgba(255,255,255,0.04);border:1px solid var(--border);border-radius:10px;">
              <div style="font-weight:800;font-size:12px;margin-bottom:8px;">&#127822; macOS / Linux</div>
              <div style="font-size:11px;color:var(--muted);margin-bottom:10px;">Requires Python 3.x + psutil (tanpa wmi)</div>
              <a href="/nas/download?path=C:\MCR-SNMP\mcr_agent.py" download="mcr_agent.py" style="display:inline-block;padding:8px 14px;background:var(--accent);color:#fff;text-decoration:none;border-radius:8px;font-size:11px;font-weight:800;">&#8595; mcr_agent.py</a>
            </div>
            <div style="padding:14px;background:rgba(255,255,255,0.04);border:1px solid var(--border);border-radius:10px;">
              <div style="font-weight:800;font-size:12px;margin-bottom:6px;">&#128218; Install Python</div>
              <div style="font-size:11px;color:var(--muted);margin-bottom:10px;">Jika Python belum terinstall di PC target:</div>
              <a href="https://www.python.org/ftp/python/3.12.4/python-3.12.4-amd64.exe" target="_blank" style="display:inline-block;padding:8px 14px;background:rgba(77,171,247,0.15);color:var(--blue);border:1px solid var(--blue);text-decoration:none;border-radius:8px;font-size:11px;font-weight:800;margin-right:8px;">&#8595; Python 3.12 (Win x64)</a>
              <a href="https://www.python.org/downloads/" target="_blank" style="display:inline-block;padding:8px 14px;background:rgba(77,171,247,0.08);color:var(--blue);border:1px solid rgba(77,171,247,0.3);text-decoration:none;border-radius:8px;font-size:11px;font-weight:800;">python.org</a>
              <div style="margin-top:10px;font-family:'JetBrains Mono',monospace;font-size:10px;background:rgba(0,0,0,0.2);padding:8px 12px;border-radius:8px;color:var(--accent2);">pip install psutil wmi</div>
            </div>
          </div>
        </div>
      </div>
    </div>

  </div>
</div>
</div>

    <!-- DEVICE MANAGER MODAL -->
    <div id="dm-modal" style="display:none; position:fixed; top:0; left:0; width:100%; height:100%; background:rgba(0,0,0,0.8); z-index:9999; align-items:center; justify-content:center;">
      <div style="background:var(--bg); border:1px solid var(--border); border-radius:12px; padding:20px; width:400px; max-width:90%; position:relative;">
        <div id="dm-modal-title" style="font-weight:900; font-size:16px; margin-bottom:16px; padding-bottom:12px; border-bottom:1px solid var(--border);">Edit Device</div>
        <input type="hidden" id="dm-old-group">
        <input type="hidden" id="dm-old-name">
        <div style="display:flex; flex-direction:column; gap:12px; margin-bottom:20px;">
          <div>
            <div style="font-size:10px; font-weight:800; color:var(--muted); margin-bottom:4px;">GRUP</div>
            <select id="dm-group" style="width:100%; padding:8px 10px; background:rgba(255,255,255,0.05); border:1px solid var(--border); border-radius:6px; color:var(--text); font-family:inherit; font-size:12px;"></select>
          </div>
          <div>
            <div style="font-size:10px; font-weight:800; color:var(--muted); margin-bottom:4px;">NAMA DEVICE</div>
            <input type="text" id="dm-name" style="width:100%; padding:8px 10px; background:rgba(255,255,255,0.05); border:1px solid var(--border); border-radius:6px; color:var(--text); font-family:inherit; font-size:12px;" placeholder="Contoh: RESOLUME-PC">
          </div>
          <div>
            <div style="font-size:10px; font-weight:800; color:var(--muted); margin-bottom:4px;">IP ADDRESS</div>
            <input type="text" id="dm-ip" style="width:100%; padding:8px 10px; background:rgba(255,255,255,0.05); border:1px solid var(--border); border-radius:6px; color:var(--text); font-family:inherit; font-size:12px;" placeholder="Contoh: 192.168.223.100">
          </div>
          <div id="dm-mac-wrap" style="display:none;">
            <div style="font-size:10px; font-weight:800; color:var(--muted); margin-bottom:4px;">MAC ADDRESS (Untuk WOL - Khusus PC)</div>
            <input type="text" id="dm-mac" style="width:100%; padding:8px 10px; background:rgba(255,255,255,0.05); border:1px solid var(--border); border-radius:6px; color:var(--text); font-family:inherit; font-size:12px;" placeholder="Contoh: 7C-10-C9-1E-09-1B">
          </div>
          <div>
            <div style="font-size:10px; font-weight:800; color:var(--muted); margin-bottom:4px;">TIPE / ROLE</div>
            <input type="text" id="dm-type" style="width:100%; padding:8px 10px; background:rgba(255,255,255,0.05); border:1px solid var(--border); border-radius:6px; color:var(--text); font-family:inherit; font-size:12px;" placeholder="Contoh: INTERNET / DISPLAY / CG">
          </div>
        </div>
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <button id="dm-btn-del" onclick="deleteDevice()" style="padding:8px 16px; background:rgba(255,85,85,0.15); color:var(--offline); border:1px solid rgba(255,85,85,0.3); border-radius:6px; font-family:inherit; font-weight:800; cursor:pointer;">Hapus</button>
          <div style="display:flex; gap:8px;">
            <button onclick="document.getElementById('dm-modal').style.display='none'" style="padding:8px 16px; background:transparent; color:var(--text); border:1px solid var(--border); border-radius:6px; font-family:inherit; font-weight:800; cursor:pointer;">Batal</button>
            <button onclick="saveDevice()" style="padding:8px 16px; background:var(--accent); color:#fff; border:none; border-radius:6px; font-family:inherit; font-weight:800; cursor:pointer;">Simpan</button>
          </div>
        </div>
      </div>
    </div>

<script>
'use strict';
var currentData=null,currentPage='dashboard',atemDevices={},currentATEM=null,currentNASPath='S:\\',nasParent=null,currentNASItems=[];

function navigate(p){
  currentPage=p;
  localStorage.setItem('mcrPage', p);
  document.querySelectorAll('.nav-item,.nav-sub').forEach(function(el){
    el.classList.toggle('active',el.dataset.page===p);
  });
  document.querySelectorAll('.page').forEach(function(el){
    el.classList.toggle('active',el.id==='page-'+p);
  });
  var titles={'dashboard':'DASHBOARD','monitor':'SYSTEM MONITOR',
    'monitor-log':'SYSTEM MONITOR \u2014 Riwayat Alert',
    'control':'SYSTEM CONTROL','control-log':'SYSTEM CONTROL \u2014 Riwayat Aksi',
    'nas':'NAS \u2014 S:\\'};
  document.getElementById('pageTitle').textContent=titles[p]||p.toUpperCase();
  if(p==='control'){loadATEM();if(currentData)renderCtrlPCs(currentData);}
  if(p==='monitor-log')renderMonLog();
  if(p==='control-log')loadCtrlLog();
  if(p==='nas'){nasParent=null;browseNAS(currentNASPath);}
  if(p==='devices')loadDeviceManager();
}

function toggleMainMenu(){
  var m=document.getElementById('mainDropdown');
  m.classList.toggle('active');
}
window.addEventListener('click', function(e){
  var m=document.getElementById('mainDropdown');
  if(!e.target.closest('#mainDropdown') && !e.target.closest('.topbar')){
    m.classList.remove('active');
  }
});

function openGlassModal(type){
  var m=document.getElementById('glassModal');
  var tb=document.getElementById('glassBody');
  var tt=document.getElementById('glassTitle');
  if(!currentData) return;
  var items=[];
  var addItems=function(arr, category){
    (arr||[]).forEach(function(d){
      items.push({
        id:d.ip, name:d.name||d.ip, category:category, online:d.online,
        down:d.down_value||0, up:d.up_value||0,
        cpu:d.cpu_value||0, ram:d.ram_value||0,
        strDown:d.net||'0 bps', strUp:d.net||'0 bps'
      });
    });
  };
  addItems(currentData.WAN||[], 'WAN');
  addItems(currentData.DEVICE||[], 'DEVICE');
  addItems(currentData.PC||[], 'PC');

  if(type==='online'){
    tt.textContent='Online Devices';
    items=items.filter(function(x){return x.online;});
    items.sort(function(a,b){return a.name.localeCompare(b.name);});
  }else if(type==='offline'){
    tt.textContent='Offline Devices';
    items=items.filter(function(x){return !x.online;});
    items.sort(function(a,b){return a.name.localeCompare(b.name);});
  }else if(type==='download'){
    tt.textContent='Top Download';
    items.sort(function(a,b){return b.down - a.down;});
  }else if(type==='upload'){
    tt.textContent='Top Upload';
    items.sort(function(a,b){return b.up - a.up;});
  }
  
  var html='';
  items.forEach(function(x, i){
    var badge=x.online?'<span style="color:var(--online)">ONLINE</span>':'<span style="color:var(--offline)">OFFLINE</span>';
    var val='';
    if(type==='download') val='D: '+x.strDown;
    else if(type==='upload') val='U: '+x.strUp;
    else val=x.category;
    html+='<div style="display:flex; justify-content:space-between; padding:12px; border-bottom:1px solid rgba(255,255,255,0.05);">'
        +'<div><div style="font-weight:700; font-size:13px;">'+(i+1)+'. '+esc(x.name)+'</div><div style="font-size:11px; color:var(--muted); margin-top:4px;">'+badge+'</div></div>'
        +'<div style="font-weight:800; color:var(--accent2);">'+val+'</div>'
        +'</div>';
  });
  if(!items.length) html='<div style="padding:20px; text-align:center; color:var(--muted);">Tidak ada data.</div>';
  tb.innerHTML=html;
  m.classList.add('active');
}
function closeGlassModal(){
  document.getElementById('glassModal').classList.remove('active');
}

function openDetailModal(type, ip){
  if(!currentData) return;
  var items = [];
  if(type==='pc'){
    var arr=currentData.PC||currentData.pcs||[];
    for(var i=0; i<arr.length; i++) items.push(arr[i]);
  }
  else {
    var arrW=currentData.WAN||currentData.wan||[];
    for(var i=0; i<arrW.length; i++) items.push(arrW[i]);
    var arrD=currentData.DEVICE||currentData.devices||[];
    for(var i=0; i<arrD.length; i++) items.push(arrD[i]);
  }
  var d = items.find(function(x){ return x.ip === ip; });
  if(!d) return;

  var m=document.getElementById('glassModal');
  document.getElementById('glassTitle').textContent=d.name + ' Detail';
  var tb=document.getElementById('glassBody');
  
  var html = '<div style="padding:10px;">';
  html += '<div style="display:flex; justify-content:space-between; margin-bottom:15px; padding-bottom:15px; border-bottom:1px solid rgba(255,255,255,0.1);">';
  html += '<div><div style="font-size:16px; font-weight:800;">'+esc(d.name)+'</div><div style="font-family:\'JetBrains Mono\'; font-size:12px; color:var(--muted);">'+esc(d.ip)+'</div></div>';
  html += '<div class="badge '+(d.online?'badge-online':'badge-offline')+'">'+(d.online?'ONLINE':'OFFLINE')+'</div>';
  html += '</div>';

  html += '<div style="display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-bottom:20px;">';
  html += '<div class="metric"><div class="metric-label">CPU</div><div class="metric-value" style="font-size:16px;">'+esc(d.cpu||'--')+'</div></div>';
  html += '<div class="metric"><div class="metric-label">RAM</div><div class="metric-value" style="font-size:16px;">'+esc(d.ram||'--')+'</div></div>';
  html += '<div class="metric"><div class="metric-label">GPU</div><div class="metric-value" style="font-size:16px;">'+esc(d.gpu||'--')+'</div></div>';
  html += '<div class="metric"><div class="metric-label">NET</div><div class="metric-value" style="font-size:14px;">'+esc(d.net||'--')+'</div></div>';
  if(d.down) html += '<div class="metric"><div class="metric-label">DOWNLOAD</div><div class="metric-value" style="font-size:14px; color:var(--blue)">'+esc(d.down)+'</div></div>';
  if(d.up) html += '<div class="metric"><div class="metric-label">UPLOAD</div><div class="metric-value" style="font-size:14px; color:var(--accent2)">'+esc(d.up)+'</div></div>';
  html += '</div>';

  if(d.gpus && d.gpus.length > 0){
    html += '<div style="font-size:10px; font-weight:800; color:var(--muted); margin-bottom:8px; margin-top:16px;">GPU TERDETEKSI</div>';
    d.gpus.forEach(function(g){
      html += '<div style="padding:10px; background:rgba(255,255,255,0.03); border:1px solid var(--border); border-radius:8px; margin-bottom:6px; display:flex; justify-content:space-between;">';
      html += '<div><div style="font-weight:700; font-size:12px;">'+esc(g.name)+'</div><div style="font-size:10px; color:var(--muted); margin-top:2px;">Temp: '+esc(g.temp)+'</div></div>';
      html += '<div style="text-align:right;"><div style="font-size:12px; font-weight:800; color:var(--accent2);">L: '+esc(g.load)+'</div><div style="font-size:10px; color:var(--muted); margin-top:2px;">M: '+esc(g.mem)+'</div></div>';
      html += '</div>';
    });
  }

  if(d.apps && d.apps.length > 0){
    html += '<div style="font-size:10px; font-weight:800; color:var(--muted); margin-bottom:8px; margin-top:16px;">APLIKASI BERJALAN</div>';
    html += '<div style="max-height:180px; overflow-y:auto; padding-right:4px;">';
    d.apps.forEach(function(a){
      html += '<div style="padding:8px 10px; background:rgba(255,255,255,0.02); border-bottom:1px solid rgba(255,255,255,0.03); display:flex; justify-content:space-between; align-items:center;">';
      html += '<div style="font-size:11px; font-weight:700;">'+esc(a.name)+'</div>';
      html += '<div style="font-family:\'JetBrains Mono\'; font-size:10px; color:var(--muted);">CPU: '+esc(a.cpu)+' | RAM: '+esc(a.ram)+'</div>';
      html += '</div>';
    });
    html += '</div>';
  }

  if(type === 'pc'){
    html += '<div style="margin-top:20px; text-align:center; padding-top:15px; border-top:1px solid rgba(255,255,255,0.1);">';
    html += '<div style="font-size:10px; font-weight:800; color:var(--muted); margin-bottom:10px;">POWER CONTROL</div>';
    html += '<button class="btn-power btn-on" onclick="pwrAction(\'on\',\''+d.ip.replace(/\'/g,"\\'")+'\',\''+d.name.replace(/\'/g,"\\'")+'\'); closeGlassModal();">\u26cf TURN ON</button> ';
    html += '<button class="btn-power btn-off" onclick="pwrAction(\'off\',\''+d.ip.replace(/\'/g,"\\'")+'\',\''+d.name.replace(/\'/g,"\\'")+'\'); closeGlassModal();">\u23fc SHUTDOWN</button>';
    html += '</div>';
  }

  html += '</div>';
  tb.innerHTML = html;
  m.classList.add('active');
}

function updateClock(){
  var n=new Date();
  var d=document.getElementById('clockTime');
  if(d) d.textContent=n.toLocaleTimeString('id-ID',{hour12:false});
  var c=document.getElementById('clockDate');
  if(c) c.textContent=n.toLocaleDateString('id-ID',{weekday:'long',year:'numeric',month:'long',day:'numeric'});
}

function doSearch(){
  var gs=document.getElementById('globalSearch');
  if(!gs) return;
  var q=gs.value.toLowerCase();
  document.querySelectorAll('#d-devices .mini-device').forEach(function(el){
    el.style.display=el.textContent.toLowerCase().indexOf(q)>-1?'flex':'none';
  });
  document.querySelectorAll('.pc-card, .device-card').forEach(function(el){
    if(el.classList.contains('pc-card')) el.style.display=el.textContent.toLowerCase().indexOf(q)>-1?'flex':'none';
    else el.style.display=el.textContent.toLowerCase().indexOf(q)>-1?'block':'none';
  });
  document.querySelectorAll('#ctrl-pc-list .ctrl-pc-card').forEach(function(el){
    el.style.display=el.textContent.toLowerCase().indexOf(q)>-1?'block':'none';
  });
}

var lastOfflineCount = -1;
function playBeep(){
  try{
    var actx = new (window.AudioContext || window.webkitAudioContext)();
    var osc = actx.createOscillator();
    var gain = actx.createGain();
    osc.connect(gain); gain.connect(actx.destination);
    osc.type = 'sine'; osc.frequency.value = 800;
    gain.gain.setValueAtTime(0.1, actx.currentTime);
    osc.start(); osc.stop(actx.currentTime + 0.15);
  }catch(e){}
}

async function loadData(){
  try{
    var r=await fetch('/data',{cache:'no-store'});
    if(!r.ok)throw new Error('err');
    var d=await r.json();
    currentData=d;
    var s=d.summary||{},off=s.offline||0;
    
    if (lastOfflineCount !== -1 && off > lastOfflineCount) {
      playBeep();
    }
    lastOfflineCount = off;

    var dot=document.getElementById('sb-dot'),lbl=document.getElementById('sb-label');
    if(off>0){
      dot.style.background='var(--offline)';dot.style.boxShadow='0 0 10px var(--offline)';
      lbl.textContent=off+' OFFLINE';
    }else{
      dot.style.background='var(--online)';dot.style.boxShadow='0 0 10px var(--online)';
      lbl.textContent='SYSTEM ONLINE';
    }
    document.getElementById('topNet').textContent=s.pc_total_net||'D: 0 Mbps | U: 0 Mbps';
    if(currentPage==='dashboard')renderDash(d);
    if(currentPage==='monitor')renderMon(d);
    if(currentPage==='monitor-log')renderMonLog();
    if(currentPage==='control')renderCtrlPCs(d);
    doSearch();
  }catch(e){
    document.getElementById('sb-label').textContent='DISCONNECTED';
    document.getElementById('sb-dot').style.background='var(--offline)';
  }
}

function renderDash(d){
  var s=d.summary||{};
  document.getElementById('st-online').textContent=s.online||0;
  document.getElementById('st-offline').textContent=s.offline||0;
  document.getElementById('st-down').textContent=fmtSpd(s.pc_total_down||0);
  document.getElementById('st-up').textContent=fmtSpd(s.pc_total_up||0);
  var all=(d.WAN||[]).concat(d.DEVICE||[]).concat(d.PC||[]);
  var devHTML = all.map(function(x,idx){
    var ispc = !!(x.cpu_history);
    var isExp = expandedCards['dash-'+idx];
    return '<div class="mini-device '+(x.online?'online':'offline')+'" style="flex-direction:column; align-items:flex-start; height:auto;">'
      +'<div style="display:flex; align-items:center; gap:8px; width:100%;">'
      +'<div class="mini-dot"></div>'
      +'<div style="flex:1; min-width:0;"><div class="mini-name">'+esc(x.name)+'</div><div class="mini-ping">'+esc(x.ping)+'</div></div>'
      +'<button onclick="openDashDetail('+idx+')" class="expand-btn">+</button>'
      +'</div>'
      +'<div id="ddext-'+idx+'" style="display:'+(isExp?'block':'none')+'; width:100%; margin-top:8px; padding-top:8px; border-top:1px solid rgba(255,255,255,0.08);">'
      +(ispc?'<div style="display:grid; grid-template-columns:1fr 1fr; gap:4px; font-size:10px; margin-bottom:6px;">'
        +'<div style="padding:4px 6px; background:rgba(255,255,255,0.04); border-radius:6px;"><span style="color:var(--muted)">CPU</span> '+esc(x.cpu||'--')+'</div>'
        +'<div style="padding:4px 6px; background:rgba(255,255,255,0.04); border-radius:6px;"><span style="color:var(--muted)">TEMP</span> '+esc(x.cpu_temp||'--')+'</div>'
        +'<div style="padding:4px 6px; background:rgba(255,255,255,0.04); border-radius:6px;"><span style="color:var(--muted)">RAM</span> '+esc(x.ram||'--')+'</div>'
        +'<div style="padding:4px 6px; background:rgba(255,255,255,0.04); border-radius:6px;"><span style="color:var(--muted)">GPU</span> '+esc(x.gpu||'--')+'</div>'
        +'<div style="grid-column:1 / -1; padding:4px 6px; background:rgba(255,255,255,0.04); border-radius:6px;"><span style="color:var(--muted)">NET</span> '+esc(x.net||'--')+'</div>'
        +'</div>'
        +'<div class="graph-wrap" style="margin-bottom:4px;"><div class="graph-label" style="color:var(--cpu)">CPU</div><canvas id="ddgc'+idx+'" style="width:100%;height:28px;"></canvas></div>'
        +'<div class="graph-wrap"><div class="graph-label" style="color:var(--ram)">RAM</div><canvas id="ddgr'+idx+'" style="width:100%;height:28px;"></canvas></div>'
        : '<div class="graph-wrap"><div class="graph-label" style="color:var(--accent2)">PING (ms)</div><canvas id="ddgp'+idx+'" style="width:100%;height:28px;"></canvas></div>')
      +'</div>'
      +'</div>';
  }).join('');
  
  document.getElementById('d-devices').innerHTML = devHTML;

  // Redraw expanded graphs
  all.forEach(function(x, idx){
    if(expandedCards['dash-'+idx]){
      var ispc = !!(x.cpu_history);
      if(ispc){
        drawGraph(document.getElementById('ddgc'+idx), x.cpu_history||[], 'cpu');
        drawGraph(document.getElementById('ddgr'+idx), x.ram_history||[], 'ram');
      } else {
        drawGraph(document.getElementById('ddgp'+idx), x.ping_history||[], 'up');
      }
    }
  });

  var al=d.alerts||[];
  document.getElementById('d-alerts').innerHTML=al.length
    ?al.slice(0,6).map(alertHtml).join('')
    :'<div class="empty-state">\u2713 Tidak ada alert aktif.</div>';
  window._dashAll = all;
}

function openDashDetail(idx){
  var el=document.getElementById('ddext-'+idx);
  if(!el) return;
  var open=el.style.display==='none';
  el.style.display=open?'block':'none';
  expandedCards['dash-'+idx] = open;
  localStorage.setItem('mcrCards',JSON.stringify(expandedCards));
  
  var all=window._dashAll||[];
  var x=all[idx];
  if(open && x){
    var ispc=!!(x.cpu_history);
    setTimeout(function(){
      if(ispc){
        drawGraph(document.getElementById('ddgc'+idx), x.cpu_history||[], 'cpu');
        drawGraph(document.getElementById('ddgr'+idx), x.ram_history||[], 'ram');
      } else {
        drawGraph(document.getElementById('ddgp'+idx), x.ping_history||[], 'up');
      }
    }, 50);
  }
}

function renderMon(d){
  var wan=d.WAN||[];
  document.getElementById('m-wan-count').textContent=wan.length;
  document.getElementById('m-wan-list').innerHTML=wan.map(function(x,i){return devCard(x,i,'wan');}).join('');
  var dv=d.DEVICE||[];
  document.getElementById('m-dev-count').textContent=dv.length;
  document.getElementById('m-dev-list').innerHTML=dv.map(function(x,i){return devCard(x,i,'dev');}).join('');
  var pcs=d.PC||[];
  document.getElementById('m-pc-count').textContent=pcs.length;
  document.getElementById('m-pc-list').innerHTML=pcs.map(function(p,i){return pcCard(p,i);}).join('');
  pcs.forEach(function(p,i){
    drawGraph(document.getElementById('gc'+i),p.cpu_history||[],'cpu');
    drawGraph(document.getElementById('gr'+i),p.ram_history||[],'ram');
    drawGraph(document.getElementById('gn'+i),p.down_history||[],'down');
    drawGraph(document.getElementById('gu'+i),p.up_history||[],'up');
  });
  wan.forEach(function(p,i){ drawGraph(document.getElementById('gp-wan-'+i),p.ping_history||[],'up'); });
  dv.forEach(function(p,i){ drawGraph(document.getElementById('gp-dev-'+i),p.ping_history||[],'up'); });
}

function devCard(item,i,cat){
  var on=item.online, id=cat+'-'+i;
  var isExp = expandedCards['ext-'+id];
  var ext = '<div id="ext-'+id+'" style="display:'+(isExp?'block':'none')+'; margin-top:10px; padding-top:10px; border-top:1px solid rgba(255,255,255,0.1);">';
  ext += '<div class="graph-wrap"><div class="graph-label" style="color:var(--accent2)">PING (ms)</div><canvas id="gp-'+id+'"></canvas></div>';
  ext += '</div>';
  return '<div class="device-card '+(on?'online':'offline')+'">'
    +'<div class="dc-top"><div>'
    +'<div class="dc-name">'+esc(item.name)+'</div>'
    +'<div class="dc-ip">'+esc(item.ip)+'</div>'
    +'</div><div style="display:flex; gap:6px; align-items:center;">'
    +'<div class="badge '+(on?'badge-online':'badge-offline')+'">'+(on?'\u25cf ON':'\u25cf OFF')+'</div>'
    +'<button onclick="toggleCard(\'ext-'+id+'\')" style="background:rgba(255,255,255,0.1); border:none; color:#fff; border-radius:4px; padding:2px 8px; cursor:pointer; font-size:12px; font-weight:bold;">+</button>'
    +'</div></div>'
    +'<div class="dc-ping">PING: '+esc(item.ping)+'</div>'
    +ext
    +'</div>';
}

function pcCard(item,i){
  var on=item.online,cv=Number(item.cpu_value||0);
  var mc=cv>=90?'m-crit':cv>=75?'m-warn':'';
  var isExp = expandedCards['ext-pc-'+i];
  var ext = '<div id="ext-pc-'+i+'" style="display:'+(isExp?'block':'none')+'; margin-top:10px; padding-top:10px; border-top:1px solid rgba(255,255,255,0.1);">';
  if(item.gpus && item.gpus.length>0){
    ext += '<div style="font-size:9px; font-weight:800; color:var(--muted); margin-bottom:6px;">GPU</div>';
    item.gpus.forEach(function(g){
      ext += '<div style="font-size:10px; display:flex; justify-content:space-between; margin-bottom:4px; padding-bottom:4px; border-bottom:1px solid rgba(255,255,255,0.02);"><span>'+esc(g.name)+' ('+esc(g.temp)+')</span><span style="color:var(--accent2)">'+esc(g.load)+'</span></div>';
    });
  }
  if(item.apps && item.apps.length>0){
    ext += '<div style="font-size:9px; font-weight:800; color:var(--muted); margin-top:10px; margin-bottom:6px;">APPS</div>';
    item.apps.forEach(function(a){
      ext += '<div style="font-size:10px; display:flex; justify-content:space-between; margin-bottom:4px; padding-bottom:4px; border-bottom:1px solid rgba(255,255,255,0.02);"><span>'+esc(a.name)+'</span><span style="color:var(--muted)">C:'+esc(a.cpu)+' R:'+esc(a.ram)+'</span></div>';
    });
  }
  ext += '</div>';

  return '<div class="pc-card '+(on?'online':'offline')+'">'
    +'<div class="pc-header"><div>'
    +'<div class="pc-name">'+esc(item.name)+'</div>'
    +'<div class="pc-ip">'+esc(item.ip)+'</div>'
    +'</div><div style="display:flex; gap:6px; align-items:center;">'
    +'<div class="badge '+(on?'badge-online':'badge-offline')+'">'+(on?'ONLINE':'OFFLINE')+'</div>'
    +'<button onclick="toggleCard(\'ext-pc-'+i+'\')" style="background:rgba(255,255,255,0.1); border:none; color:#fff; border-radius:4px; padding:2px 8px; cursor:pointer; font-size:12px; font-weight:bold;">+</button>'
    +'</div></div>'
    +'<div class="pc-metrics">'
    +'<div class="metric '+mc+'"><div class="metric-label">CPU</div><div class="metric-value">'+esc(item.cpu||'--')+' <span style="font-size:9px;color:var(--muted);">'+esc(item.cpu_temp||'')+'</span></div></div>'
    +'<div class="metric"><div class="metric-label">RAM</div><div class="metric-value">'+esc(item.ram||'--')+'</div></div>'
    +'<div class="metric"><div class="metric-label">GPU</div><div class="metric-value">'+esc(item.gpu||'--')+'</div></div>'
    +'<div class="metric"><div class="metric-label">NET</div><div class="metric-value" style="font-size:9px">'+esc(item.net||'--')+'</div></div>'
    +'</div>'
    +'<div class="graph-row" style="margin-top:10px;">'
    +'<div class="graph-wrap"><div class="graph-label" style="color:var(--cpu)">CPU</div><canvas id="gc'+i+'"></canvas></div>'
    +'<div class="graph-wrap"><div class="graph-label" style="color:var(--ram)">RAM</div><canvas id="gr'+i+'"></canvas></div>'
    +'</div>'
    +'<div class="graph-row">'
    +'<div class="graph-wrap"><div class="graph-label" style="color:var(--down)">\u2193 DOWN</div><canvas id="gn'+i+'"></canvas></div>'
    +'<div class="graph-wrap"><div class="graph-label" style="color:var(--up)">\u2191 UP</div><canvas id="gu'+i+'"></canvas></div>'
    +'</div>'
    +ext
    +'</div>';
}

function renderMonLog(){
  var al=currentData?currentData.alerts||[]:[],el=document.getElementById('ml-list');
  el.innerHTML=al.length?al.map(alertHtml).join(''):'<div class="empty-state">\u2713 Tidak ada alert. Semua sistem normal.</div>';
}

function alertHtml(a){
  var cls='alert-critical',ico='\ud83d\udd34';
  if(a.level==='WARNING'){cls='alert-warning';ico='\ud83d\udfe1';}
  if(a.level==='RECOVERY'){cls='alert-recovery';ico='\ud83d\udfe2';}
  var t=new Date(a.timestamp*1000).toLocaleString('id-ID');
  return '<div class="alert-item '+cls+'">'
    +'<div class="alert-icon">'+ico+'</div>'
    +'<div class="alert-body">'
    +'<div class="alert-title">'+esc(a.device)+' \u2014 '+esc(a.level)+' ('+esc(a.type)+')</div>'
    +'<div class="alert-msg">'+esc(a.message)+'</div>'
    +'<div class="alert-time">'+t+' \u2022 '+esc(a.ip||'')+' \u2022 '+esc(a.category||'')+'</div>'
    +'</div></div>';
}

async function clearAlerts(){
  await fetch('/alerts/clear');
  if(currentData){currentData.alerts=[];renderMonLog();renderDash(currentData);}
}

async function loadATEM(){
  try{
    var r=await fetch('/atem/devices'),d=await r.json();
    atemDevices=d;
    var sel=document.getElementById('atem-dev-sel');
    sel.innerHTML=Object.entries(d).map(function(kv){
      return '<option value="'+esc(kv[0])+'">'+esc(kv[0])+' \u2014 '+esc(kv[1].ip)+'</option>';
    }).join('');
    if(Object.keys(d).length){
      currentATEM=Object.keys(d)[0];sel.value=currentATEM;onATEMChange();
    }
  }catch(e){}
}

function onATEMChange(){
  currentATEM=document.getElementById('atem-dev-sel').value;
  var dev=atemDevices[currentATEM];
  if(!dev)return;
  document.getElementById('atem-ip').textContent='IP: '+dev.ip+':'+dev.port;
  var me=document.getElementById('atem-me-sel');
  me.innerHTML='';
  for(var i=0;i<dev.me_count;i++)me.innerHTML+='<option value="'+i+'">ME '+(i+1)+'</option>';
  renderSources(dev.sources);
}

function renderSources(src){
  document.getElementById('atem-sources').innerHTML=Object.entries(src).map(function(kv){
    return '<button class="source-btn" id="src-'+kv[0]+'" onclick="switchATEM('+kv[0]+')">'
      +'<div class="source-id">#'+kv[0]+'</div>'
      +'<div class="source-name">'+esc(kv[1])+'</div>'
      +'</button>';
  }).join('');
}

async function switchATEM(srcId){
  var me=parseInt(document.getElementById('atem-me-sel').value)||0;
  var name=currentATEM,dev=atemDevices[name];
  if(!dev)return;
  var srcName=dev.sources[srcId]||srcId;
  if(!confirm('Switch '+name+'\nME'+(me+1)+' \u2192 #'+srcId+' ('+srcName+')?'))return;
  document.querySelectorAll('.source-btn').forEach(function(b){b.classList.remove('active');});
  var btn=document.getElementById('src-'+srcId);if(btn)btn.classList.add('active');
  var t=new Date().toLocaleTimeString('id-ID');
  try{
    var r=await fetch('/atem/switch?device='+encodeURIComponent(name)+'&me='+me+'&source='+srcId);
    var res=await r.json();
    addLog('atem-log',res.success,'['+t+'] '+(res.success?'\u2713':'\u2717')+' '+name+' ME'+(me+1)+' \u2192 #'+srcId+' '+srcName+(res.success?'':' \u2014 '+(res.error||'')));
  }catch(e){addLog('atem-log',false,'['+t+'] \u2717 Gagal: '+name);}
}

function renderCtrlPCs(d){
  var pcs=d.PC||[];
  document.getElementById('ctrl-pc-list').innerHTML=pcs.map(function(pc){
    var esc_ip=esc(pc.ip),esc_name=esc(pc.name);
    return '<div class="ctrl-pc-card '+(pc.online?'online':'offline')+'">'
      +'<div class="ctrl-pc-name">'+esc_name+'</div>'
      +'<div class="ctrl-pc-ip">'+esc_ip+'</div>'
      +'<div class="badge '+(pc.online?'badge-online':'badge-offline')+'">'+(pc.online?'ONLINE':'OFFLINE')+'</div>'
      +'<div class="ctrl-btns">'
      +'<button class="btn-power btn-on" onclick="pwrAction(\'on\',\''+pc.ip.replace(/\'/g,"\\'")+'\',\''+pc.name.replace(/\'/g,"\\'")+'\')">\u26cf ON</button>'
      +'<button class="btn-power btn-off" onclick="pwrAction(\'off\',\''+pc.ip.replace(/\'/g,"\\'")+'\',\''+pc.name.replace(/\'/g,"\\'")+'\')">\u23fc SHUTDOWN</button>'
      +'</div></div>';
  }).join('');
}

async function pwrAction(a,ip,name){
  var v=a==='on'?'menyalakan':'mematikan';
  if(!confirm('Yakin ingin '+v+'\n'+name+' ('+ip+')?'))return;
  var t=new Date().toLocaleTimeString('id-ID');
  try{
    var r=await fetch('/power?action='+a+'&ip='+encodeURIComponent(ip));
    var res=await r.json();
    addLog('power-log',res.success,'['+t+'] '+(res.success?'\u2713':'\u2717')+' '+a.toUpperCase()+' '+name+' ('+ip+')');
  }catch(e){addLog('power-log',false,'['+t+'] \u2717 Gagal: '+name);}
}

async function pwrAll(a){
  var t=new Date().toLocaleTimeString('id-ID');
  try{
    var r=await fetch('/power_all?action='+a);
    var res=await r.json();
    addLog('power-log',res.status==='OK','['+t+'] '+(res.status==='OK'?'\u2713':'\u2717')+' '+a.toUpperCase()+' ALL ('+res.success_count+' PC)');
  }catch(e){addLog('power-log',false,'['+t+'] \u2717 Gagal ALL');}
}

function addLog(id,ok,msg){
  var el=document.getElementById(id);
  var d=document.createElement('div');
  d.className='log-entry '+(ok?'success':'error');
  d.textContent=msg;
  el.prepend(d);
  while(el.children.length>30)el.removeChild(el.lastChild);
}

async function loadCtrlLog(){
  try{
    var r=await fetch('/log/control'),d=await r.json(),list=d.log||[];
    document.getElementById('cl-list').innerHTML=list.length?list.map(function(e){
      var t=new Date(e.timestamp*1000).toLocaleString('id-ID');
      return '<div class="alert-item '+(e.success?'alert-recovery':'alert-critical')+'">'
        +'<div class="alert-icon">'+(e.success?'\u2713':'\u2717')+'</div>'
        +'<div class="alert-body">'
        +'<div class="alert-title">'+esc(e.type)+' \u2014 '+esc(e.target)+'</div>'
        +'<div class="alert-msg">'+esc(e.detail)+'</div>'
        +'<div class="alert-time">'+t+'</div>'
        +'</div></div>';
    }).join(''):'<div class="empty-state">Belum ada aksi kontrol.</div>';
  }catch(e){}
}

async function browseNAS(path){
  currentNASPath=path;
  document.getElementById('nas-content').innerHTML='<div class="empty-state">Loading...</div>';
  try{
    var r=await fetch('/nas/browse?path='+encodeURIComponent(path));
    var d=await r.json();
    renderNAS(d);
  }catch(e){
    document.getElementById('nas-content').innerHTML='<div class="empty-state">\u26a0 Gagal akses NAS</div>';
  }
}

function renderNAS(d){
  document.getElementById('nas-path').value=d.path||'S:\\';
  localStorage.setItem('mcrNasPath', d.path||'S:\\');
  nasParent=d.parent||null;
  var back=document.getElementById('nas-back');
  back.style.display=nasParent?'inline-block':'none';
  if(d.error){
    document.getElementById('nas-content').innerHTML='<div class="empty-state">\u26a0 '+esc(d.error)+'</div>';
    return;
  }
  var items=d.items||[];
  currentNASItems=items;
  if(!items.length){
    document.getElementById('nas-content').innerHTML='<div class="empty-state">\ud83d\udcc2 Folder kosong.</div>';
    return;
  }
  var viewMode = localStorage.getItem('mcrNasView') || 'list';
  document.getElementById('nas-view-btn').innerHTML = viewMode==='list'?'&#9638; Grid':'&#9776; List';
  
  if(viewMode === 'grid'){
    var rows=items.map(function(item, i){
      var ext=item.name.split('.').pop().toLowerCase();
      var clickAttr='';
      if(item.is_dir){
        var safePath=encodeURIComponent(item.path);
        clickAttr='onclick="browseNAS(decodeURIComponent(\''+safePath+'\'))"';
      } else {
        clickAttr='onclick="openFileModal('+i+')"';
      }
      var isImg = ['jpg','jpeg','png','gif','webp'].indexOf(ext)>-1;
      var iconHtml = '';
      if(isImg){
        iconHtml = '<img src="/nas/download?path='+encodeURIComponent(item.path)+'" class="nas-tile-img" loading="lazy">';
      }else{
        var icon=item.is_dir?'\ud83d\udcc1':fIcon(item.name);
        iconHtml = '<div class="nas-tile-icon">'+icon+'</div>';
      }
      return '<div class="nas-tile" '+clickAttr+'>'
        + iconHtml
        + '<div class="nas-tile-name">'+esc(item.name)+'</div>'
        + '</div>';
    }).join('');
    document.getElementById('nas-content').innerHTML='<div class="nas-grid">'+rows+'</div>';
  } else {
    var rows=items.map(function(item, i){
      var icon=item.is_dir?'\ud83d\udcc1':fIcon(item.name);
      var ext=item.is_dir?'Folder':(item.name.split('.').pop().toUpperCase()||'FILE');
      var sz=item.is_dir?'&mdash;':fmtBytes(item.size);
      var clickAttr='';
      if(item.is_dir){
        var safePath=encodeURIComponent(item.path);
        clickAttr='onclick="browseNAS(decodeURIComponent(\''+safePath+'\'))"';
      } else {
        clickAttr='onclick="openFileModal('+i+')"';
      }
      return '<tr class="nas-row '+(item.is_dir?'dir-row':'')+'" '+clickAttr+'>'
        +'<td class="nas-name"><span>'+icon+'</span>'+esc(item.name)+'</td>'
        +'<td>'+ext+'</td><td>'+sz+'</td><td>'+esc(item.modified_str)+'</td>'
        +'</tr>';
    }).join('');
    document.getElementById('nas-content').innerHTML='<table class="nas-table">'
      +'<thead><tr><th>Nama</th><th>Tipe</th><th>Ukuran</th><th>Dimodifikasi</th></tr></thead>'
      +'<tbody>'+rows+'</tbody></table>';
  }
}

function toggleNasView(){
  var cur = localStorage.getItem('mcrNasView') || 'list';
  localStorage.setItem('mcrNasView', cur==='list'?'grid':'list');
  renderNAS({path: currentNASPath, parent: nasParent, items: currentNASItems});
}

function nasBack(){if(nasParent)browseNAS(nasParent);else browseNAS('S:\\');}

function openFileModal(index){
  var item = currentNASItems[index];
  if(!item) return;
  var path = item.path, name = item.name;
  var ext = name.split('.').pop().toLowerCase();
  var url = '/nas/download?path=' + encodeURIComponent(path);
  var html = '';
  if(['jpg','jpeg','png','gif','webp'].indexOf(ext) > -1){
    html = '<img src="'+url+'" style="max-width:100%; max-height:75vh; border-radius:8px;">';
  } else if(['mp4','mov','webm'].indexOf(ext) > -1){
    html = '<video controls src="'+url+'" style="max-width:100%; max-height:75vh; border-radius:8px;" autoplay></video>';
  } else {
    html = '<div style="padding:40px; text-align:center;"><div style="font-size:48px; margin-bottom:12px;">\ud83d\udcc4</div>'
         + '<div style="font-weight:700; margin-bottom:20px;">'+esc(name)+'</div>'
         + '<a href="'+url+'" target="_blank" style="display:inline-block; padding:10px 20px; background:var(--accent); color:#fff; text-decoration:none; border-radius:8px; font-weight:800;">Download File</a></div>';
  }
  
  var prevIndex = -1, nextIndex = -1;
  for(var j=index-1; j>=0; j--){ if(!currentNASItems[j].is_dir){ prevIndex=j; break; } }
  for(var j=index+1; j<currentNASItems.length; j++){ if(!currentNASItems[j].is_dir){ nextIndex=j; break; } }
  
  var prevBtn = prevIndex > -1 ? '<button onclick="openFileModal('+prevIndex+')" style="padding:8px 12px; border-radius:8px; border:1px solid var(--border); background:rgba(255,255,255,0.05); color:var(--text); cursor:pointer;">&larr; Prev</button>' : '';
  var nextBtn = nextIndex > -1 ? '<button onclick="openFileModal('+nextIndex+')" style="padding:8px 12px; border-radius:8px; border:1px solid var(--border); background:rgba(255,255,255,0.05); color:var(--text); cursor:pointer;">Next &rarr;</button>' : '';
  
  var m=document.getElementById('glassModal');
  var gc=document.querySelector('.glass-content');
  gc.style.maxWidth = '98vw';
  gc.style.maxHeight = '98vh';
  gc.style.width = 'auto';

  document.getElementById('glassTitle').textContent=name;
  var tb=document.getElementById('glassBody');
  tb.innerHTML = '<div style="text-align:center; padding:10px;">'+html+'</div>'
               + '<div style="display:flex; justify-content:space-between; align-items:center; margin-top:10px; padding-top:10px; border-top:1px solid rgba(255,255,255,0.1);">'
               + '<div>' + prevBtn + (prevBtn&&nextBtn?'<span style="margin:0 4px"></span>':'') + nextBtn + '</div>'
               + '<a href="'+url+'" download="'+name+'" style="color:var(--accent2); text-decoration:none; font-weight:700; font-size:12px;">\u2B07 Download Asli</a></div>';
  m.classList.add('active');
  window.currentNASIndex = index;
  window.nasPrevIndex = prevIndex;
  window.nasNextIndex = nextIndex;
}

window.addEventListener('keydown', function(e){
  var m=document.getElementById('glassModal');
  if(!m.classList.contains('active')) return;
  if(currentPage !== 'nas') return;
  if(e.key === 'ArrowLeft' && window.nasPrevIndex > -1){ openFileModal(window.nasPrevIndex); }
  if(e.key === 'ArrowRight' && window.nasNextIndex > -1){ openFileModal(window.nasNextIndex); }
});

function closeGlassModal(){
  var m=document.getElementById('glassModal');
  m.classList.remove('active');
  document.getElementById('glassBody').innerHTML='';
  var gc=document.querySelector('.glass-content');
  gc.style.maxWidth = '860px'; // Restore original size
  gc.style.maxHeight = '92vh';
  gc.style.width = '95%';
}

function uploadNAS(input){
  if(!input.files||!input.files[0]) return;
  var file=input.files[0];
  var path=currentNASPath;
  if(!path.endsWith('\\')) path+='\\';
  path+=file.name;
  
  // Show uploading state in glass modal
  var m=document.getElementById('glassModal');
  document.getElementById('glassTitle').textContent='Mengunggah...';
  document.getElementById('glassBody').innerHTML='<div style="padding:40px; text-align:center;"><div class="sys-dot" style="margin:0 auto 16px; width:24px; height:24px;"></div><div style="font-weight:700;">Sedang mengunggah '+esc(file.name)+'...</div><div style="font-size:11px; color:var(--muted); margin-top:8px;">Harap tunggu.</div></div>';
  m.classList.add('active');
  
  fetch('/nas/upload?path='+encodeURIComponent(path), {
    method: 'POST',
    body: file
  }).then(function(r){ return r.json(); }).then(function(d){
    if(d.success){
      document.getElementById('glassBody').innerHTML='<div style="padding:40px; text-align:center; color:var(--online); font-weight:800;">\u2714 Upload Berhasil!</div>';
      setTimeout(function(){ closeGlassModal(); browseNAS(currentNASPath); }, 1500);
    } else {
      document.getElementById('glassBody').innerHTML='<div style="padding:40px; text-align:center; color:var(--offline); font-weight:800;">\u2716 Gagal: '+esc(d.error)+'</div>';
    }
  }).catch(function(e){
    document.getElementById('glassBody').innerHTML='<div style="padding:40px; text-align:center; color:var(--offline); font-weight:800;">\u2716 Error jaringan</div>';
  });
  input.value='';
}

function drawGraph(canvas,data,type){
  if(!canvas)return;
  var w=canvas.offsetWidth||120;
  var h=canvas.offsetHeight||32;
  canvas.width=w; canvas.height=h;
  var ctx=canvas.getContext('2d');
  ctx.clearRect(0,0,w,h);
  if(!data||data.length===0)return;
  var max=Math.max.apply(null,data.concat([1]))*1.15;
  var colors={cpu:'#ffd43b',ram:'#4dabf7',down:'#22d87a',up:'#ff7f5c'};
  var color=colors[type]||'#fff';
  
  // Create moving effect by shifting X coordinate
  var timeOffset = (Date.now() % 1000) / 1000;
  var segmentWidth = w / (data.length - 1);
  
  // Fill gradient
  var grad=ctx.createLinearGradient(0,0,0,h);
  grad.addColorStop(0,color+'55'); grad.addColorStop(1,color+'00');
  ctx.beginPath();
  data.forEach(function(v,i){
    var x = ((i - 1) * segmentWidth) + (segmentWidth * (1 - timeOffset));
    var y=h-((v/max)*(h-4))-2;
    if(i===0) ctx.moveTo(0, y); // always start at left edge
    else ctx.lineTo(x,y);
  });
  ctx.lineTo(w,h); ctx.lineTo(0,h); ctx.closePath();
  ctx.fillStyle=grad; ctx.fill();
  // Line
  ctx.beginPath();
  data.forEach(function(v,i){
    var x = ((i - 1) * segmentWidth) + (segmentWidth * (1 - timeOffset));
    var y=h-((v/max)*(h-4))-2;
    if(i===0) ctx.moveTo(0, y);
    else ctx.lineTo(x,y);
  });
  ctx.strokeStyle=color; ctx.lineWidth=1.5; ctx.lineJoin='round'; ctx.stroke();
  if(canvas.mcrAnim) cancelAnimationFrame(canvas.mcrAnim);
  canvas.mcrAnim = requestAnimationFrame(function(){ drawGraph(canvas,data,type); });
}

function fmtSpd(v){
  if(v>=1e9)return(v/1e9).toFixed(2)+' Gbps';
  if(v>=1e6)return(v/1e6).toFixed(1)+' Mbps';
  if(v>=1e3)return(v/1e3).toFixed(1)+' Kbps';
  return Math.round(v)+' bps';
}
function fmtBytes(b){
  if(!b)return'0 B';
  var k=1024,s=['B','KB','MB','GB','TB'],i=Math.floor(Math.log(b)/Math.log(k));
  return(b/Math.pow(k,i)).toFixed(1)+' '+s[i];
}
function esc(v){
  if(v==null)return'';
  return String(v).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
function fIcon(n){
  var e=n.split('.').pop().toLowerCase();
  var m={mp4:'\ud83c\udfa5',mov:'\ud83c\udfa5',avi:'\ud83c\udfa5',mkv:'\ud83c\udfa5',
    mp3:'\ud83c\udfa7',wav:'\ud83c\udfa7',
    jpg:'\ud83d\uddbc',jpeg:'\ud83d\uddbc',png:'\ud83d\uddbc',gif:'\ud83d\uddbc',
    pdf:'\ud83d\udcc4',doc:'\ud83d\udcc4',docx:'\ud83d\udcc4',txt:'\ud83d\udcc4',
    xls:'\ud83d\udcc8',xlsx:'\ud83d\udcc8',csv:'\ud83d\udcc8',
    zip:'\ud83d\udce6',rar:'\ud83d\udce6','7z':'\ud83d\udce6',
    exe:'\u2699',bat:'\u2699',ps1:'\u2699',py:'\ud83d\udc0d'};
  return m[e]||'\ud83d\udcc4';
}

function toggleTheme(){
  var isDark = document.body.classList.contains('dark');
  setTheme(isDark ? 'light' : 'dark');
}

function setTheme(m){
  document.body.classList.toggle('dark',m==='dark');
  document.body.classList.toggle('light',m==='light');
  localStorage.setItem('mcrTheme',m);
}

var expandedCards=JSON.parse(localStorage.getItem('mcrCards')||'{}');
function toggleCard(id){
  expandedCards[id]=!expandedCards[id];
  localStorage.setItem('mcrCards',JSON.stringify(expandedCards));
  var el=document.getElementById(id);
  if(el)el.style.display=expandedCards[id]?'block':'none';
}

var savedTheme=localStorage.getItem('mcrTheme')||'dark';setTheme(savedTheme);
var savedPage=localStorage.getItem('mcrPage')||'dashboard';
currentNASPath=localStorage.getItem('mcrNasPath')||'S:\\';
document.getElementById('dynamic-ip').textContent = window.location.host;
navigate(savedPage);
loadData();
setInterval(loadData,1000);
setInterval(updateClock,1000);
updateClock();
window.addEventListener('resize',function(){
  if(currentData&&currentPage==='monitor')renderMon(currentData);
});

/* =================== DEVICE MANAGER ENGINE =================== */
var dmConfig = null;
async function loadDeviceManager(){
  try{
    var r = await fetch('/api/config');
    if(r.ok){
      dmConfig = await r.json();
      renderDeviceManager();
    }
  }catch(e){ console.error(e); }
}

function renderDeviceManager(){
  var html = '';
  var sel = document.getElementById('dm-group');
  sel.innerHTML = '';
  if(!dmConfig || !dmConfig.DEVICES) return;
  for(var g in dmConfig.DEVICES){
    sel.innerHTML += '<option value="'+esc(g)+'">'+esc(g)+'</option>';
    html += '<div style="margin-bottom:14px;">';
    html += '<div style="font-size:12px; font-weight:800; margin-bottom:8px; border-bottom:1px solid rgba(255,255,255,0.1); padding-bottom:4px;">GRUP: '+esc(g)+'</div>';
    var devs = dmConfig.DEVICES[g];
    for(var k in devs){
      var d = devs[k];
      var jstr = esc(JSON.stringify({group:g, name:k, ip:d.ip, type:d.type||d.role||'', mac:dmConfig.PC_MAC_ADDRESSES[d.ip]||''}));
      html += '<div style="display:flex; justify-content:space-between; align-items:center; background:rgba(255,255,255,0.04); padding:10px 14px; border-radius:8px; margin-bottom:6px;">';
      html += '<div>';
      html += '<div style="font-weight:800; font-size:13px; color:var(--text);">'+esc(k)+'</div>';
      html += '<div style="font-size:11px; color:var(--muted); font-family:\'JetBrains Mono\';">IP: '+esc(d.ip)+' | Tipe: '+esc(d.type||d.role||'N/A')+'</div>';
      html += '</div>';
      html += '<button onclick="openEditDevice(\''+jstr+'\')" style="padding:6px 12px; background:rgba(255,255,255,0.1); color:#fff; border:1px solid var(--border); border-radius:6px; cursor:pointer; font-weight:700; font-size:11px;">Edit</button>';
      html += '</div>';
    }
    html += '</div>';
  }
  sel.innerHTML += '<option value="__NEW__">+ Buat Grup Baru...</option>';
  document.getElementById('dev-mgr-list').innerHTML = html;
}

function openAddDevice(){
  document.getElementById('dm-modal-title').textContent = "Tambah Device Baru";
  document.getElementById('dm-old-group').value = "";
  document.getElementById('dm-old-name').value = "";
  document.getElementById('dm-name').value = "";
  document.getElementById('dm-ip').value = "";
  document.getElementById('dm-mac').value = "";
  document.getElementById('dm-type').value = "";
  document.getElementById('dm-btn-del').style.display = "none";
  
  document.getElementById('dm-group').onchange = function(){
    if(this.value === '__NEW__'){
      var ng = prompt("Masukkan nama grup baru:");
      if(ng) {
        this.innerHTML = '<option value="'+esc(ng)+'">'+esc(ng)+'</option>' + this.innerHTML;
        this.value = ng;
      } else {
        this.selectedIndex = 0;
      }
    }
    document.getElementById('dm-mac-wrap').style.display = (this.value==='PC')?'block':'none';
  };
  document.getElementById('dm-group').onchange();
  document.getElementById('dm-modal').style.display = 'flex';
}

function openEditDevice(jsonStr){
  var d = JSON.parse(jsonStr);
  document.getElementById('dm-modal-title').textContent = "Edit Device";
  document.getElementById('dm-old-group').value = d.group;
  document.getElementById('dm-old-name').value = d.name;
  document.getElementById('dm-group').value = d.group;
  document.getElementById('dm-name').value = d.name;
  document.getElementById('dm-ip').value = d.ip;
  document.getElementById('dm-mac').value = d.mac;
  document.getElementById('dm-type').value = d.type;
  document.getElementById('dm-btn-del').style.display = "block";
  
  document.getElementById('dm-group').onchange = function(){
    if(this.value === '__NEW__'){
      var ng = prompt("Masukkan nama grup baru:");
      if(ng) {
        this.innerHTML = '<option value="'+esc(ng)+'">'+esc(ng)+'</option>' + this.innerHTML;
        this.value = ng;
      } else {
        this.value = d.group;
      }
    }
    document.getElementById('dm-mac-wrap').style.display = (this.value==='PC')?'block':'none';
  };
  document.getElementById('dm-group').onchange();
  document.getElementById('dm-modal').style.display = 'flex';
}

async function saveDevice(){
  var og = document.getElementById('dm-old-group').value;
  var oname = document.getElementById('dm-old-name').value;
  var g = document.getElementById('dm-group').value;
  var name = document.getElementById('dm-name').value.trim();
  var ip = document.getElementById('dm-ip').value.trim();
  var mac = document.getElementById('dm-mac').value.trim();
  var type = document.getElementById('dm-type').value.trim();
  
  if(!name || !ip || !g || g==='__NEW__'){ alert("Data tidak lengkap!"); return; }
  
  if(og && oname && (og !== g || oname !== name)){
    delete dmConfig.DEVICES[og][oname];
  }
  if(!dmConfig.DEVICES[g]) dmConfig.DEVICES[g] = {};
  dmConfig.DEVICES[g][name] = {ip: ip, type: type};
  if(g === 'PC'){
    dmConfig.DEVICES[g][name].role = type;
    delete dmConfig.DEVICES[g][name].type;
    dmConfig.PC_MAC_ADDRESSES[ip] = mac;
  }
  await sendConfigUpdate();
}

async function deleteDevice(){
  var og = document.getElementById('dm-old-group').value;
  var oname = document.getElementById('dm-old-name').value;
  if(!og || !oname) return;
  if(!confirm("Yakin hapus "+oname+"?")) return;
  
  delete dmConfig.DEVICES[og][oname];
  if(Object.keys(dmConfig.DEVICES[og]).length === 0){
    delete dmConfig.DEVICES[og]; // remove empty group
  }
  await sendConfigUpdate();
}

async function sendConfigUpdate(){
  try{
    var r = await fetch('/api/config', {
      method: 'POST',
      body: JSON.stringify(dmConfig),
      headers: {'Content-Type': 'application/json'}
    });
    if(r.ok){
      document.getElementById('dm-modal').style.display='none';
      alert('Konfigurasi berhasil disimpan! Reload sistem...');
      renderDeviceManager();
    }else{
      alert('Gagal menyimpan konfigurasi');
    }
  }catch(e){
    alert('Error: '+e);
  }
}

/* =================== DYNAMIC ISLAND ENGINE =================== */
(function(){
  var QUEUE=[];
  var SHOWN_IDS=new Set();
  var diVisible=false;
  var diExpanded=false;
  var diTimer=null;
  var diCollapseTimer=null;
  var DISMISS_MS=6000;
  var COLLAPSED_MS=2200;

  var container=document.getElementById('diContainer');
  var pill=document.getElementById('diPill');

  function cfg(level){
    var map={
      CRITICAL:{cls:'critical', dot:'c-critical', icon:'\uD83D\uDD34', label:'KRITIS'},
      WARNING: {cls:'warning',  dot:'c-warning',  icon:'\uD83D\uDFE1', label:'PERINGATAN'},
      RECOVERY:{cls:'recovery', dot:'c-recovery', icon:'\uD83D\uDFE2', label:'PULIH'}
    };
    return map[level]||map['CRITICAL'];
  }

  function updateBadge(){
    var old=pill.querySelector('.di-queue-badge');
    if(old)old.remove();
    if(QUEUE.length>0){
      var b=document.createElement('div');
      b.className='di-queue-badge';
      b.textContent=QUEUE.length;
      pill.appendChild(b);
    }
  }

  function showNext(){
    if(!QUEUE.length){dismiss();return;}
    var a=QUEUE.shift();
    updateBadge();

    var c=cfg(a.level);
    // pill class
    pill.className='di-pill '+c.cls;
    // collapsed
    document.getElementById('diDot').className='di-dot '+c.dot;
    document.getElementById('diMiniText').textContent=esc(a.device)+' '+c.label;
    // expanded
    document.getElementById('diIcon').textContent=c.icon;
    document.getElementById('diTitle').textContent=esc(a.device)+' \u2014 '+esc(a.level);
    document.getElementById('diMsg').textContent=esc(a.message);
    document.getElementById('diTimeEl').textContent=new Date(a.timestamp*1000).toLocaleTimeString('id-ID');

    if(!diVisible){
      container.style.display='flex';
      container.classList.remove('leaving');
      // force reflow
      void container.offsetWidth;
      container.classList.add('entering');
      diVisible=true;
    }

    // auto expand
    pill.classList.add('expanded');
    diExpanded=true;

    clearTimeout(diCollapseTimer);
    clearTimeout(diTimer);

    // auto-collapse after COLLAPSED_MS
    diCollapseTimer=setTimeout(function(){
      pill.classList.remove('expanded');
      diExpanded=false;
      // dismiss or next after 2.5s idle
      diTimer=setTimeout(function(){
        if(QUEUE.length>0){showNext();}
        else{dismiss();}
      },2500);
    },COLLAPSED_MS);
  }

  function dismiss(){
    if(!diVisible)return;
    clearTimeout(diTimer);clearTimeout(diCollapseTimer);
    pill.classList.remove('expanded');diExpanded=false;
    container.classList.remove('entering');
    void container.offsetWidth;
    container.classList.add('leaving');
    setTimeout(function(){
      container.style.display='none';
      container.classList.remove('leaving');
      diVisible=false;
    },400);
  }

  // public toggle on click
  window.diToggle=function(){
    if(diExpanded){
      clearTimeout(diCollapseTimer);
      pill.classList.remove('expanded');
      diExpanded=false;
      clearTimeout(diTimer);
      diTimer=setTimeout(function(){
        if(QUEUE.length>0)showNext();else dismiss();
      },2500);
    }else{
      clearTimeout(diTimer);clearTimeout(diCollapseTimer);
      pill.classList.add('expanded');
      diExpanded=true;
      diCollapseTimer=setTimeout(function(){
        pill.classList.remove('expanded');diExpanded=false;
        diTimer=setTimeout(function(){
          if(QUEUE.length>0)showNext();else dismiss();
        },2500);
      },COLLAPSED_MS);
    }
  };

  // hook into loadData — watch for new alerts
  var _origLoad=loadData;
  var lastAlertCount=0;

  loadData=async function(){
    await _origLoad();
    if(!currentData)return;
    var alerts=currentData.alerts||[];
    // only fire DI for brand-new ones (by id)
    alerts.forEach(function(a){
      if(SHOWN_IDS.has(a.id))return;
      SHOWN_IDS.add(a.id);
      // only CRITICAL / WARNING / RECOVERY
      if(a.level==='CRITICAL'||a.level==='WARNING'||a.level==='RECOVERY'){
        QUEUE.push(a);
      }
    });
    if(QUEUE.length>0&&!diVisible){showNext();}
    else if(QUEUE.length>0&&diVisible){updateBadge();}
    // keep SHOWN_IDS bounded
    if(SHOWN_IDS.size>500){
      var arr=Array.from(SHOWN_IDS);
      SHOWN_IDS=new Set(arr.slice(arr.length-200));
    }
  };

})();
</script>
</body>
</html>

"""


# ============================================================
# HTTP REQUEST HANDLER
# ============================================================

class MCRRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def send_response_data(self, data, status=200, content_type="application/json"):
        if isinstance(data, (bytes, bytearray)):
            body = data
        elif isinstance(data, str):
            body = data.encode("utf-8")
        else:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        ct = content_type + ("" if "image" in content_type else "; charset=utf-8")
        self.send_header("Content-Type", ct)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path   = parsed.path
        query  = urllib.parse.parse_qs(parsed.query)
        try:
            if path == "/nas/upload":
                target_path = query.get("path", [""])[0]
                if not target_path:
                    self.send_response_data({"success": False, "error": "No path provided"}, 400)
                    return
                # Security check
                abs_target = os.path.abspath(target_path)
                nas_abs = os.path.abspath(NAS_ROOT)
                if not abs_target.lower().startswith(nas_abs.lower()):
                    self.send_response_data({"success": False, "error": "Access denied"}, 403)
                    return
                length = int(self.headers.get("Content-Length", 0))
                if length == 0:
                    self.send_response_data({"success": False, "error": "Empty file"}, 400)
                    return
                file_data = self.rfile.read(length)
                with open(abs_target, "wb") as f:
                    f.write(file_data)
                self.send_response_data({"success": True})
                return
            if path == "/api/config":
                length = int(self.headers.get("Content-Length", 0))
                if length == 0:
                    self.send_response_data({"success": False, "error": "Empty body"}, 400)
                    return
                body_data = self.rfile.read(length).decode("utf-8")
                new_cfg = json.loads(body_data)
                if save_config(new_cfg):
                    self.send_response_data({"success": True})
                else:
                    self.send_response_data({"success": False, "error": "Failed to save config"}, 500)
                return
        except Exception as e:
            print(f"[HTTP POST ERROR] {e}")
            self.send_response_data({"status": "ERROR", "message": str(e)}, 500)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path   = parsed.path
        query  = urllib.parse.parse_qs(parsed.query)
        try:
            if path == "/":
                self.send_response_data(HTML, 200, "text/html")
                return
            if path == "/logo.png":
                if os.path.exists(LOGO_PATH):
                    with open(LOGO_PATH, "rb") as f:
                        self.send_response_data(f.read(), 200, "image/png")
                else:
                    self.send_response_data({"status": "NOT_FOUND"}, 404)
                return
            if path == "/data":
                self.send_response_data(state)
                return
            if path == "/health":
                self.send_response_data({"status": "ONLINE", "server": SERVER_IP, "name": MCR_NAME, "version": MCR_VERSION, "timestamp": time.time()})
                return
            if path == "/devices":
                self.send_response_data(DEVICES)
                return
            if path == "/alerts":
                self.send_response_data({"alerts": state.get("alerts", [])})
                return
            if path == "/api/config":
                self.send_response_data({"DEVICES": DEVICES, "PC_MAC_ADDRESSES": PC_MAC_ADDRESSES, "ATEM_SWITCHERS": ATEM_SWITCHERS})
                return
            if path == "/alerts/clear":
                state["alerts"] = []
                self.send_response_data({"status": "OK"})
                return
            if path == "/power":
                action  = query.get("action", [""])[0]
                ip      = query.get("ip",     [""])[0]
                success = False
                if action == "on":
                    mac = PC_MAC_ADDRESSES.get(ip, "")
                    if mac: success = send_wol(mac)
                    else:   print(f"[POWER] No MAC for {ip}")
                elif action == "off":
                    success = shutdown_pc(ip)
                log_control(action.upper(), ip, f"PC {action.upper()} via web", success)
                self.send_response_data({"status": "OK", "success": success, "action": action, "ip": ip})
                return
            if path == "/power_all":
                action = query.get("action", [""])[0]; count = 0
                if action == "on":
                    for ip, mac in PC_MAC_ADDRESSES.items():
                        if mac and send_wol(mac): count += 1
                elif action == "off":
                    for ip in PC_MAC_ADDRESSES:
                        if shutdown_pc(ip): count += 1
                log_control(f"{action.upper()}_ALL", "ALL_PC", f"Power {action} all PCs", count > 0)
                self.send_response_data({"status": "OK", "action": action, "success_count": count})
                return
            if path == "/atem/devices":
                out = {}
                for name, dev in ATEM_SWITCHERS.items():
                    out[name] = {"ip": dev["ip"], "port": dev["port"], "me_count": dev["me_count"],
                                 "sources": {str(k): v for k, v in dev["sources"].items()}}
                self.send_response_data(out)
                return
            if path == "/atem/switch":
                device_name = query.get("device", [""])[0]
                me_index    = int(query.get("me",     ["0"])[0])
                source_id   = int(query.get("source", ["0"])[0])
                if device_name not in ATEM_SWITCHERS:
                    self.send_response_data({"success": False, "error": "Device not found"})
                    return
                dev = ATEM_SWITCHERS[device_name]
                print(f"[ATEM] Switch {device_name} ME{me_index+1} -> Source {source_id}")
                success, msg = atem_switch_source(dev["ip"], dev["port"], me_index, source_id)
                src_name = dev["sources"].get(source_id, str(source_id))
                log_control("ATEM_SWITCH", device_name, f"ME{me_index+1} -> #{source_id} {src_name}", success)
                self.send_response_data({"success": success, "error": msg if not success else "", "device": device_name, "me": me_index, "source": source_id})
                return
            if path == "/log/control":
                self.send_response_data({"log": control_log})
                return
            if path == "/nas/browse":
                browse_path = query.get("path", [NAS_ROOT])[0]
                self.send_response_data(browse_nas(browse_path))
                return
            if path == "/nas/download":
                import shutil
                target_path = query.get("path", [""])[0]
                if not target_path:
                    self.send_response_data({"error": "No path provided"}, 400)
                    return
                abs_target = os.path.abspath(target_path)
                nas_abs = os.path.abspath(NAS_ROOT)
                if not abs_target.lower().startswith(nas_abs.lower()):
                    self.send_response_data({"error": "Access denied"}, 403)
                    return
                if not os.path.exists(abs_target) or os.path.isdir(abs_target):
                    self.send_response_data({"error": "File not found"}, 404)
                    return
                
                ext = abs_target.split('.')[-1].lower() if '.' in abs_target else ''
                ct = "application/octet-stream"
                if ext in ['jpg', 'jpeg']: ct = "image/jpeg"
                elif ext == 'png': ct = "image/png"
                elif ext == 'gif': ct = "image/gif"
                elif ext == 'mp4': ct = "video/mp4"
                elif ext == 'mov': ct = "video/quicktime"
                elif ext in ['txt', 'log']: ct = "text/plain"
                elif ext == 'pdf': ct = "application/pdf"
                
                try:
                    size = os.path.getsize(abs_target)
                    self.send_response(200)
                    self.send_header("Content-Type", ct)
                    self.send_header("Content-Length", str(size))
                    self.send_header("Access-Control-Allow-Origin", "*")
                    if ct == "application/octet-stream":
                        self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(abs_target)}"')
                    else:
                        self.send_header("Content-Disposition", f'inline; filename="{os.path.basename(abs_target)}"')
                    self.end_headers()
                    with open(abs_target, "rb") as f:
                        shutil.copyfileobj(f, self.wfile)
                except BrokenPipeError:
                    pass # Client disconnected during download
                return
            if path == "/server":
                self.send_response_data({"name": MCR_NAME, "version": MCR_VERSION, "ip": SERVER_IP,
                                         "web": f"http://{SERVER_IP}:{SERVER_PORT}", "agent": AGENT_PORT})
                return
            self.send_response_data({"status": "NOT_FOUND", "path": path}, 404)
        except Exception as e:
            print(f"[HTTP ERROR] {e}")
            self.send_response_data({"status": "ERROR", "message": str(e)}, 500)


# ============================================================
# SERVER STARTUP
# ============================================================

def run_web_server():
    try:
        server = HTTPServer((SERVER_HOST, SERVER_PORT), MCRRequestHandler)
        print("\n" + "="*46)
        print("  MCR WEB SERVER v2.0")
        print("="*46)
        print(f"  Local : http://localhost:{SERVER_PORT}")
        print(f"  LAN   : http://{SERVER_IP}:{SERVER_PORT}")
        print("="*46 + "\n")
        server.serve_forever()
    except Exception as e:
        print(f"[WEB ERROR] {e}")

def main():
    print("\n" + "="*46)
    print("      MCR INFORMATION SYSTEM v2.0")
    print("="*46)
    print(f"  Server IP : {SERVER_IP}")
    print(f"  Web Port  : {SERVER_PORT}")
    print(f"  NAS Root  : {NAS_ROOT}")
    print()
    print("  Monitoring: WAN | Blackmagic | MCR PC")
    print("  Control  : ATEM Switching | WOL | Shutdown")
    print(f"  Storage  : NAS Browser ({NAS_ROOT})")
    print()
    print(f"  Web: http://{SERVER_IP}:{SERVER_PORT}")
    print("="*46 + "\n")

    web_thread = threading.Thread(target=run_web_server, daemon=True)
    web_thread.start()
    try:
        asyncio.run(monitor())
    except KeyboardInterrupt:
        print("\n[MCR] Server stopped.")

if __name__ == "__main__":
    main()
