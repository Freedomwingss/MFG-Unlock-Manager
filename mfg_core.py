#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mfg_core.py — MFG Unlock Manager 核心逻辑
扫描 Steam 库 / 分析游戏是否支持 DLSS 多帧生成解锁 / 拉取最新 release / 安装与卸载
纯标准库，无第三方依赖。
"""

import ctypes
import ctypes.wintypes
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import tarfile
import urllib.request
import zipfile
import zlib
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# 常量
# --------------------------------------------------------------------------

APP_NAME = "MFG Unlock Manager"
def _read_version():
    """优先读 exe 旁的 VERSION；打包后读内嵌副本，都没有则用兜底值"""
    bases = [_base_dir(), getattr(sys, "_MEIPASS", ""),
             os.path.dirname(os.path.abspath(__file__))]
    for base in bases:
        if not base:
            continue
        try:
            with open(os.path.join(base, "VERSION"), "r", encoding="utf-8") as f:
                v = f.read().strip()
            if v:
                return v
        except OSError:
            continue
    return "1.0.0"

REPO = "mavismmg/MFGAdaUnlock-RenoDx"
GH_API = f"https://api.github.com/repos/{REPO}/releases/latest"
ADDON_NAME = "renodx-mfgunlock.addon64"

def _base_dir():
    """便携式：数据放在程序旁边，不占 C 盘"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


APP_DATA = os.path.join(_base_dir(), "data")
APP_VERSION = _read_version()
CACHE_DIR = os.path.join(APP_DATA, "cache")
# 改动主程序/dll 识别逻辑时 +1，旧缓存自动失效
CACHE_VERSION = 7
BACKUP_DIR = os.path.join(APP_DATA, "backup")
CONFIG_PATH = os.path.join(APP_DATA, "config.json")

DEFAULT_LIBS = [
    r"F:\Steam\steamapps\common",
    r"G:\SteamLibrary\steamapps\common",
]

# 卸载/备份时纳入的文件（只移入备份，不硬删）
MOD_FILES = (
    ADDON_NAME,
    "MFGAdaUnlock.ini",
    "MFGAdaUnlock-XeMFG.log",
    "MFGAdaUnlock-XeMFG-compatibility.json",
    "MFGAdaUnlock.profiles.json",
    # 1.9+ 新增产物
    "MFGAdaUnlock-hang.txt",          # 卡死记录（1.11）
    "MFGAdaUnlock-crash.txt",         # 崩溃记录（1.10，CrashDump=1）
    "sl.log",                          # Streamline 自己的日志（1.10，StreamlineLog=1）
    "MFGUnlock-Core.log",              # 独立版自己的日志（1.12.2）
    "MFGUnlock-Core.ini",              # 独立版自己的配置（1.13）
    "MFGUnlock-FrameWarp-trace.csv",   # Frame Warp 调试轨迹（1.13）
    "MFGUnlock32.log",                 # 32 位方案日志（2.1）
)

# 1.10.1 起面板可把 Streamline 运行时装到游戏目录的这个子文件夹
STREAMLINE_DIR = "MFGUnlock-Streamline"

# 上游固定要求 Streamline 2.14.16 的这六个文件，放在 exe 旁边的 MFGUnlock-Streamline
STREAMLINE_VERSION = "2.14.16"
STREAMLINE_FILES = (
    "sl.interposer.dll", "sl.common.dll", "sl.dlss_g.dll",
    "sl.reflex.dll", "sl.pcl.dll", "nvngx_dlssg.dll",
    # 2.0 起：无 DLSS 游戏里跑 DLSS/DLAA 需要这两个
    "sl.dlss.dll", "nvngx_dlss.dll",
)
STREAMLINE_LICENSE = "license.txt"
MOD_DIRS = (STREAMLINE_DIR, "MFGUnlock-Helper64")   # MFGUnlock-Helper64：2.1 的 32 位助手目录
HANG_FILE = "MFGAdaUnlock-hang.txt"
CRASH_FILE = "MFGAdaUnlock-crash.txt"
INI_FILE = "MFGAdaUnlock.ini"

# 1.12.2 的单文件独立版：不需要 ReShade，改名成代理 DLL 放到 exe 旁边
STANDALONE_NAME = "mfgunlock-standalone.dll"
PROXY_NAMES = ("dxgi.dll", "winmm.dll", "dinput8.dll", "version.dll")

# 一键安装放进去的 Intel 运行时
INTEL_FILES = ("libxess_fg.dll", "libxell.dll")

# 安装清单：记录这次到底往游戏目录写了什么，卸载按它逐项还原
MANIFEST_DIR = os.path.join(APP_DATA, "manifests")

# 上游 1.9+ 的三种帧生成方式（面板里的名字）
METHODS = ("DLSS-G", "XeMFG", "XeMFG DLSS-G")

# 1.12 的 DLSS 5 神经渲染：上游不提供、也不下载这个运行时，玩家自备
NR_DLL = "nvngx_dlssnr.dll"

# 1.13 的 Reflex 2 Frame Warp：NVIDIA 的签名运行时，上游同样不提供、不分发
LATEWARP_DLL = "nvngx_latewarp.dll"
LIB_HINT = []          # 由界面层填入 Steam 库列表，供查找 THE FINALS 用

# OptiScaler 会接管 DLSS / 帧生成，把游戏的 nvngx_* 换成自己的代理
OPTISCALER_MARKS = ("optiscaler.ini", "optiscaler.log")

DLL_TARGETS = (
    "nvngx_dlssg.dll",
    "sl.dlss_g.dll",
    "sl.interposer.dll",
    "libxess_fg.dll",
    "libxell.dll",
    "nvngx_dlss.dll",        # DLSS 超分：1.10 起「Add frame generation」靠它喂帧生成
    NR_DLL,                  # DLSS 5 神经渲染运行时（1.12）
)

# XeMFG DLSS-G（1.10 之前的名字叫 XMX）要求的 Intel 运行时版本
INTEL_XESS_VER = (1, 3, 1, 78)
INTEL_XELL_VER = (1, 3, 2, 10)

# 作者 README 中标记为 Working 的游戏（小写关键词匹配）
VERIFIED_DLSSG = [
    "stalker 2", "s.t.a.l.k.e.r", "god of war ragnar", "death stranding 2",
    "clair obscur", "last of us part ii", "resident evil requiem", "pragmata",
    "cyberpunk 2077", "alan wake 2", "dragon's dogma 2", "dragons dogma 2",
    "starfield", "spider-man 2", "spiderman 2", "mortal shell", "black myth",
    "assetto corsa", "indiana jones", "silent hill 2", "forza horizon",
    "assassin's creed shadows", "assassins creed shadows", "stellar blade",
    "doom the dark ages", "horizon forbidden west", "avatar frontiers",
    "borderlands 4", "payday 3", "ghost of tsushima", "gothic 1 remake",
    "dying light the beast", "onimusha", "monster hunter wilds",
    "star wars outlaws", "phantom blade zero", "影之刃零", "control resonant",
]
VERIFIED_XEMFG = [
    "witcher 3", "red dead redemption 2", "elden ring", "metro exodus",
    "ghostrunner 2", "darktide", "kingdom come", "mafia the old country",
]

MAX_SCAN_FILES = 400000


# --------------------------------------------------------------------------
# Win32 小工具
# --------------------------------------------------------------------------

def file_version(path):
    """读取 PE 文件版本号 -> (a, b, c, d) 或 None"""
    try:
        ver = ctypes.windll.version
        size = ver.GetFileVersionInfoSizeW(str(path), None)
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(str(path), 0, size, buf):
            return None
        ptr = ctypes.c_void_p()
        n = ctypes.wintypes.UINT()
        if not ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(n)):
            return None
        data = ctypes.cast(ptr, ctypes.POINTER(ctypes.wintypes.DWORD * 4)).contents
        # VS_FIXEDFILEINFO: dwSignature, dwStrucVersion, dwFileVersionMS, dwFileVersionLS
        if data[0] != 0xFEEF04BD:
            return None
        ms, ls = data[2], data[3]
        return (ms >> 16 & 0xFFFF, ms & 0xFFFF, ls >> 16 & 0xFFFF, ls & 0xFFFF)
    except Exception:
        return None


def version_str(v):
    if not v:
        return "—"
    return ".".join(str(x) for x in v[:3])


def pe_imports(path):
    """主程序静态导入的 DLL 名（小写集合）。用来判断游戏是 D3D11 还是 D3D12/Vulkan。"""
    out = set()
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
            if head[:2] != b"MZ":
                return out
            pe = struct.unpack_from("<I", head, 0x3C)[0]
            if pe + 24 > len(head):
                f.seek(pe)
                head = f.read(4096)
                pe = 0
            if head[pe:pe + 4] != b"PE\0\0":
                return out
            nsec = struct.unpack_from("<H", head, pe + 6)[0]
            opt_size = struct.unpack_from("<H", head, pe + 20)[0]
            opt = pe + 24
            if opt + opt_size > len(head):
                f.seek(opt)
                head = f.read(opt_size + 64)
                opt = 0
            magic = struct.unpack_from("<H", head, opt)[0]
            dd = opt + (112 if magic == 0x20B else 96)
            imp_rva = struct.unpack_from("<I", head, dd + 8)[0]
            if not imp_rva:
                return out
            st = opt + opt_size
            if st + nsec * 40 > len(head):
                f.seek(st)
                head = f.read(nsec * 40)
                st = 0
            secs = []
            for i in range(nsec):
                base = st + i * 40
                va = struct.unpack_from("<I", head, base + 12)[0]
                raw_size = struct.unpack_from("<I", head, base + 16)[0]
                raw_ptr = struct.unpack_from("<I", head, base + 20)[0]
                secs.append((va, max(raw_size, 1), raw_ptr))

            def off(rva):
                for va, raw_size, raw_ptr in secs:
                    if va <= rva < va + raw_size:
                        return raw_ptr + (rva - va)
                return 0

            pos = off(imp_rva)
            for _ in range(512):
                if not pos:
                    break
                f.seek(pos)
                desc = f.read(20)
                if len(desc) < 20:
                    break
                name_rva = struct.unpack_from("<I", desc, 12)[0]
                if not name_rva:
                    break
                np = off(name_rva)
                if np:
                    f.seek(np)
                    name = f.read(256).split(b"\0", 1)[0].decode("ascii", "ignore").lower()
                    if name:
                        out.add(name)
                pos += 20
    except Exception:
        return out
    return out


def pe_machine(path):
    """'x64' / 'x86' / 'arm64' / None"""
    try:
        with open(path, "rb") as f:
            if f.read(2) != b"MZ":
                return None
            f.seek(0x3C)
            off = struct.unpack("<I", f.read(4))[0]
            f.seek(off)
            if f.read(4) != b"PE\0\0":
                return None
            machine = struct.unpack("<H", f.read(2))[0]
        return {0x8664: "x64", 0x14C: "x86", 0xAA64: "arm64"}.get(machine)
    except Exception:
        return None


def file_desc(path):
    """PE 文件的产品名/描述，用于判断代理 dll 是不是 ReShade"""
    try:
        ver = ctypes.windll.version
        size = ver.GetFileVersionInfoSizeW(str(path), None)
        if not size:
            return ""
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(str(path), 0, size, buf):
            return ""
        ptr = ctypes.c_void_p()
        n = ctypes.wintypes.UINT()

        lang = "040904b0"
        if ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation",
                              ctypes.byref(ptr), ctypes.byref(n)):
            try:
                words = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint16 * 2)).contents
                lang = "%04x%04x" % (words[0], words[1])
            except Exception:
                pass

        out = []
        for key in ("ProductName", "FileDescription", "CompanyName",
                    "OriginalFilename", "InternalName"):
            if ver.VerQueryValueW(buf, f"\\StringFileInfo\\{lang}\\{key}",
                                  ctypes.byref(ptr), ctypes.byref(n)):
                try:
                    out.append(ctypes.wstring_at(ptr.value, n.value))
                except Exception:
                    pass
        return " ".join(out)
    except Exception:
        return ""


