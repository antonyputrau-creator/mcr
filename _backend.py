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
CONTROL_LOG = []
NAS_LOG = []
MAX_LOGS = 50

LOGO_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.png")
NAS_ROOT  = "S:\\"

import json
import os
import time

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server_config.json")

def load_config():
    global DEVICES, PC_MAC_ADDRESSES, ATEM_SWITCHERS, WAN_MAPPING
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
        },
        "WAN_MAPPING": {
            "WAN 1": {"index": 7, "capacity_mbps": 100},
            "WAN 2": {"index": 6, "capacity_mbps": 200},
            "WAN 3": {"index": 8, "capacity_mbps": 100}
        }
    }
    
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                DEVICES = data.get("DEVICES", default_config["DEVICES"])
                PC_MAC_ADDRESSES = data.get("PC_MAC_ADDRESSES", default_config["PC_MAC_ADDRESSES"])
                ATEM_SWITCHERS = data.get("ATEM_SWITCHERS", default_config["ATEM_SWITCHERS"])
                WAN_MAPPING = data.get("WAN_MAPPING", default_config["WAN_MAPPING"])
                return
        except Exception as e:
            print(f"[CONFIG ERROR] Failed to load config: {e}. Using defaults.")
    
    DEVICES = default_config["DEVICES"]
    PC_MAC_ADDRESSES = default_config["PC_MAC_ADDRESSES"]
    ATEM_SWITCHERS = default_config["ATEM_SWITCHERS"]
    WAN_MAPPING = default_config["WAN_MAPPING"]
    save_config({"DEVICES": DEVICES, "PC_MAC_ADDRESSES": PC_MAC_ADDRESSES, "ATEM_SWITCHERS": ATEM_SWITCHERS, "WAN_MAPPING": WAN_MAPPING})

def save_config(config_data):
    global DEVICES, PC_MAC_ADDRESSES, ATEM_SWITCHERS, WAN_MAPPING
    if os.path.exists(CONFIG_FILE):
        import shutil
        shutil.copy2(CONFIG_FILE, CONFIG_FILE + ".bak")
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config_data, f, indent=4)
        DEVICES = config_data.get("DEVICES", DEVICES)
        PC_MAC_ADDRESSES = config_data.get("PC_MAC_ADDRESSES", PC_MAC_ADDRESSES)
        ATEM_SWITCHERS = config_data.get("ATEM_SWITCHERS", ATEM_SWITCHERS)
        WAN_MAPPING = config_data.get("WAN_MAPPING", WAN_MAPPING)
        return True
    except Exception as e:
        print(f"[CONFIG ERROR] Failed to save: {e}")
        return False

# Initialize globals
DEVICES = {}
PC_MAC_ADDRESSES = {}
ATEM_SWITCHERS = {}
WAN_MAPPING = {}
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
ruijie_snmp_cache = {}
ruijie_snmp_state = {
    "status": "UNKNOWN",
    "wan_data": {},
    "fails": 0
}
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

async def snmp_discover_interfaces():
    print("\n" + "="*50)
    print("=== SNMP INTERFACE DISCOVERY ===")
    print("="*50)
    cmd = [
        r"C:\MCR-SNMP\snmpwalk.exe",
        "-r:192.168.223.1", "-v:3",
        "-sn:Servermedia789789", "-ap:SHA", "-aw:Hte789789",
        "-pp:AES128", "-pw:Hte789789",
        "-os:.1.3.6.1.2.1.2.2.1.2"
    ]
    try:
        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        stdout, _ = await process.communicate()
        text = stdout.decode("utf-8", errors="ignore")
        for line in text.split("\n"):
            if "OID=" in line and "Value=" in line:
                print(line.strip())
    except Exception as e:
        print("Discovery failed:", e)
    print("================================\n")