def human_size(num):
    num = float(num)
    for unit in ("B", "KB", "MB"):
        if num < 1024:
            return f"{num:.0f} {unit}"
        num /= 1024.0
    return f"{num:.1f} GB"


def sha256_of(path, progress=None):
    h = hashlib.sha256()
    total = os.path.getsize(path)
    done = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 256)
            if not chunk:
                break
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return h.hexdigest()


# --------------------------------------------------------------------------
# GPU
# --------------------------------------------------------------------------

@dataclass
class GPU:
    name: str = ""
    driver: str = ""
    family: str = ""      # blackwell / ada / ampere / turing / other

    @property
    def label(self):
        if not self.name:
            return "未检测到 NVIDIA 显卡"
        return f"{self.name}  ·  {self.driver}" if self.driver else self.name


def detect_gpu():
    gpu = GPU()
    exe_candidates = [
        r"C:\Windows\System32\nvidia-smi.exe",
        "nvidia-smi",
    ]
    for exe in exe_candidates:
        try:
            out = subprocess.run(
                [exe, "--query-gpu=name,driver_version", "--format=csv,noheader"],
                capture_output=True, text=True, timeout=12,
                creationflags=0x08000000,
            )
            line = (out.stdout or "").strip().splitlines()
            if line:
                parts = [p.strip() for p in line[0].split(",")]
                gpu.name = parts[0]
                gpu.driver = parts[1] if len(parts) > 1 else ""
                break
        except Exception:
            continue

    n = gpu.name.upper()
    if "RTX 50" in n or "B100" in n or "BLACKWELL" in n:
        gpu.family = "blackwell"
    elif "RTX 40" in n:
        gpu.family = "ada"
    elif "RTX 30" in n:
        gpu.family = "ampere"
    elif "RTX 20" in n:
        gpu.family = "turing"
    elif "RTX" in n:
        gpu.family = "ada"
    return gpu


# --------------------------------------------------------------------------
# 数据模型
# --------------------------------------------------------------------------

V_FULL = "full"
V_NEED_DLL = "needdll"
V_XEMFG = "xemfg"
V_FORCE = "force"       # 无原生帧生成，但可用「Add frame generation」强制开启（1.10+）
V_TRY = "try"           # 2.0：完全没有 DLSS/帧生成，可试「无 DLSS 加帧生成」（实验）
V_32 = "x32"            # 2.1：32 位游戏，需要 DXVK + 32 位方案（实验）
V_NATIVE = "native"
V_NO = "no"


@dataclass
class Game:
    name: str
    path: str
    library: str
    appid: str = ""
    exe: str = ""
    exe_dir: str = ""
    arch: str = ""
    exe_size: int = 0
    dlls: dict = field(default_factory=dict)       # name -> {"path","ver"}
    reshade: bool = False
    reshade_ver: tuple = None
    installed_version: tuple = None
    verdict: str = "no"
    reason: str = ""
    verified: str = ""                              # "" / "dlssg" / "xemfg"
    xmx_ready: bool = False                         # Intel 运行时是否满足 XeMFG DLSS-G
    extra_url: str = ""                             # 需要额外下载组件时的地址
    pre_ada: bool = False                           # 20/30 系：走 1.9+ 的 Pre-Ada 通道
    hags: bool = False                              # 硬件加速 GPU 计划
    dup_addons: list = field(default_factory=list)  # 同目录其它 mfgunlock addon64
    ini: dict = field(default_factory=dict)         # MFGAdaUnlock.ini 关键设置
    streamline_local: bool = False                  # 面板装的 MFGUnlock-Streamline
    maybe_d3d11: bool = False                       # 静态导入只有 d3d11（可能是延迟加载 d3d12）
    optiscaler: str = ""                            # "active" 装了 / "leftover" 只剩配置
    standalone: str = ""                            # 独立版用的代理名（空 = 没装独立版）
    other_mods: list = field(default_factory=list)  # 同目录其它帧生成 mod
    latewarp: str = ""                              # nvngx_latewarp.dll 的位置（本机）
    fw_on: bool = False                             # [FrameWarp] Enabled
    nr_path: str = ""                               # DLSS 5 神经渲染运行时位置
    other_dlss5: list = field(default_factory=list) # 同目录其它 DLSS 5 插件

    @property
    def installed(self):
        return bool(self.installed_version)

    @property
    def addon_path(self):
        return os.path.join(self.exe_dir, ADDON_NAME) if self.exe_dir else ""

    def dlssg_version(self):
        d = self.dlls.get("nvngx_dlssg.dll")
        return d["ver"] if d else None


@dataclass
class Release:
    tag: str
    title: str
    url: str
    size: int
    digest: str
    published: str
    # 1.12.2 起还有一个单文件独立版（ReShade 核心 + 插件，改名成代理 DLL 用）
    standalone_url: str = ""
    standalone_size: int = 0
    standalone_digest: str = ""
    standalone_name: str = ""
    # 2.1 起：32 位游戏用的 zip（vulkan-1.dll + MFGUnlock-Helper64）
    win32_url: str = ""
    win32_size: int = 0
    win32_digest: str = ""


# --------------------------------------------------------------------------
# 配置
# --------------------------------------------------------------------------

def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        cfg = {}
    libs = [p for p in cfg.get("libraries", []) if os.path.isdir(p)]
    if not libs:
        # 没有任何有效库：注册表 + vdf + 全盘浅扫
        libs = discover_steam_libraries()
    cfg["libraries"] = libs
    cfg.setdefault("cache", {})
    return cfg


def save_config(cfg):
    os.makedirs(APP_DATA, exist_ok=True)
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _reg_steam_roots():
    """注册表里登记的 Steam 安装目录（HKLM + HKCU 都看）"""
    roots = []
    try:
        import winreg
    except Exception:
        return roots
    probes = [
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    ]
    for hive, key, name in probes:
        try:
            with winreg.OpenKey(hive, key) as k:
                v = winreg.QueryValueEx(k, name)[0]
        except OSError:
            continue
        if v and os.path.isdir(v):
            v = os.path.normpath(v)
            if v not in roots:
                roots.append(v)
    return roots


def list_drives():
    """所有可用盘符（固定盘 + 移动盘 + 网络盘，跳过光驱）"""
    out = []
    try:
        mask = ctypes.windll.kernel32.GetLogicalDrives()
    except Exception:
        return out
    for i in range(26):
        if not (mask >> i) & 1:
            continue
        root = chr(ord("A") + i) + ":\\"
        try:
            if ctypes.windll.kernel32.GetDriveTypeW(root) in (2, 3, 4):
                out.append(root)
        except Exception:
            out.append(root)
    return out


def discover_steam_libraries(deep=True):
    """注册表 → libraryfolders.vdf → 常见布局 → 全盘浅扫，返回 steamapps\\common 列表"""
    found = []
    seen = set()

    def add_common(base):
        c = os.path.normpath(os.path.join(base, "steamapps", "common"))
        key = os.path.normcase(c)
        if os.path.isdir(c) and key not in seen:
            seen.add(key)
            found.append(c)

    roots = _reg_steam_roots()

    # vdf 里登记的其它库
    queue = list(roots)
    for r in queue:
        vdf = os.path.join(r, "steamapps", "libraryfolders.vdf")
        if not os.path.isfile(vdf):
            continue
        try:
            text = open(vdf, "r", encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        for m in re.findall(r'"path"\s+"([^"]+)"', text):
            p = os.path.normpath(m.replace("\\\\", "\\"))
            if os.path.isdir(p) and p not in roots:
                roots.append(p)
    for r in roots:
        add_common(r)

    # 常见安装位置
    names = ("Steam", "SteamLibrary", "SteamGames", "Games\\Steam",
             "Games\\SteamLibrary", "Program Files (x86)\\Steam", "Program Files\\Steam")
    for d in list_drives():
        for n in names:
            add_common(os.path.join(d, n))

    # 兜底：每个盘的顶层目录里找 steamapps\libraryfolders.vdf
    if deep:
        for d in list_drives():
            try:
                subs = os.listdir(d)
            except OSError:
                continue
            for sub in subs:
                if sub.lower() in ("$recycle.bin", "system volume information",
                                   "windows", "programdata"):
                    continue
                base = os.path.join(d, sub)
                try:
                    if not os.path.isdir(base):
                        continue
                except OSError:
                    continue
                if os.path.isfile(os.path.join(base, "steamapps", "libraryfolders.vdf")):
                    add_common(base)
    return found


# --------------------------------------------------------------------------
# 扫描
# --------------------------------------------------------------------------

SKIP_DIRS = {"steamworks shared", "steam controller configs", "steamvr", "steamlinuxruntime_sniper"}
BAD_EXE = ("unins", "setup", "redist", "vc_redist", "dxsetup", "dxwebsetup", "physx",
           "crash", "easyanticheat", "eac_", "unitycrashhandler", "cleanup", "report",
           "dotnet", "installer", "launcher_installer", "benchmark", "editor",
           "createdump", "crashpad", "oalinst", "csc.exe", "msbuild", "uninstall")


def parse_appmanifests(steamapps_dir):
    """installdir(小写) -> appid"""
    mapping = {}
    try:
        names = os.listdir(steamapps_dir)
    except OSError:
        return mapping
    for n in names:
        if not (n.startswith("appmanifest_") and n.endswith(".acf")):
            continue
        try:
            text = open(os.path.join(steamapps_dir, n), "r", encoding="utf-8", errors="ignore").read()
            appid = re.search(r'"appid"\s+"(\d+)"', text)
            installdir = re.search(r'"installdir"\s+"([^"]+)"', text)
            if appid and installdir:
                mapping[installdir.group(1).lower()] = appid.group(1)
        except Exception:
            continue
    return mapping


def enumerate_games(libraries):
    games = []
    seen = set()
    for lib in libraries:
        if not os.path.isdir(lib):
            continue
        steamapps = os.path.dirname(lib)
        appids = parse_appmanifests(steamapps)
        try:
            entries = list(os.scandir(lib))
        except OSError:
            continue
        for e in entries:
            try:
                if not e.is_dir():
                    continue
            except OSError:
                continue
            if e.name.lower() in SKIP_DIRS or e.name.startswith("."):
                continue
            if not any(os.scandir(e.path)):
                continue
            key = os.path.normcase(e.path)
            if key in seen:
                continue
            seen.add(key)
            games.append(Game(name=e.name, path=e.path, library=lib,
                              appid=appids.get(e.name.lower(), "")))
    games.sort(key=lambda g: g.name.lower())
    return games


def _exe_ok(path, size):
    low = os.path.basename(path).lower()
    if any(b in low for b in BAD_EXE):
        return False
    return size >= 48 * 1024


def _name_score(exe_name, dir_name):
    """exe 名与目录名的相似度加分"""
    a = re.sub(r"[^a-z0-9]", "", os.path.splitext(exe_name)[0].lower())
    b = re.sub(r"[^a-z0-9]", "", dir_name.lower())
    if not a or not b:
        return 0
    if a == b:
        return 60 * 1024 * 1024
    if a.startswith(b) or b.startswith(a):
        return 40 * 1024 * 1024
    if a in b or b in a:
        return 20 * 1024 * 1024
    return 0


def _exe_rank(fname, path, size, game_dir):
    """给候选 exe 打分：名字匹配 > UE Shipping > Binaries 目录 > 体积"""
    low = fname.lower()
    name = re.sub(r"[^a-z0-9]", "", os.path.splitext(low)[0])
    dnorm = re.sub(r"[^a-z0-9]", "", os.path.basename(game_dir).lower())
    M = 1024 * 1024
    score = float(size)

    if name and dnorm:
        if name.startswith(dnorm) or dnorm.startswith(name):
            score += 400 * M
        elif len(name) >= 6 and name[:6] in dnorm:
            score += 200 * M

    if "-shipping" in low:
        score += 300 * M
    plow = path.lower()
    if "binaries" in plow or "win64" in plow or "bin64" in plow:
        score += 120 * M

    # 明显的工具/安装器降权
    if any(k in low for k in ("mod", "merger", "unins", "setup", "install",
                              "crash", "report", "launcher_helper")):
        score -= 900 * M
    return score


def find_main_exe(game_dir):
    """返回 (exe_path, size)"""
    dirs = ["", "Binaries/Win64", "bin", "bin/x64", "bin/win64",
            "platform/steam", "game/binaries/win64", "x64", "win64",
            "build/binaries/win64"]
    # 一层子目录里的 UE 布局（如 Stalker2\Binaries\Win64）
    try:
        for sub in os.listdir(game_dir):
            cand = os.path.join(game_dir, sub, "Binaries", "Win64")
            if os.path.isdir(cand):
                dirs.append(os.path.relpath(cand, game_dir))
    except OSError:
        pass

    best = None  # (path, rank, size)
    for pat in dirs:
        d = os.path.join(game_dir, pat.replace("/", os.sep))
        if not os.path.isdir(d):
            continue
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for f in names:
            if not f.lower().endswith(".exe"):
                continue
            p = os.path.join(d, f)
            try:
                sz = os.path.getsize(p)
            except OSError:
                continue
            if not _exe_ok(p, sz):
                continue
            r = _exe_rank(f, p, sz, game_dir)
            if best is None or r > best[1]:
                best = (p, r, sz)
    if best:
        return best[0], best[2]

    # 深度兜底
    best = None
    count = 0
    skip = ("content", "paks", "saved", "movies", "localization", "redist",
            "support", "data", "assets", "gfx", "gui", "music", "sound",
            "textures", "shaders", "dlc", "mods")
    for root, dnames, files in os.walk(game_dir):
        depth = root[len(game_dir):].count(os.sep)
        if depth >= 3:
            dnames[:] = []
        dnames[:] = [x for x in dnames if x.lower() not in skip]
        for f in files:
            count += 1
            if count > 40000:
                break
            if not f.lower().endswith(".exe"):
                continue
            p = os.path.join(root, f)
            try:
                sz = os.path.getsize(p)
            except OSError:
                continue
            if not _exe_ok(p, sz):
                continue
            r = _exe_rank(f, p, sz, game_dir)
            if best is None or r > best[2]:
                best = (p, sz, r)
        if count > 40000:
            break

    return (best[0], best[1]) if best else ("", 0)


def scan_dlls(game_dir):
    found = {}
    count = 0
    for root, dirs, files in os.walk(game_dir):
        dirs[:] = [d for d in dirs if d.lower() not in
                   ("content", "paks", "saved", "movies", "localization", "config", ".git",
                    STREAMLINE_DIR.lower())]        # 插件自带的 Streamline 不算游戏自己的
        for f in files:
            count += 1
            if count > MAX_SCAN_FILES:
                return found
            low = f.lower()
            if low in DLL_TARGETS and low not in found:
                p = os.path.join(root, f)
                found[low] = {"path": p, "ver": file_version(p)}
    return found


def detect_reshade(exe_dir):
    """返回 (installed, version)"""
    if not exe_dir or not os.path.isdir(exe_dir):
        return False, None
    for name in ("dxgi.dll", "d3d12.dll", "d3d11.dll", "d3d9.dll",
                 "opengl32.dll", "ReShade64.dll"):
        p = os.path.join(exe_dir, name)
        if os.path.isfile(p):
            if "reshade" in file_desc(p).lower():
                return True, file_version(p)
    if os.path.isfile(os.path.join(exe_dir, "ReShade.ini")):
        return True, None
    return False, None


def detect_hags():
    """硬件加速 GPU 计划：DLSS 帧生成必须开启，否则请求被接受但不产帧"""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers") as k:
            v, _ = winreg.QueryValueEx(k, "HwSchMode")
        return int(v) == 2
    except Exception:
        return False


_HAGS = None


def hags_on():
    """显存/注册表读一次就够，扫描几十个游戏别重复读"""
    global _HAGS
    if _HAGS is None:
        _HAGS = detect_hags()
    return _HAGS


# MFGAdaUnlock.ini 里我们关心的键（1.8–1.11）
INI_KEYS = (
    "Backend", "XmxGenerator", "XmxVulkan", "ForceMultiplier",
    "PreAdaAdmission", "AutoEarlyLoad", "StreamlineLog", "CrashDump",
    "DynamicMFG",
)

# 1.11/1.12 新增段落：同名键（Enabled、Scale…）只在指定段落里才算
INI_SECTION_KEYS = {
    "dlss5": ("Enabled", "RuntimePath", "Network", "Style", "Intensity",
              "ProtectHud", "Scale", "Passes", "HookPoint", "Motion",
              "TaaFinder", "Stability", "PaperWhite", "Coexist", "VramMargin",
              "Budget", "Silhouettes"),          # Budget/Silhouettes 为 1.12.1 新增
    "overlay": ("PerfOverlay", "PerfOverlayLevel", "PerfOverlayKey",
                "PerfOverlayModifier"),
    "adapters": ("DlssSr", "FidelityFX"),        # XeMFG 的输入开关
    "dlssg": ("LiveSwitch", "StreamlineFolder", "DlssFrameGenerationPreset",
              "HostVulkan", "HostGameReflex"),   # 1.12.2 新增 LiveSwitch 等
    "panel": ("Window", "WindowKey", "WindowModifier", "WindowScale"),   # 悬浮面板（1.12.2/1.13）
    "framewarp": ("Enabled", "RuntimePath", "MaxDegrees", "MaxLeadMs", "KeepHud",
                  "Debug"),                      # Reflex 2 Frame Warp（1.13）
    "mfg unlock": ("EarlyLoad",),                # 独立版早加载（1.13）
}

# NR 在哪儿跑（[DLSS5] HookPoint）
NR_HOOKPOINT = {"0": "自动", "1": "只在游戏超分之后", "2": "Present 之前"}


def read_ini(exe_dir):
    """粗略读取 MFGAdaUnlock.ini 的关键设置（不落盘、不修改）"""
    out = {}
    p = os.path.join(exe_dir or "", INI_FILE)
    if not os.path.isfile(p):
        return out
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            sec = ""
            for raw in f:
                line = raw.split(";")[0].split("#")[0].strip()
                if not line:
                    continue
                if line.startswith("[") and line.endswith("]"):
                    sec = line.strip("[]").strip()
                    continue
                if "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip()
                if k in INI_KEYS:
                    out[k] = v
                elif k in INI_SECTION_KEYS.get(sec.lower(), ()):
                    out[f"{sec}.{k}"] = v
    except OSError:
        pass
    return out


def dup_addons(exe_dir):
    """同目录下除我们之外还有别的 *mfgunlock*.addon64 —— 上游会警告重复加载"""
    if not exe_dir or not os.path.isdir(exe_dir):
        return []
    found = []
    try:
        for f in os.listdir(exe_dir):
            low = f.lower()
            if low.endswith(".addon64") and "mfgunlock" in low and low != ADDON_NAME:
                found.append(f)
    except OSError:
        pass
    return sorted(found)


def other_dlss5_addons(exe_dir):
    """别的 DLSS 5 / NR 插件。1.12 起本插件的 NR 默认让位给它们（Coexist=0）"""
    if not exe_dir or not os.path.isdir(exe_dir):
        return []
    found = []
    try:
        for f in os.listdir(exe_dir):
            low = f.lower()
            if not low.endswith(".addon64") or low == ADDON_NAME:
                continue
            if any(k in low for k in ("dlss5", "dlssnr", "dlss_nr", "dlss-5")):
                found.append(f)
    except OSError:
        pass
    return sorted(found)


def standalone_state(exe_dir):
    """独立版装成了哪个代理名（不是独立版返回空）"""
    if not exe_dir or not os.path.isdir(exe_dir):
        return ""
    for n in PROXY_NAMES:
        p = os.path.join(exe_dir, n)
        if not os.path.isfile(p):
            continue
        try:
            # 独立版内嵌 ReShade 核心，文件属性里能看到 ReShade 公司的痕迹
            if os.path.getsize(p) > 8 * 1024 * 1024 and file_desc(p).lower().startswith("reshade"):
                return n
        except OSError:
            continue
    return ""


OTHER_FG_MODS = (
    ("optiscaler", "OptiScaler"),
    ("dlssg_to_fsr3", "dlssg-to-fsr3"),
    ("dlss-enabler", "DLSS Enabler"),
    ("dlssenabler", "DLSS Enabler"),
    ("uniscaler", "Uniscaler"),
)


def other_fg_mods(exe_dir):
    """同目录其它帧生成 mod（1.12.2 起面板会点名）"""
    if not exe_dir or not os.path.isdir(exe_dir):
        return []
    try:
        low = [f.lower() for f in os.listdir(exe_dir)]
    except OSError:
        return []
    out = []
    for key, label in OTHER_FG_MODS:
        if any(key in f for f in low) and label not in out:
            out.append(label)
    return out


def detect_optiscaler(exe_dir):
    """OptiScaler 接管后，游戏目录里通常就没有原生的 nvngx_dlssg.dll 了。

    返回 "active"（真的在跑）/ "leftover"（只剩 ini 或日志之类的备份）/ ""
    """
    if not exe_dir or not os.path.isdir(exe_dir):
        return ""
    if os.path.isdir(os.path.join(exe_dir, "OptiScaler")):
        return "active"
    try:
        files = os.listdir(exe_dir)
    except OSError:
        return ""
    low = {f.lower() for f in files}
    if any(f.endswith(".dll") and "optiscaler" in f for f in low):
        return "active"
    if any(m in low for m in OPTISCALER_MARKS):
        return "leftover"
    return ""


def find_latewarp(exe_dir, ini=None, libraries=()):
    """找 nvngx_latewarp.dll。只看本机已有文件，绝不下载、不打包分发。

    顺序与上游一致：RuntimePath → 插件/exe 旁 → 各 Steam 库里的 THE FINALS。
    """
    rp = ""
    for k, v in (ini or {}).items():
        if k.lower().endswith(".runtimepath") and "framewarp" in k.lower():
            rp = (v or "").strip().strip('"')
    if rp:
        if os.path.isfile(rp):
            return rp
        cand = os.path.join(rp, LATEWARP_DLL)
        if os.path.isfile(cand):
            return cand
    if exe_dir:
        p = os.path.join(exe_dir, LATEWARP_DLL)
        if os.path.isfile(p):
            return p
    for lib in list(libraries or ()) + list(LIB_HINT):
        if not lib or not os.path.isdir(lib):
            continue
        finals = os.path.join(lib, "THE FINALS")
        if not os.path.isdir(finals):
            continue
        for root, dirs, files in os.walk(finals):
            dirs[:] = [d for d in dirs if d.lower() not in ("content", "paks", "saved")]
            if LATEWARP_DLL in (f.lower() for f in files):
                return os.path.join(root, LATEWARP_DLL)
    return ""


def find_nr_runtime(exe_dir, ini=None):
    """DLSS 5 运行时：exe 目录优先，其次 [DLSS5] RuntimePath，最后扫到的副本"""
    if not exe_dir:
        return ""
    p = os.path.join(exe_dir, NR_DLL)
    if os.path.isfile(p):
        return p
    rp = ""
    for k, v in (ini or {}).items():
        if k.lower().endswith(".runtimepath"):
            rp = v
            break
    rp = rp.strip().strip('"')
    if rp and os.path.isfile(rp):
        return rp
    return ""


def has_streamline_local(exe_dir):
    """1.10.1 面板装的 Streamline 运行时装在 MFGUnlock-Streamline 子目录"""
    d = os.path.join(exe_dir or "", STREAMLINE_DIR)
    return os.path.isdir(d) and bool(os.listdir(d))


def early_load_state(exe_dir):
    """ReShade.ini 里 [ADDON] LoadFromDllMain 的状态：True / False / None(未知)"""
    p = os.path.join(exe_dir or "", "ReShade.ini")
    if not os.path.isfile(p):
        return None
    try:
        with open(p, "r", encoding="utf-8-sig", errors="ignore") as f:
            txt = f.read()
    except OSError:
        return None
    sec = ""
    for raw in txt.splitlines():
        line = raw.strip()
        if line.startswith("["):
            sec = line.strip("[]").upper()
            continue
        if sec == "ADDON" and "=" in line:
            k, v = line.split("=", 1)
            if k.strip().lower() == "loadfromdllmain":
                return v.strip() not in ("0", "")
    return None


def ensure_early_load(exe_dir):
    """20/30 系要求插件在游戏启动 Streamline 之前加载。

    上游会在首次运行时自己写 ReShade.ini，但常因权限/段落缺失失败；
    这里直接补 [ADDON] LoadFromDllMain=1，省掉一次白跑。返回 (ok, msg)
    """
    if not exe_dir or not os.path.isdir(exe_dir):
        return False, "游戏目录不存在"
    p = os.path.join(exe_dir, "ReShade.ini")
    if not os.path.isfile(p):
        return False, "没有 ReShade.ini"
    if early_load_state(exe_dir):
        return True, "早加载已开启"
    try:
        with open(p, "r", encoding="utf-8-sig", errors="ignore") as f:
            lines = f.read().splitlines()
    except OSError as e:
        return False, f"读取 ReShade.ini 失败：{e}"

    out, sec, done = [], "", False
    for raw in lines:
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            sec = line.strip("[]").upper()
            out.append(raw)
            if sec == "ADDON" and not done:
                out.append("LoadFromDllMain=1")
                done = True
            continue
        if sec == "ADDON" and "=" in line:
            k = line.split("=", 1)[0].strip().lower()
            if k == "loadfromdllmain":
                out.append("LoadFromDllMain=1")
                done = True
                continue
        out.append(raw)
    if not done:
        if out and out[-1].strip():
            out.append("")
        out += ["[ADDON]", "LoadFromDllMain=1"]

    try:
        shutil.copy2(p, p + ".bak")
        with open(p, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
    except OSError as e:
        return False, f"写入 ReShade.ini 失败：{e}"
    return True, "已在 ReShade.ini 开启 [ADDON] LoadFromDllMain"


def intel_ready(folder):
    """exe 目录下的 Intel 运行时是否满足 XMX"""
    if not folder:
        return False
    for name, need in (("libxess_fg.dll", INTEL_XESS_VER), ("libxell.dll", INTEL_XELL_VER)):
        p = os.path.join(folder, name)
        if not os.path.isfile(p):
            return False
        v = file_version(p)
        if not v or v < need:
            return False
    return True


def find_intel_sources(game):
    """在游戏目录里找版本达标的 Intel 运行时副本（用于搬到 exe 目录）"""
    need = {"libxess_fg.dll": INTEL_XESS_VER, "libxell.dll": INTEL_XELL_VER}
    found = {}
    skip = {"content", "paks", "saved", "movies", "localization", "config", ".git"}
    for root, dirs, files in os.walk(game.path):
        dirs[:] = [d for d in dirs if d.lower() not in skip]
        for f in files:
            low = f.lower()
            if low in need and low not in found:
                p = os.path.join(root, f)
                v = file_version(p)
                if v and v >= need[low]:
                    found[low] = p
        if len(found) == len(need):
            break
    return found


def place_intel_files(game):
    """把游戏内已有的 Intel 运行时复制到 exe 目录，返回 (ok, msg)"""
    if not game.exe_dir:
        return False, "找不到 exe 目录"
    if intel_ready(game.exe_dir):
        return True, "Intel 运行时已就位"
    src = find_intel_sources(game)
    if len(src) < 2:
        miss = [n for n in ("libxess_fg.dll", "libxell.dll") if n not in src]
        return False, "游戏目录里找不到可用版本：" + "、".join(miss)
    for name, sp in src.items():
        dp = os.path.join(game.exe_dir, name)
        try:
            if os.path.isfile(dp):
                os.replace(dp, dp + ".bak")
            shutil.copy2(sp, dp)
            mark_installed(game, files=[(dp, dp + ".bak" if os.path.isfile(dp + ".bak") else "")])
        except OSError as e:
            return False, f"写入 {name} 失败：{e}"
    return (intel_ready(game.exe_dir),
            "已把 Intel 运行时复制到 exe 目录" if intel_ready(game.exe_dir)
            else "复制完成但校验未通过")


ELDENRING_ADDON = "https://github.com/masonpetrosky/EldenRingDLSS/releases"


def _eldenring_extras(game):
    """艾尔登法环需要额外的 DLSS addon 或 ERSS mod 才喂得上 XeMFG"""
    found = set()
    for d in (game.exe_dir, game.path):
        if not d or not os.path.isdir(d):
            continue
        try:
            for f in os.listdir(d):
                low = f.lower()
                if "eldenringdlss" in low and low.endswith(".addon64"):
                    found.add("EldenRingDLSS")
                if low == "zzz_erss.dll":
                    found.add("ERSS")
        except OSError:
            pass
    return found


def judge(gpu, game):
    """填 game.verdict / game.reason（对齐上游 1.11 的三种帧生成方式）"""
    has_g = "nvngx_dlssg.dll" in game.dlls
    has_sl = ("sl.interposer.dll" in game.dlls) or ("sl.dlss_g.dll" in game.dlls)
    has_x = "libxess_fg.dll" in game.dlls
    has_sr = "nvngx_dlss.dll" in game.dlls

    # XeMFG DLSS-G（1.10 之前叫 XMX）只认「运行中 exe 所在目录」里的 Intel 文件
    game.xmx_ready = intel_ready(game.exe_dir)
    game.pre_ada = gpu.family in ("ampere", "turing")
    game.dup_addons = dup_addons(game.exe_dir)
    game.ini = read_ini(game.exe_dir)
    game.streamline_local = has_streamline_local(game.exe_dir)
    game.optiscaler = detect_optiscaler(game.exe_dir)
    game.standalone = installed_standalone(game)
    game.other_mods = other_fg_mods(game.exe_dir)
    game.latewarp = find_latewarp(game.exe_dir, game.ini, game.libraries if hasattr(game, "libraries") else ())
    game.fw_on = str((game.ini or {}).get("FRAMEWARP.Enabled", "0")).strip() == "1"
    game.other_dlss5 = other_dlss5_addons(game.exe_dir)
    game.nr_path = find_nr_runtime(game.exe_dir, game.ini)
    gver = game.dlssg_version()
    fam = gpu.family

    if game.arch == "x86":
        game.verdict = V_32
        game.reason = ("32 位游戏：2.1 起有实验性方案 —— 通过 DXVK 让老游戏走 Vulkan，"
                       "再由 64 位助手在旁边生成帧。需要：DX9 或 DX11、无抗作弊、"
                       "下载 DXVK 的 x32 文件 + mfgunlock-32bit.zip，放 exe 旁；"
                       "右键「安装 32 位方案（DXVK）」可以自动装好")
        return
    if not game.exe:
        game.verdict = V_NO
        game.reason = "未找到主程序 exe"
        return
    # 艾尔登法环原生没有 DLSS，靠额外组件喂 XeMFG；1.8.6 起 ERSS 被视为自带 XeFG
    if os.path.basename(game.exe or "").lower() == "eldenring.exe":
        extras = _eldenring_extras(game)
        game.verdict = V_XEMFG
        game.extra_url = ELDENRING_ADDON
        if extras:
            game.reason = ("艾尔登法环：已装 " + "、".join(sorted(extras)) +
                           "，可走 XeMFG。进游戏面板开启 DLSS-SR 输入并重启；"
                           "必须离线、关闭 EAC，并打开 Force game VSync off")
        else:
            game.reason = ("艾尔登法环原生无 DLSS，需先装额外组件："
                           "把 EldenRingDLSS 的 .addon64 放进 Game 文件夹，"
                           "或装 ERSS mod（zzz_ERSS.dll）。之后在面板开启 "
                           "DLSS-SR 输入并重启；离线游玩、关闭 EAC、开 Force VSync off。"
                           "额外组件地址：" + ELDENRING_ADDON)
        game.xmx_ready = False       # 该游戏 XeMFG DLSS-G 不可用
        return

    # 只认 D3D12 / Vulkan：D3D11 游戏插件完全没法插手（如上古卷轴5、
    # 十字军之王3）。不少 DX12 游戏是延迟加载 d3d12.dll，所以只在
    # 「明确导入 d3d11 且没有 d3d12/vulkan」时才判定。
    # 只支持 D3D12 / Vulkan。但 UE/RE 等引擎常常延迟加载 d3d12，
    # 静态导入里只有 d3d11 —— 所以这里只做标记，交给 _finish 加一句提醒，
    # 不直接判定不支持，免得把能用的游戏藏起来。
    imps = pe_imports(game.exe)
    game.maybe_d3d11 = ("d3d11.dll" in imps and "d3d12.dll" not in imps
                        and "vulkan-1.dll" not in imps)

    if fam == "blackwell":
        game.verdict = V_NATIVE
        game.reason = "RTX 50 系原生支持多帧生成，无需解锁"
        return

    if fam in ("ada", "ampere", "turing"):
        pre = fam in ("ampere", "turing")
        pre_note = ("20/30 系自 1.9 起实验性支持：面板选「DLSS-G」用 NVIDIA 生成器，"
                    "选「XeMFG DLSS-G」用 Intel 模型。首次启动插件会把自己写进 "
                    "ReShade.ini 的 LoadFromDllMain，需再启动一次游戏；HAGS 必须开启"
                    if pre else "")
        # 光有 nvngx_dlssg.dll 不算数：没有 Streamline，游戏根本不会去调用帧生成
        if has_g and gver and gver >= (310, 0) and has_sl:
            game.verdict = V_FULL
            slv = (game.dlls.get("sl.interposer.dll") or {}).get("ver")
            if pre:
                parts = [pre_note]
            elif slv and slv < (2, 10):
                parts = ["原生倍率选项可用；Streamline %s 偏旧，实际倍率可能被限制"
                         % version_str(slv)]
            else:
                parts = ["原生倍率选择器可直接出现 3x / 4x / 6x"]
            parts.append(
                "XeMFG DLSS-G 已就绪（原 XMX），面板选它延迟更低；超分输出分辨率设 100%"
                if game.xmx_ready else
                "Intel 运行时未就位，XeMFG DLSS-G 需在插件面板补 libxess_fg + libxell")
            game.reason = "；".join(p for p in parts if p)
            return
        if has_g and gver and gver >= (310, 0) and not has_sl:
            # 典型：只放了 nvngx_dlssg.dll，或者游戏用 D3D11 代理 mod 喂 DLSS
            if has_x or has_sr:
                game.verdict = V_FORCE
                game.reason = ("目录里有 nvngx_dlssg.dll，但游戏没有 Streamline（不会调用它），"
                               "所以出不来原生倍率；只能走 XeMFG 后端 + 面板「DLSS-SR 输入」，"
                               "且插件只支持 D3D12 / Vulkan")
                try:
                    if os.path.isfile(os.path.join(game.exe_dir, "dinput8.dll")):
                        game.reason += ("；目录里的 dinput8.dll 多为 D3D11 游戏的超分代理 mod，"
                                        "这种路线插件接不了")
                except OSError:
                    pass
            else:
                game.verdict = V_NO
                game.reason = ("只有 DLSS-G 的 DLL，没有 Streamline —— 游戏不会调用帧生成，"
                               "插件没有可挂的管线")
            return
        if has_g:
            game.verdict = V_NEED_DLL
            game.reason = ("DLSS-G 版本偏旧（%s），多帧门限需要 310.9.x；"
                           "点「一键安装」会替换" % version_str(gver))
            return
        if has_sl:
            game.verdict = V_NEED_DLL
            game.reason = ("自带 Streamline 但没有 nvngx_dlssg.dll：1.10 起面板"
                           "「Add frame generation」可让插件自带 Streamline 跑 DLSS-G"
                           "（sl.*.dll 版本必须一致），或点「一键安装」放入 310.x")
            return
        if has_x or has_sr:
            game.verdict = V_FORCE
            what = "XeSS 帧生成" if has_x else "DLSS 超分"
            game.reason = ("无原生 DLSS 帧生成，但有 %s：面板「Add frame generation」"
                           "可强制跑 DLSS-G / XeMFG DLSS-G；没有 Streamline 的游戏改用 "
                           "XeMFG 后端 + 面板「DLSS-SR input（实验性）」。注意只支持 "
                           "D3D12 / Vulkan，D3D11 游戏（如上古卷轴5）用不了" % what)
            return
        game.verdict = V_NO
        if game.optiscaler == "active":
            game.reason = ("检测到 OptiScaler：它接管了 DLSS / 帧生成，游戏目录里已经没有"
                           "原生 nvngx_dlssg.dll 与 Streamline，本插件没有可挂的管线。"
                           "两者不要同时用——想试本插件，先移走 OptiScaler"
                           "（OptiScaler.ini / OptiScaler.log / OptiScaler 文件夹和它的代理 DLL），重扫后再装")
        else:
            game.verdict = V_TRY
            game.reason = ("没有 DLSS / 帧生成：2.0 起可实验性地「无 DLSS 加帧生成」——"
                           "从画面与引擎数据里找深度和运动，FSR2/XeSS 游戏效果最好，"
                           "纯画面也能出帧与 DLAA。需装插件后开面板「Add frame generation」并补齐 Streamline 文件；"
                           "离线单机先试，抗作弊游戏别用")
        return

    game.verdict = V_NO
    game.reason = "未检测到可用的 NVIDIA 显卡"


def analyze(game, gpu, cache=None):
    """完整分析一个游戏（带目录 mtime 缓存）"""
    key = os.path.normcase(game.path)
    try:
        mtime = os.path.getmtime(game.path)
    except OSError:
        mtime = 0

    if cache is not None:
        cached = cache.get(key)
        if cached and cached.get("v") != CACHE_VERSION:
            cached = None
        if cached and cached.get("mtime") == mtime and cached.get("exe"):
            game.exe = cached.get("exe", "")
            game.exe_dir = cached.get("exe_dir", "")
            game.arch = cached.get("arch", "")
            game.exe_size = cached.get("exe_size", 0)
            game.dlls = {k: {"path": v.get("path", ""), "ver": tuple(v["ver"]) if v.get("ver") else None}
                         for k, v in cached.get("dlls", {}).items()}
            _finish(game, gpu)
            return game

    exe, size = find_main_exe(game.path)
    game.exe = exe
    game.exe_dir = os.path.dirname(exe) if exe else ""
    game.exe_size = size
    game.arch = pe_machine(exe) if exe else ""
    game.dlls = scan_dlls(game.path)
    _finish(game, gpu)

    if cache is not None:
        cache[key] = {
            "v": CACHE_VERSION,
            "mtime": mtime, "exe": game.exe, "exe_dir": game.exe_dir,
            "arch": game.arch, "exe_size": game.exe_size,
            "dlls": {k: {"path": v["path"], "ver": list(v["ver"]) if v["ver"] else None}
                     for k, v in game.dlls.items()},
        }
    return game


def _finish(game, gpu):
    game.reshade, game.reshade_ver = detect_reshade(game.exe_dir)
    p = game.addon_path
    if p and os.path.isfile(p):
        game.installed_version = file_version(p) or (0, 0, 0, 0)
    else:
        game.installed_version = None
    game.hags = hags_on()
    low = game.name.lower()
    if any(k in low for k in VERIFIED_DLSSG):
        game.verified = "dlssg"
    elif any(k in low for k in VERIFIED_XEMFG):
        game.verified = "xemfg"
    judge(gpu, game)
    if game.optiscaler == "active" and game.verdict in (V_FULL, V_NEED_DLL, V_FORCE, V_XEMFG):
        game.reason += "；同目录还有 OptiScaler，二者可能抢 Streamline，建议只留一套"
    elif game.optiscaler == "leftover" and game.verdict in (V_FULL, V_NEED_DLL, V_FORCE, V_XEMFG):
        game.reason += "；目录里只剩 OptiScaler 的配置备份（没有它的 DLL），不影响使用"
    if game.maybe_d3d11 and game.verdict in (V_FULL, V_NEED_DLL, V_FORCE, V_XEMFG):
        game.reason += ("；主程序静态导入里只有 d3d11.dll：插件只支持 D3D12 / Vulkan，"
                        "若进游戏面板没反应，多半就是 D3D11（请用 Lossless Scaling 这类）")


# --------------------------------------------------------------------------
# GitHub / 下载
# --------------------------------------------------------------------------

def fetch_latest_release(timeout=25):
    req = urllib.request.Request(
        GH_API,
        headers={"User-Agent": f"MFGUnlocker/{APP_VERSION}",
                 "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    addon = standalone = win32 = None
    for a in data.get("assets", []):
        name = a.get("name", "").lower()
        if name.endswith(".addon64"):
            addon = a
        elif "standalone" in name and name.endswith(".dll"):
            standalone = a
        elif "32bit" in name and name.endswith(".zip"):
            win32 = a
    if not addon:
        raise RuntimeError("release 中未找到 .addon64 资产")
    return Release(
        tag=data.get("tag_name", "?"),
        title=data.get("name") or data.get("tag_name", "?"),
        url=addon["browser_download_url"],
        size=addon.get("size", 0),
        digest=(addon.get("digest") or "").replace("sha256:", ""),
        published=(data.get("published_at") or "")[:10],
        standalone_url=(standalone or {}).get("browser_download_url", ""),
        standalone_size=(standalone or {}).get("size", 0),
        standalone_digest=((standalone or {}).get("digest") or "").replace("sha256:", ""),
        standalone_name=(standalone or {}).get("name", ""),
        win32_url=(win32 or {}).get("browser_download_url", ""),
        win32_size=(win32 or {}).get("size", 0),
        win32_digest=((win32 or {}).get("digest") or "").replace("sha256:", ""),
    )


# GitHub 在国内直连常常只有十几 KB/s，按实测速度自动挑选源
MIRRORS = (
    "https://ghproxy.imciel.com/",     # 实测最快的几个，其余作为备用
    "https://gh-proxy.com/",
    "https://ghfast.top/",
    "https://ghproxy.net/",
    "https://gh.llkk.cc/",
    "https://hub.gitmirror.com/",
    "https://github.moeyy.xyz/",
    "https://ghps.cc/",
)

UA = f"MFGUnlocker/{APP_VERSION}"


def _candidate_urls(url):
    return [url] + [m + url for m in MIRRORS]


CHUNKS = 8          # 分段数：GitHub CDN 单连接常被限速，多连接才跑得起来


def _request(url, extra=None, method=None):
    h = {"User-Agent": UA, "Accept-Encoding": "identity"}
    if extra:
        h.update(extra)
    return urllib.request.Request(url, headers=h, method=method)


def _probe_speed(url, timeout=8, sample=524288):
    """量一小段实际速度。慢源直接排除，别让 12 MB 卡在 20 KB/s 的节点上"""
    try:
        t0 = time.time()
        with urllib.request.urlopen(_request(url, {"Range": f"bytes=0-{sample - 1}"}),
                                    timeout=timeout) as r:
            if getattr(r, "status", 200) not in (200, 206):
                return 0
            got = 0
            while got < sample:
                chunk = r.read(65536)
                if not chunk:
                    break
                got += len(chunk)
                if time.time() - t0 > timeout:
                    break
        dt = max(time.time() - t0, 0.01)
        return got / dt if got > 32768 else 0
    except Exception:
        return 0


_RANK_CACHE = {}


def rank_sources(url, ttl=180):
    """并发测速，返回 [(url, bytes_per_sec), ...] 由快到慢（结果缓存 3 分钟）"""
    hit = _RANK_CACHE.get(url)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    urls = _candidate_urls(url)
    speeds = [0] * len(urls)
    import threading as _t

    def work(i, u):
        speeds[i] = _probe_speed(u, timeout=6, sample=131072)

    threads = []
    for i, u in enumerate(urls):
        th = _t.Thread(target=work, args=(i, u), daemon=True)
        th.start()
        threads.append(th)
    for th in threads:
        th.join(timeout=10)
    pairs = [(u, s) for u, s in zip(urls, speeds) if s > 0]
    pairs.sort(key=lambda x: -x[1])
    _RANK_CACHE[url] = (time.time(), pairs)
    return pairs


def _remote_size(url, timeout=12):
    """远端文件大小。HEAD 拿不到就用 Range: 0-0 解 Content-Range。
    这决定了分段边界，拿错了就会 416。"""
    try:
        with urllib.request.urlopen(_request(url, method="HEAD"), timeout=timeout) as r:
            n = int(r.headers.get("Content-Length") or 0)
            if n:
                return n
    except Exception:
        pass
    try:
        with urllib.request.urlopen(_request(url, {"Range": "bytes=0-0"}),
                                    timeout=timeout) as r:
            m = re.search(r"/(\d+)\s*$", r.headers.get("Content-Range") or "")
            if m:
                return int(m.group(1))
    except Exception:
        pass
    return 0


def _part_path(tmp, i):
    return f"{tmp}.{i}"


def _drop_parts(tmp, n=CHUNKS):
    for i in range(max(n, CHUNKS)):
        try:
            os.remove(_part_path(tmp, i))
        except OSError:
            pass


def _fetch(url, tmp, expected, progress, _retry=True):
    """单连接下载（分段不可用时兜底）。已存在的临时文件按字节续传。"""
    have = os.path.getsize(tmp) if os.path.isfile(tmp) else 0
    if expected and have >= expected:
        os.remove(tmp)          # 残留的旧文件比目标还大，必然 416
        have = 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    try:
        r = urllib.request.urlopen(_request(url, headers), timeout=30)
    except urllib.error.HTTPError as e:
        if e.code == 416 and _retry:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return _fetch(url, tmp, expected, progress, _retry=False)
        raise RuntimeError(f"HTTP {e.code}：{e.reason}")
    with r:
        status = getattr(r, "status", 200)
        if have and status != 206:
            have = 0                       # 服务器不认续传，从头写
        total = int(r.headers.get("Content-Length") or 0) + have
        if not total:
            total = expected
        mode = "ab" if have else "wb"
        done = have
        last_report = 0.0
        last_data = time.time()
        with open(tmp, mode) as f:
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                last_data = time.time()
                now = time.time()
                if progress and now - last_report > 0.1:
                    progress(min(done, total or done), total or done)
                    last_report = now
                if now - last_data > 20:
                    raise RuntimeError("下载停滞")
        if progress:
            progress(min(done, total or done), total or done)


def _fetch_chunked(url, tmp, total, progress, nchunks=CHUNKS):
    """多连接分段下载。每段独立重试，越界(416)就删掉重下，绝不拼半条数据。"""
    import threading as _t

    if not total:
        raise RuntimeError("未知文件大小")
    part = (total + nchunks - 1) // nchunks
    ranges = []
    for i in range(nchunks):
        s = i * part
        e = min(total - 1, s + part - 1)
        if s <= e:
            ranges.append((i, s, e))

    # 旧分段长度对不上（上次是别的源/别的版本）就丢掉，否则续传必 416
    for i, s, e in ranges:
        fn = _part_path(tmp, i)
        if os.path.isfile(fn) and os.path.getsize(fn) > (e - s + 1):
            try:
                os.remove(fn)
            except OSError:
                pass

    lock = _t.Lock()
    errors = []

    def done_now():
        n = 0
        for i, s, e in ranges:
            fn = _part_path(tmp, i)
            if os.path.isfile(fn):
                n += min(os.path.getsize(fn), e - s + 1)
        return n

    def worker(i, start, end):
        fn = _part_path(tmp, i)
        want = end - start + 1
        for attempt in range(3):
            try:
                have = os.path.getsize(fn) if os.path.isfile(fn) else 0
                if have >= want:
                    return
                req = _request(url, {"Range": f"bytes={start + have}-{end}"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    if getattr(r, "status", 200) != 206:
                        raise RuntimeError("该源不支持分段")
                    with open(fn, "ab") as f:
                        while True:
                            chunk = r.read(65536)
                            if not chunk:
                                break
                            f.write(chunk)
                            if progress:
                                with lock:
                                    d = done_now()
                                progress(min(d, total), total)
                if os.path.getsize(fn) >= want:
                    return
                raise RuntimeError("分段短读")
            except urllib.error.HTTPError as e:
                errors.append(e)
                try:
                    os.remove(fn)      # 416 / 403：这段的 Range 不被接受，清掉重来
                except OSError:
                    pass
                if e.code in (403, 404, 410):
                    return
            except Exception as e:
                errors.append(e)
        errors.append(RuntimeError(f"分段 {i} 三次都没下完"))

    threads = [_t.Thread(target=worker, args=r, daemon=True) for r in ranges]
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout=180)
    for th in threads:
        if th.is_alive():
            raise RuntimeError("分段下载超时")

    # 拼装前逐段核对，短了就地失败，别把坏文件交给安装
    for i, s, e in ranges:
        fn = _part_path(tmp, i)
        if not os.path.isfile(fn) or os.path.getsize(fn) != (e - s + 1):
            raise RuntimeError(f"分段 {i} 不完整")
    with open(tmp, "wb") as out:
        for i, _s, _e in ranges:
            fn = _part_path(tmp, i)
            with open(fn, "rb") as f:
                shutil.copyfileobj(f, out)
            os.remove(fn)
    if progress:
        progress(total, total)


def _segmented_fetch(sources, dst, total, progress=None, workers=16,
                     chunk=512 * 1024, min_speed=200 * 1024):
    """多源分段并发下载：段级失败换源，整体太慢也会自动换到最快的源

    sources 已按速度排序；每段写进同一个文件的对应偏移，进度按已完成字节累计。
    """
    import threading as _t

    if not total:
        raise RuntimeError("未知文件大小")
    parts = (total + chunk - 1) // chunk
    with open(dst, "ab"):
        pass
    with open(dst, "r+b") as f:
        f.truncate(total)

    queue = list(range(parts))
    done = {}
    cur = {"i": 0}
    lock = _t.Lock()
    stop = {"v": False}
    errs = []

    def total_done():
        return sum(done.values())

    def take():
        with lock:
            return queue.pop(0) if queue else None

    def worker():
        try:
            fh = open(dst, "r+b")
        except OSError as e:
            errs.append(e)
            return
        try:
            while True:
                seg = take()
                if seg is None:
                    return
                start = seg * chunk
                end = min(total - 1, start + chunk - 1)
                want = end - start + 1
                for attempt in range(5):
                    with lock:
                        url = sources[cur["i"] % len(sources)]
                    try:
                        data = _range_get(url, start, end, retries=1, timeout=25)
                        if len(data) != want:
                            raise RuntimeError("分段短读")
                        fh.seek(start)
                        fh.write(data)
                        with lock:
                            done[seg] = want
                            d = total_done()
                        if progress:
                            progress(min(d, total), total)
                        break
                    except Exception as e:
                        with lock:
                            cur["i"] += 1      # 这段换下一个源重试
                        if attempt == 4:
                            errs.append(e)
                            break          # 这段放弃，最后统一报缺
        finally:
            fh.close()

    def supervisor():
        last_d, last_t = 0, time.time()
        while not stop["v"]:
            time.sleep(4)
            now = time.time()
            with lock:
                d = total_done()
                nsrc = len(sources)
            speed = (d - last_d) / max(now - last_t, 0.1)
            last_d, last_t = d, now
            if speed < min_speed and nsrc > 1:
                with lock:
                    cur["i"] += 1          # 整体太慢，换源
                errs.append(RuntimeError(f"速度 {speed/1024:.0f} KB/s，换源"))

    ths = [_t.Thread(target=worker, daemon=True) for _ in range(min(workers, parts))]
    for t in ths:
        t.start()
    sup = _t.Thread(target=supervisor, daemon=True)
    sup.start()
    for t in ths:
        t.join()
    stop["v"] = True
    if len(done) < parts:
        missing = parts - len(done)
        raise RuntimeError(f"还有 {missing} 段没下完")
    if progress:
        progress(total, total)


def _fetch_any(url, tmp, expected, progress):
    """先问远端要真实大小，再决定分段；两种模式都失败就抛错，交给下一个源"""
    size = _remote_size(url) or expected
    if size and (not expected or size == expected):
        try:
            _fetch_chunked(url, tmp, size, progress, CHUNKS)
            return
        except Exception:
            _drop_parts(tmp)
            try:
                os.remove(tmp)      # 分段没写 tmp，残留的是旧版的半成品，续传会拼错
            except OSError:
                pass
    _fetch(url, tmp, size or expected, progress)


def download_release(rel, progress=None, kind="addon"):
    """下载到缓存，返回本地路径。kind 为 addon（ReShade 插件）或 standalone"""
    if kind == "standalone":
        if not rel.standalone_url:
            raise RuntimeError("这个版本没有独立版文件")
        src_url, src_size, src_digest = (rel.standalone_url, rel.standalone_size,
                                         rel.standalone_digest)
        fname = STANDALONE_NAME
    elif kind == "win32":
        if not rel.win32_url:
            raise RuntimeError("这个版本没有 32 位包")
        src_url, src_size, src_digest = rel.win32_url, rel.win32_size, rel.win32_digest
        fname = "mfgunlock-32bit.zip"
    else:
        src_url, src_size, src_digest = rel.url, rel.size, rel.digest
        fname = ADDON_NAME
    cache_dir = os.path.join(CACHE_DIR, rel.tag)
    os.makedirs(cache_dir, exist_ok=True)
    dst = os.path.join(cache_dir, fname)
    if os.path.isfile(dst) and (not src_size or os.path.getsize(dst) == src_size):
        # 缓存也要对摘要：上次断网/被劫持写坏的包不能再拿去装
        if not src_digest or sha256_of(dst) == src_digest:
            return dst
        try:
            os.remove(dst)
        except OSError:
            pass

    tmp = dst + ".part"
    # 上次失败留下的半成品：大小对不上就清掉，否则 Range 越界 → 416
    if os.path.isfile(tmp) and src_size and os.path.getsize(tmp) > src_size:
        try:
            os.remove(tmp)
        except OSError:
            pass
    _drop_parts(tmp)

    ranked = rank_sources(src_url)
    if not ranked:
        raise RuntimeError("所有下载源都不可达，请检查网络或改用「本地安装」")
    sources = [u for u, _sp in ranked]
    total = src_size or _remote_size(sources[0])

    last_err = None
    if total:
        try:
            try:
                os.remove(tmp)
            except OSError:
                pass
            _segmented_fetch(sources, tmp, total, progress)
        except Exception as e:
            last_err = e
            try:
                os.remove(tmp)
            except OSError:
                pass

    if not os.path.isfile(tmp) or (total and os.path.getsize(tmp) != total):
        # 分段不行就退回单连接，逐源试
        for u in sources:
            try:
                _fetch(u, tmp, total, progress)
                break
            except Exception as e:
                last_err = e
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    if total and os.path.getsize(tmp) != total:
        raise RuntimeError(f"大小不符（{os.path.getsize(tmp)}/{total}）：{last_err}")
    if src_digest and sha256_of(tmp) != src_digest:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise RuntimeError("校验失败（该源文件被改动）")
    os.replace(tmp, dst)
    return dst


# --------------------------------------------------------------------------
# Streamline 2.14.16 运行库（面板那个 CMD 助手的替代，走镜像 + 只取需要的文件）
# --------------------------------------------------------------------------

STREAMLINE_URL = ("https://github.com/NVIDIA-RTX/Streamline/releases/download/"
                  f"v{STREAMLINE_VERSION}/streamline-sdk-v{STREAMLINE_VERSION}.zip")


def _range_get(url, a, b, retries=3, timeout=30):
    last = None
    for i in range(retries):
        try:
            with urllib.request.urlopen(
                    _request(url, {"Range": f"bytes={a}-{b}"}), timeout=timeout) as r:
                if getattr(r, "status", 200) not in (200, 206):
                    raise RuntimeError(f"HTTP {getattr(r, 'status', 0)}")
                return r.read()
        except Exception as e:
            last = e
            time.sleep(0.6)
    raise RuntimeError(f"读取失败：{last}")


def streamline_candidates():
    return [STREAMLINE_URL] + [m + STREAMLINE_URL for m in MIRRORS]


def rank_probe(urls, sample=49152, timeout=6):
    """并发试读一小段，返回 [(url, 速度)] 由快到慢（速度为 0 的排最后）"""
    import threading as _t

    scores = [0.0] * len(urls)

    def probe(i, u):
        try:
            t0 = time.time()
            data = _range_get(u, 0, sample - 1, retries=1, timeout=timeout)
            dt = max(time.time() - t0, 0.01)
            if len(data) >= sample * 0.9:
                scores[i] = len(data) / dt
        except Exception:
            scores[i] = 0.0

    ths = [_t.Thread(target=probe, args=(i, u), daemon=True) for i, u in enumerate(urls)]
    for t in ths:
        t.start()
    for t in ths:
        t.join(timeout + 3)
    order = sorted(range(len(urls)), key=lambda i: -scores[i])
    return [(urls[i], scores[i]) for i in order]


def pick_fastest(urls, sample=49152, timeout=6):
    ranked = rank_probe(urls, sample, timeout)
    return ranked[0] if ranked else ("", 0)


def _zip_rows(url, size=0):
    """返回中央目录条目。只读尾部 128 KB，不下整个包；size 可由 release API 给出"""
    size = size or _remote_size(url)
    if not size:
        raise RuntimeError("取不到文件大小")
    tail_data = _range_get(url, max(0, size - 131072), size - 1)
    i = tail_data.rfind(b"PK\x05\x06")
    if i < 0:
        raise RuntimeError("不是有效的 zip 包")
    cd_size = struct.unpack_from("<I", tail_data, i + 12)[0]
    cd_off = struct.unpack_from("<I", tail_data, i + 16)[0]
    if not cd_size or not cd_off:
        raise RuntimeError("zip 目录损坏")
    cd = _range_get(url, cd_off, cd_off + cd_size - 1)
    rows, pos = [], 0
    while pos + 46 <= len(cd) and cd[pos:pos + 4] == b"PK\x01\x02":
        method = struct.unpack_from("<H", cd, pos + 10)[0]
        crc = struct.unpack_from("<I", cd, pos + 16)[0]
        csize = struct.unpack_from("<I", cd, pos + 20)[0]
        usize = struct.unpack_from("<I", cd, pos + 24)[0]
        nlen = struct.unpack_from("<H", cd, pos + 28)[0]
        elen = struct.unpack_from("<H", cd, pos + 30)[0]
        clen = struct.unpack_from("<H", cd, pos + 32)[0]
        lho = struct.unpack_from("<I", cd, pos + 42)[0]
        name = cd[pos + 46:pos + 46 + nlen].decode("utf-8", "ignore")
        rows.append({"name": name, "method": method, "crc": crc,
                     "csize": csize, "usize": usize, "lho": lho})
        pos += 46 + nlen + elen + clen
    return rows


def _local_data_offset(url, row):
    lh = _range_get(url, row["lho"], row["lho"] + 29)
    nlen, elen = struct.unpack_from("<H", lh, 26)[0], struct.unpack_from("<H", lh, 28)[0]
    return row["lho"] + 30 + nlen + elen


def _member_targets(rows):
    """从中央目录里挑出 bin/x64 下那六个 DLL 和 license.txt"""
    want = set(STREAMLINE_FILES) | {STREAMLINE_LICENSE}
    picked = []
    for r in rows:
        parts = r["name"].split("/")
        base = parts[-1]
        if base not in want:
            continue
        if base == STREAMLINE_LICENSE:
            if len(parts) == 1:
                picked.append(r)
        elif len(parts) == 3 and parts[0] == "bin" and parts[1] == "x64":
            picked.append(r)
    return picked


def _fetch_zip_selected(url, picked, progress=None, workers=8, chunk=512 * 1024,
                        alternates=()):
    """按中央目录条目，分段并发取指定成员并解压校验。picked: {文件名: row}

    alternates：备用源。某一段在某个源上失败，换下一个源重试，不必整包重来。
    """
    urls = [url] + [u for u in alternates if u and u != url]
    import threading as _t
    from concurrent.futures import ThreadPoolExecutor

    targets = list(picked.values())
    total = sum(r["csize"] for r in targets)
    done = {"n": 0}
    lock = _t.Lock()
    lock_parts = _t.Lock()
    parts = {r["name"]: [] for r in targets}
    errs = []

    def fetch(row, start, end):
        data, last = None, None
        for u in urls:
            try:
                data = _range_get(u, start, end, retries=2, timeout=40)
                if len(data) != end - start + 1:
                    raise RuntimeError("分段长度不符")
                break
            except Exception as e:
                data, last = None, e
        if data is None:
            raise RuntimeError(f"分段 {start}-{end} 全部源都失败：{last}")
        with lock_parts:
            parts[row["name"]].append((start, data))
        with lock:
            done["n"] += len(data)
            d = done["n"]
        if progress:
            progress(min(d, total), total)

    tasks = []
    for r in targets:
        off = _local_data_offset(url, r)
        step = max(256 * 1024, chunk)
        s = 0
        while s < r["csize"]:
            e = min(r["csize"] - 1, s + step - 1)
            tasks.append((r, off + s, off + e))
            s = e + 1

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(fetch, r, a, b) for r, a, b in tasks]
        for f in futs:
            try:
                f.result()
            except Exception as e:
                errs.append(e)
    if errs:
        raise RuntimeError(f"下载失败：{errs[0]}")

    out = {}
    for name, r in picked.items():
        blob = b"".join(d for _s, d in sorted(parts[r["name"]]))
        if len(blob) != r["csize"]:
            raise RuntimeError(f"{name} 分段拼装失败")
        if r["method"] == 8:
            raw = zlib.decompressobj(-15).decompress(blob)
        elif r["method"] == 0:
            raw = blob
        else:
            raise RuntimeError(f"{name} 压缩方式不支持")
        if len(raw) != r["usize"] or (zlib.crc32(raw) & 0xFFFFFFFF) != r["crc"]:
            raise RuntimeError(f"{name} 校验失败")
        out[name] = raw
    if progress:
        progress(total, total)
    return out


def download_streamline(progress=None):
    """下载并解出 Streamline 2.14.16 的六个文件，返回 {文件名: 字节}

    只取需要的 5 MB，不是整个 276 MB 的 SDK 包；并发分段，走最快的镜像。
    """
    last = None
    for url, speed in rank_probe(streamline_candidates()):
        if not speed:
            continue
        try:
            rows = _zip_rows(url)
            picked = {r["name"].split("/")[-1]: r for r in _member_targets(rows)}
            missing = [n for n in STREAMLINE_FILES if n not in picked]
            if missing:
                raise RuntimeError("压缩包里缺文件：" + "、".join(missing))
            return _fetch_zip_selected(
                url, picked, progress,
                alternates=[u for u, sp in rank_probe(streamline_candidates()) if sp])
        except Exception as e:
            last = e
            continue
    raise RuntimeError(f"Streamline 下载失败：{last or '所有下载源都不可达'}")


def streamline_state(exe_dir):
    """返回 (已有几个, 缺哪些)"""
    if not exe_dir:
        return 0, list(STREAMLINE_FILES)
    d = os.path.join(exe_dir, STREAMLINE_DIR)
    missing = [n for n in STREAMLINE_FILES if not os.path.isfile(os.path.join(d, n))]
    return len(STREAMLINE_FILES) - len(missing), missing


def installed_standalone(game):
    """按安装清单判断这个游戏是不是用独立版装的，返回代理文件名"""
    try:
        man = _load_manifest(game)
    except Exception:
        return ""
    for f in man.get("files", []):
        base = os.path.basename(f.get("p", "")).lower()
        if base in PROXY_NAMES and os.path.isfile(f.get("p", "")):
            return base
    return ""


def install_standalone(game, src):
    """把单文件独立版改名成代理 DLL 放进去（不需要 ReShade）"""
    if not game.exe_dir or not os.path.isdir(game.exe_dir):
        return False, "找不到 exe 目录"
    if not os.path.isfile(src):
        return False, "安装包不存在"
    for n in PROXY_NAMES:
        cur = os.path.join(game.exe_dir, n)
        if not os.path.isfile(cur):
            shutil.copy2(src, cur)
            mark_installed(game, files=[(cur, "")])
            game.standalone = n
            return True, (f"已装成独立版：{n}（不需要 ReShade）\n"
                          "想换回 ReShade 版：先卸载，再点一次「一键安装」")
    return False, ("dxgi / winmm / dinput8 / version 都已被占用，"
                   "请先移除占用的代理 DLL，或改用 ReShade 版")


def dxvk_asset(timeout=20):
    """DXVK 最新版 tar.gz（只取里面的 x32 DLL）"""
    u = "https://api.github.com/repos/doitsujin/dxvk/releases/latest"
    d = json.load(urllib.request.urlopen(
        _request(u, {"Accept": "application/vnd.github+json"}), timeout=timeout))
    for a in d.get("assets", []):
        if a.get("name", "").lower().endswith(".tar.gz"):
            return a["browser_download_url"], a.get("size", 0), d.get("tag_name", "")
    raise RuntimeError("DXVK 发布里没找到 tar.gz")


def download_dxvk_x32(pick, progress=None):
    """下载 DXVK 并按需取出 x32 下的 dll，返回 {文件名: 字节}"""
    url0, size, tag = dxvk_asset()
    ranked = rank_sources(url0)
    if not ranked:
        raise RuntimeError("DXVK 所有下载源都不可达")
    sources = [u for u, _sp in ranked]
    tmp = os.path.join(tempfile.gettempdir(), f"dxvk-{tag}.tar.gz")
    total = size or _remote_size(sources[0])
    try:
        os.remove(tmp)
    except OSError:
        pass
    _segmented_fetch(sources, tmp, total, progress, workers=12)
    out = {}
    want = {f"x32/{n}" for n in pick}
    with tarfile.open(tmp, "r:gz") as tf:
        for m in tf.getmembers():
            parts = m.name.replace("\\", "/").split("/")
            base = "/".join(parts[-2:]) if len(parts) >= 2 else m.name
            if base in want and m.isfile():
                f = tf.extractfile(m)
                if f:
                    out[parts[-1]] = f.read()
    try:
        os.remove(tmp)
    except OSError:
        pass
    missing = [n for n in pick if n not in out]
    if missing:
        raise RuntimeError(f"DXVK {tag} 里缺：" + "、".join(missing))
    return out


def install_32bit(game, rel, progress=None):
    """2.1 的 32 位方案：vulkan-1.dll + MFGUnlock-Helper64 + DXVK x32

    不覆盖游戏目录里已有的同名文件；装完还需要用户手动跑一次
    MFGUnlock-Helper64\\MFGUnlockHelper64.exe 让助手去下 NVIDIA 的 Streamline。
    """
    if game.arch != "x86":
        return False, "这不是 32 位游戏，用「一键安装」即可"
    exe_dir = game.exe_dir
    if not exe_dir or not os.path.isdir(exe_dir):
        return False, "找不到 exe 目录"
    imps = pe_imports(game.exe)
    pick = ["d3d9.dll"] if "d3d9.dll" in imps else ["d3d11.dll", "dxgi.dll"]
    need = ["vulkan-1.dll", os.path.join("MFGUnlock-Helper64", "MFGUnlockHelper64.exe"),
            os.path.join("MFGUnlock-Helper64", "winmm.dll")] + pick
    clash = [n for n in need if os.path.exists(os.path.join(exe_dir, n))]
    if clash:
        return False, ("这些文件已在游戏目录里，为避免覆盖别的 mod 已中止：\n"
                       + "\n".join(clash))
    zp = download_release(rel, progress, kind="win32")
    dx = download_dxvk_x32(pick, progress)
    files = []
    with zipfile.ZipFile(zp) as z:
        for n in z.namelist():
            if n.lower().endswith("readme.txt") or n.lower().endswith("licenses.txt"):
                continue
            data = z.read(n)
            dst = os.path.join(exe_dir, n.replace("/", os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as f:
                f.write(data)
            files.append((dst, ""))
    for n, data in dx.items():
        dst = os.path.join(exe_dir, n)
        with open(dst, "wb") as f:
            f.write(data)
        files.append((dst, ""))
    mark_installed(game, files=files, dirs=[os.path.join(exe_dir, "MFGUnlock-Helper64")])
    return True, ("已装 32 位方案（DXVK：" + "、".join(pick) + "）\n"
                  "下一步：运行一次 MFGUnlock-Helper64\\MFGUnlockHelper64.exe，"
                  "让它下载 NVIDIA 的 Streamline 文件，然后启动游戏")


def install_streamline(game, files):
    """写入 exe 目录下的 MFGUnlock-Streamline，旧文件进备份"""
    if not game.exe_dir or not os.path.isdir(game.exe_dir):
        return False, "游戏目录不存在"
    d = os.path.join(game.exe_dir, STREAMLINE_DIR)
    os.makedirs(d, exist_ok=True)
    backup = ""
    existing = [n for n in files if os.path.isfile(os.path.join(d, n))]
    if existing:
        backup = _backup_dir_for(game)
        for n in existing:
            try:
                shutil.copy2(os.path.join(d, n), os.path.join(backup, n))
            except OSError:
                pass
    for name, data in files.items():
        with open(os.path.join(d, name), "wb") as f:
            f.write(data)
    mark_installed(game, dirs=[d])
    have, missing = streamline_state(game.exe_dir)
    if missing:
        return False, "写入后仍缺：" + "、".join(missing)
    return True, f"已写入 {len(files)} 个文件到 {STREAMLINE_DIR}" + (
        "\n旧文件已备份到：\n" + backup if backup else "")


# --------------------------------------------------------------------------
# Intel XeSS 运行时（面板那个助手也是从 GitHub 拉 73 MB 的 SDK）
# --------------------------------------------------------------------------

INTEL_REPO = "intel/xess"
INTEL_NEED = ("libxess_fg.dll", "libxell.dll")


def intel_asset(timeout=20):
    """Intel 官方 xess 仓库最新 release 里的 zip"""
    u = f"https://api.github.com/repos/{INTEL_REPO}/releases/latest"
    req = _request(u, {"Accept": "application/vnd.github+json"})
    d = json.load(urllib.request.urlopen(req, timeout=timeout))
    for a in d.get("assets", []):
        if a.get("name", "").lower().endswith(".zip"):
            return a["browser_download_url"], a.get("size", 0), d.get("tag_name", "")
    raise RuntimeError("Intel 仓库里没找到 zip 包")


def download_intel_runtime(progress=None):
    """只取 bin/libxess_fg.dll 与 bin/libxell.dll（约 13 MB，不是 73 MB）"""
    url0, size, tag = intel_asset()
    cands = [url0] + [m + url0 for m in MIRRORS]
    files = None
    last = None
    for url, speed in rank_probe(cands):
        if not speed:
            continue
        try:
            rows = _zip_rows(url, size)
            picked = {}
            for r in rows:
                parts = r["name"].split("/")
                if len(parts) == 2 and parts[0] == "bin" and parts[1] in INTEL_NEED:
                    picked[parts[1]] = r
            missing = [n for n in INTEL_NEED if n not in picked]
            if missing:
                raise RuntimeError(f"{tag} 里没有：" + "、".join(missing))
            files = _fetch_zip_selected(
                url, picked, progress, workers=16,
                alternates=[u for u, sp in rank_probe(cands) if sp])
            break
        except Exception as e:
            last = e
            continue
    if not files:
        raise RuntimeError(f"Intel 运行库下载失败：{last or '所有下载源都不可达'}")

    tmpdir = tempfile.mkdtemp(prefix="mfgintel_")
    try:
        for name, data in files.items():
            p = os.path.join(tmpdir, name)
            with open(p, "wb") as f:
                f.write(data)
            need = INTEL_XESS_VER if name == "libxess_fg.dll" else INTEL_XELL_VER
            v = file_version(p)
            if not v or v < need:
                raise RuntimeError(f"{tag} 的 {name} 版本 {version_str(v)} 低于要求的 "
                                   f"{version_str(need)}")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return files


def install_intel_runtime(game, files):
    """写到 exe 目录，同名旧文件改名 .bak（与 place_intel_files 的约定一致）"""
    if not game.exe_dir or not os.path.isdir(game.exe_dir):
        return False, "找不到 exe 目录"
    for name, data in files.items():
        dp = os.path.join(game.exe_dir, name)
        try:
            if os.path.isfile(dp):
                os.replace(dp, dp + ".bak")
            with open(dp, "wb") as f:
                f.write(data)
            mark_installed(game, files=[(dp, dp + ".bak" if os.path.isfile(dp + ".bak") else "")])
        except OSError as e:
            return False, f"写入 {name} 失败：{e}"
    game.xmx_ready = intel_ready(game.exe_dir)
    return (game.xmx_ready,
            "已放入 libxess_fg.dll 与 libxell.dll（旧文件改名 .bak）"
            if game.xmx_ready else "写入完成但版本校验未通过")


# --------------------------------------------------------------------------
# 安装 / 卸载
# --------------------------------------------------------------------------

def _backup_dir_for(game):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    safe = re.sub(r'[<>:"/\\|?*]', "_", game.name)[:40]
    d = os.path.join(BACKUP_DIR, f"{stamp}_{safe}")
    os.makedirs(d, exist_ok=True)
    return d


def install(game, src_addon):
    """复制 addon 到游戏 exe 目录，返回 (ok, message, backup_dir)"""
    if not game.exe_dir or not os.path.isdir(game.exe_dir):
        return False, "游戏主程序目录不存在", ""
    dst = os.path.join(game.exe_dir, ADDON_NAME)
    backup = ""
    if os.path.isfile(dst):
        backup = _backup_dir_for(game)
        shutil.copy2(dst, os.path.join(backup, ADDON_NAME))
    shutil.copy2(src_addon, dst)
    mark_installed(game, files=[(dst, os.path.join(backup, ADDON_NAME) if backup else "")])
    game.installed_version = file_version(dst) or (0, 0, 0, 0)
    msg = f"已安装到 {game.exe_dir}"
    if not game.reshade:
        msg += "\n\n注意：未检测到 ReShade（add-on 版），插件暂时不会加载。"
    dups = dup_addons(game.exe_dir)
    if dups:
        msg += ("\n\n⚠ 同目录还有其它解锁插件：" + "、".join(dups) +
                "\n1.9 起面板会警告重复加载，建议只留一个。")
    if game.pre_ada:
        msg += ("\n\n20/30 系首次使用：插件要在游戏启动 Streamline 之前加载，"
                "进游戏后完全退出、再进第二次才会生效（HAGS 必须开启）。")
    return True, msg, backup


def _manifest_file(game):
    key = hashlib.sha1(os.path.normcase(game.path).encode("utf-8")).hexdigest()[:16]
    return os.path.join(MANIFEST_DIR, key + ".json")


def _load_manifest(game):
    p = _manifest_file(game)
    if not os.path.isfile(p):
        return {"path": game.path, "files": [], "dirs": []}
    try:
        with open(p, "r", encoding="utf-8") as f:
            d = json.load(f)
        d.setdefault("files", [])
        d.setdefault("dirs", [])
        return d
    except Exception:
        return {"path": game.path, "files": [], "dirs": []}


def has_manifest(game):
    return os.path.isfile(_manifest_file(game))


def _save_manifest(game, d):
    try:
        os.makedirs(MANIFEST_DIR, exist_ok=True)
        with open(_manifest_file(game), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def mark_installed(game, files=(), dirs=()):
    """记录这次安装写了哪些文件（以及原文件备份在哪），卸载时逐项还原"""
    d = _load_manifest(game)
    have = {os.path.normcase(f["p"]) for f in d["files"]}
    for p, b in files:
        if not p or os.path.normcase(p) in have:
            continue
        d["files"].append({"p": p, "b": b or ""})
        have.add(os.path.normcase(p))
    for p in dirs:
        if p and p not in d["dirs"]:
            d["dirs"].append(p)
    _save_manifest(game, d)


def uninstall(game):
    """按安装清单逐项还原/移除，再兜底清扫运行时产物。返回 (ok, message)"""
    if not game.exe_dir:
        return False, "未找到游戏目录"
    exe_dir = game.exe_dir
    man = _load_manifest(game)
    backup = _backup_dir_for(game)
    moved, restored, failed = [], [], []

    def _bag(p):
        """移进本次备份目录"""
        try:
            shutil.move(p, os.path.join(backup, os.path.basename(p)))
            moved.append(os.path.basename(p))
            return True
        except Exception as e:
            failed.append(f"{os.path.basename(p)}：{e}")
            return False

    # ① 清单：有备份的还原，没备份的（是我们新增的）直接移走
    for f in man.get("files", []):
        p = f.get("p", "")
        b = f.get("b", "")
        if not p or not os.path.isfile(p):
            continue
        if b and os.path.isfile(b):
            if _bag(p):
                try:
                    shutil.copy2(b, p)
                    restored.append(os.path.basename(p))
                except Exception as e:
                    failed.append(f"还原 {os.path.basename(p)} 失败：{e}")
        else:
            _bag(p)

    # ② 清单里的目录（例如 MFGUnlock-Streamline）
    for d in man.get("dirs", []):
        if d and os.path.isdir(d):
            try:
                shutil.move(d, os.path.join(backup, os.path.basename(d)))
                moved.append(os.path.basename(d) + os.sep)
            except Exception as e:
                failed.append(f"{os.path.basename(d)}：{e}")

    # ③ Intel 运行时：有 .bak 说明是我们换上去的，还原原文件；
    #    没清单的老版本安装（插件还在）也按我们的文件处理
    own_intel = (bool(man.get("files")) or bool(game.installed_version)
                 or os.path.isfile(os.path.join(exe_dir, "ReShade.log")))
    for n in INTEL_FILES:
        cur = os.path.join(exe_dir, n)
        bak = cur + ".bak"
        if os.path.isfile(bak):
            if os.path.isfile(cur):
                _bag(cur)
            try:
                os.replace(bak, cur)
                restored.append(n)
            except OSError as e:
                failed.append(f"还原 {n} 失败：{e}")
        elif os.path.isfile(cur):
            rec = {os.path.normcase(f["p"]) for f in man.get("files", [])}
            if os.path.normcase(cur) in rec or own_intel:
                _bag(cur)

    # ④ 兜底清扫：插件文件、运行时日志、崩溃转储、.bak 残留
    leftovers = list(MOD_FILES) + list(MOD_DIRS) + [
        "ReShade.log", "ReShade64.log", "ReShade.ini.bak", "ReShadePreset.ini",
        "libxess_fg.dll.bak", "libxell.dll.bak",
    ]
    for n in leftovers:
        p = os.path.join(exe_dir, n)
        if os.path.isdir(p):
            try:
                shutil.move(p, os.path.join(backup, n))
                moved.append(n + os.sep)
            except Exception as e:
                failed.append(f"{n}：{e}")
        elif os.path.isfile(p):
            _bag(p)
    try:
        for f in os.listdir(exe_dir):
            low = f.lower()
            if low.startswith(("mfgadaunlock-crash", "mfgunlock", "renodx-mfgunlock")):
                p = os.path.join(exe_dir, f)
                if os.path.isfile(p):
                    _bag(p)
    except OSError:
        pass

    # 清单用完就删
    try:
        os.remove(_manifest_file(game))
    except OSError:
        pass

    game.installed_version = None
    if not moved and not restored and not failed:
        return False, "该目录下没有找到本工具安装的文件"
    msg = []
    if moved:
        msg.append("已移出 %d 项" % len(moved))
    uniq = list(dict.fromkeys(restored))
    if uniq:
        msg.append("已还原原始文件 %d 个（%s）" % (len(uniq), "、".join(uniq[:6])))
    if failed:
        msg.append("失败 %d 项：%s" % (len(failed), "；".join(failed[:4])))
    return (not failed), "\n".join(msg) + "\n备份位于：\n" + backup


def open_folder(path):
    """打开资源管理器，并让它到前台"""
    if not path or not os.path.exists(path):
        return
    try:
        # 允许接下来启动的进程获得前台权限，否则窗口会在后台
        ctypes.windll.user32.AllowSetForegroundWindow(-1)   # ASFW_ANY
    except Exception:
        pass
    try:
        ctypes.windll.shell32.ShellExecuteW(None, "open", str(path), None, None, 1)
    except Exception:
        try:
            os.startfile(path)  # noqa: S606
        except Exception:
            pass