async def snmp_polling_task():
    global ruijie_snmp_state
    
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

    while True:
        await asyncio.sleep(1)
        now = time.time()
        success_count = 0
        new_wan_data = {}
        
        for wan_id, wan_cfg in WAN_MAPPING.items():
            idx = wan_cfg.get("index", 0)
            if idx == 0: continue
            
            oid_in = f".1.3.6.1.2.1.31.1.1.1.6.{idx}"
            oid_out = f".1.3.6.1.2.1.31.1.1.1.10.{idx}"
            
            v_in = await get_oid(oid_in)
            v_out = await get_oid(oid_out)
            
            if v_in is not None and v_out is not None:
                success_count += 1
                prev = ruijie_snmp_cache.get(wan_id, {"in": 0, "out": 0, "time": 0})
                dl_mbps = 0.0
                ul_mbps = 0.0
                
                if prev["time"] > 0:
                    dt = now - prev["time"]
                    if dt > 0:
                        if v_in < prev["in"] or v_out < prev["out"]:
                            pass 
                        else:
                            diff_in = v_in - prev["in"]
                            diff_out = v_out - prev["out"]
                            dl_mbps = round(((diff_in * 8) / dt) / 1_000_000, 2)
                            ul_mbps = round(((diff_out * 8) / dt) / 1_000_000, 2)
                
                cap = wan_cfg.get("capacity_mbps", 100)
                tot = round(dl_mbps + ul_mbps, 2)
                
                new_wan_data[wan_id] = {
                    "status": "online",
                    "download_mbps": dl_mbps,
                    "upload_mbps": ul_mbps,
                    "total_mbps": tot,
                    "capacity_mbps": cap,
                    "utilization_percent": min(round((tot / cap) * 100, 2) if cap > 0 else 0, 100)
                }
                ruijie_snmp_cache[wan_id] = {"in": v_in, "out": v_out, "time": now}
            else:
                if wan_id in ruijie_snmp_cache:
                    ruijie_snmp_cache[wan_id]["time"] = now
                new_wan_data[wan_id] = {
                    "status": "error",
                    "download_mbps": "N/A",
                    "upload_mbps": "N/A",
                    "total_mbps": "N/A",
                    "capacity_mbps": wan_cfg.get("capacity_mbps", 100),
                    "utilization_percent": 0
                }

        if success_count > 0:
            ruijie_snmp_state["fails"] = 0
            ruijie_snmp_state["status"] = "ONLINE"
        else:
            ruijie_snmp_state["fails"] += 1
            if ruijie_snmp_state["fails"] >= 5:
                ruijie_snmp_state["status"] = "OFFLINE"
            elif ruijie_snmp_state["fails"] >= 3:
                ruijie_snmp_state["status"] = "WARNING"
                
        ruijie_snmp_state["wan_data"] = new_wan_data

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
    asyncio.create_task(snmp_discover_interfaces())
    asyncio.create_task(snmp_polling_task())
    
    while True:
        tasks = [do_ping(cat, name, cfg.get("ip","")) for cat, devs in DEVICES.items() for name, cfg in devs.items()]
        
        pc_ips = [cfg.get("ip","") for cat, devs in DEVICES.items() if cat == "PC" for name, cfg in devs.items() if cfg.get("ip","")]
        pc_stats_results = {}
        async def fetch_pc(ip):
            try: pc_stats_results[ip] = await asyncio.to_thread(fetch_pc_stats, ip)
            except: pc_stats_results[ip] = None

        ping_results, _ = await asyncio.gather(
            asyncio.gather(*tasks),
            asyncio.gather(*(fetch_pc(ip) for ip in pc_ips))
        )
        
        
        new_state = {
            "server": {"name": MCR_NAME, "ip": SERVER_IP, "version": MCR_VERSION, "status": "ONLINE", "timestamp": time.time()},
            "WAN": [], "PC": [], "DEVICE": [],
            "summary": {"total": 0, "online": 0, "offline": 0, "pc_total_down": 0, "pc_total_up": 0, "pc_total_net": "D: 0 Mbps | U: 0 Mbps"},
            "alerts": state.get("alerts", []),
            "CONTROL_LOG": list(CONTROL_LOG),
            "NAS_LOG": list(NAS_LOG)
        }
        total_down = 0; total_up = 0
        for cat, name, ip, ping_value_str, online, time_ms in ping_results:
            key = f"{cat}:{name}"
            
            ping_hist = push_history(ping_history, key, 0)
            if online: ping_hist[-1] = time_ms
            
            item = {"name": name, "ip": ip, "online": online, "ping": ping_value_str, "ping_history": list(ping_hist)}
            
            # Inject Ruijie data if applicable
            if cat == "WAN" and "RUIJIE" in name.upper():
                item["wan_data"] = ruijie_snmp_state
                item["ping"] = f"{item['ping']} (Status: {ruijie_snmp_state['status']})"
                item["cpu"] = "--%"
                item["ram"] = "--%"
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
        await asyncio.sleep(0.5)

