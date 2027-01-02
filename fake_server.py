# -*- coding: utf-8 -*-
"""
头条发布助手 - 本地伪服务器 v7.1 (纯手机版 / 内置纯 Python AES)

与 v7 相同逻辑：搜索收割候选 + 播放令牌验证入池 + 置顶 ID 优先。
唯一区别：AES-128-CBC 改为内置纯 Python 实现（与 pycryptodome/cryptography 字节级等价），
不再依赖任何第三方加密库 —— 手机上只需 python + websockets。
"""
import asyncio, sys, os, time, json, re, gzip, hashlib, base64, threading, urllib.request, urllib.parse
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

KEY = b'77117bd1ceefe13c'
IV = KEY
UA_M  = 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36'
UA_PC = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36'
BASE      = os.path.dirname(os.path.abspath(__file__))
PIN_FILE  = os.path.join(BASE, 'video_ids.txt')
POOL_FILE = os.path.join(BASE, 'verified_pool.txt')
SENT_FILE = os.path.join(BASE, 'sent_ids.txt')   # 已派发过的视频,重启也不重发
FALLBACK  = '7692877234081497088'
KEYWORDS  = ['军事装备视频', '中国空军视频', '导弹试射视频', '财阀视频', '富婆视频', '航母视频', '大国重器视频',
             '行业揭秘视频', '涨知识视频', '风水面相视频',
             '国际局势视频', '国际热点视频', '中东局势视频', '台海局势视频', '中美关系视频',
             '古巴局势视频', '美国古巴冲突视频', '美国动武视频']

# ── 视频验证增强（真正的废号根因：下载没完成就发布 → 半截文件 → 报"格式不对"）──
# 小视频(几MB)秒下完没事；大文件下得慢，脚本没等下载完就去发布 → 竞态。
# 所以真正该按「文件体积」过滤，只留下载得快的小视频。
MAX_VIDEO_SECONDS = 360      # 时长上限（秒）= 6 分钟，超时直接拒
MAX_VIDEO_MB      = 60       # 体积提示阈值（6分钟约60MB），只提示、不拒绝
VERIFY_PLAY_URL   = True     # 请求 VOD 校验真实地址（拿不到的才是真废号）
MIN_AGE_HOURS     = 12       # 发布时间下限：刚发的太新，容易被原作者删/举报，先不收
MAX_AGE_HOURS     = 72       # 发布时间上限：超过 72 小时(3天)的新闻已过时，不收
# 新闻类关键词（这些才做时效过滤；其它类型不限时间）
NEWS_KEYWORDS     = ['国际局势视频', '国际热点视频', '中东局势视频', '台海局势视频',
                     '中美关系视频', '古巴局势视频', '美国古巴冲突视频', '美国动武视频']

# ── 自更新：一键把最新脚本同步到手机（服务器拉取 → 替换自己 → 重启）────
# 把 UPDATE_URL 填成最新 fake_server.py 的直链：
#   局域网：http://电脑IP:8000/fake_server.py   （电脑双击 一键更新.bat 即可）
#   公网：  任意能直链到 .py 的地址（gist raw 等），手机用流量也能更
# 留空 = 关闭自更新。
UPDATE_URL      = ""          # 关闭自动更新（手机连不上 GitHub，先关掉）
UPDATE_INTERVAL = 15         # 检查间隔（秒）。15 秒 ≈ 电脑点完手机十几秒内自动更新
CLEAR_POOL_ON_UPDATE = True  # 更新成功后清空素材池，重启自动重新收割（不用旧素材）
UPDATE_MARK     = os.path.join(BASE, '.updated_flag')  # 自动更新标记，用于回报电脑"成功"

# ── 远程急停开关：GitHub 上 control.txt，「1」= 正常，「0」= 停用 ──
CONTROL_URL      = ""          # 关闭急停开关（同样依赖 GitHub，先关掉）
CONTROL_INTERVAL = 45        # 每 45 秒检查一次开关

# ── 纯 Python AES-128-CBC + PKCS7（与标准实现等价） ──────────
_SBOX = [
0x63,0x7c,0x77,0x7b,0xf2,0x6b,0x6f,0xc5,0x30,0x01,0x67,0x2b,0xfe,0xd7,0xab,0x76,
0xca,0x82,0xc9,0x7d,0xfa,0x59,0x47,0xf0,0xad,0xd4,0xa2,0xaf,0x9c,0xa4,0x72,0xc0,
0xb7,0xfd,0x93,0x26,0x36,0x3f,0xf7,0xcc,0x34,0xa5,0xe5,0xf1,0x71,0xd8,0x31,0x15,
0x04,0xc7,0x23,0xc3,0x18,0x96,0x05,0x9a,0x07,0x12,0x80,0xe2,0xeb,0x27,0xb2,0x75,
0x09,0x83,0x2c,0x1a,0x1b,0x6e,0x5a,0xa0,0x52,0x3b,0xd6,0xb3,0x29,0xe3,0x2f,0x84,
0x53,0xd1,0x00,0xed,0x20,0xfc,0xb1,0x5b,0x6a,0xcb,0xbe,0x39,0x4a,0x4c,0x58,0xcf,
0xd0,0xef,0xaa,0xfb,0x43,0x4d,0x33,0x85,0x45,0xf9,0x02,0x7f,0x50,0x3c,0x9f,0xa8,
0x51,0xa3,0x40,0x8f,0x92,0x9d,0x38,0xf5,0xbc,0xb6,0xda,0x21,0x10,0xff,0xf3,0xd2,
0xcd,0x0c,0x13,0xec,0x5f,0x97,0x44,0x17,0xc4,0xa7,0x7e,0x3d,0x64,0x5d,0x19,0x73,
0x60,0x81,0x4f,0xdc,0x22,0x2a,0x90,0x88,0x46,0xee,0xb8,0x14,0xde,0x5e,0x0b,0xdb,
0xe0,0x32,0x3a,0x0a,0x49,0x06,0x24,0x5c,0xc2,0xd3,0xac,0x62,0x91,0x95,0xe4,0x79,
0xe7,0xc8,0x37,0x6d,0x8d,0xd5,0x4e,0xa9,0x6c,0x56,0xf4,0xea,0x65,0x7a,0xae,0x08,
0xba,0x78,0x25,0x2e,0x1c,0xa6,0xb4,0xc6,0xe8,0xdd,0x74,0x1f,0x4b,0xbd,0x8b,0x8a,
0x70,0x3e,0xb5,0x66,0x48,0x03,0xf6,0x0e,0x61,0x35,0x57,0xb9,0x86,0xc1,0x1d,0x9e,
0xe1,0xf8,0x98,0x11,0x69,0xd9,0x8e,0x94,0x9b,0x1e,0x87,0xe9,0xce,0x55,0x28,0xdf,
0x8c,0xa1,0x89,0x0d,0xbf,0xe6,0x42,0x68,0x41,0x99,0x2d,0x0f,0xb0,0x54,0xbb,0x16]
_INV_SBOX = [0] * 256
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36]

def _xtime(a):
    a <<= 1
    return (a ^ 0x1b) & 0xff if a & 0x100 else a

def _gmul(a, b):
    r = 0
    for _ in range(8):
        if b & 1:
            r ^= a
        a = _xtime(a)
        b >>= 1
    return r & 0xff

def _expand_key(key):
    w = [list(key[4 * i:4 * i + 4]) for i in range(4)]
    for i in range(4, 44):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= _RCON[i // 4 - 1]
        w.append([a ^ b for a, b in zip(w[i - 4], t)])
    return w

def _mix_column(col):
    a0, a1, a2, a3 = col
    return [_gmul(a0, 2) ^ _gmul(a1, 3) ^ a2 ^ a3,
            a0 ^ _gmul(a1, 2) ^ _gmul(a2, 3) ^ a3,
            a0 ^ a1 ^ _gmul(a2, 2) ^ _gmul(a3, 3),
            _gmul(a0, 3) ^ a1 ^ a2 ^ _gmul(a3, 2)]

def _inv_mix_column(col):
    a0, a1, a2, a3 = col
    return [_gmul(a0, 14) ^ _gmul(a1, 11) ^ _gmul(a2, 13) ^ _gmul(a3, 9),
            _gmul(a0, 9) ^ _gmul(a1, 14) ^ _gmul(a2, 11) ^ _gmul(a3, 13),
            _gmul(a0, 13) ^ _gmul(a1, 9) ^ _gmul(a2, 14) ^ _gmul(a3, 11),
            _gmul(a0, 11) ^ _gmul(a1, 13) ^ _gmul(a2, 9) ^ _gmul(a3, 14)]

def _encrypt_block(block, w):
    s = [list(block[4 * c:4 * c + 4]) for c in range(4)]
    s = [[a ^ b for a, b in zip(s[c], w[c])] for c in range(4)]
    for rnd in range(1, 10):
        s = [[_SBOX[b] for b in col] for col in s]
        s = [[s[(c + r) % 4][r] for r in range(4)] for c in range(4)]
        s = [_mix_column(col) for col in s]
        s = [[a ^ b for a, b in zip(s[c], w[rnd * 4 + c])] for c in range(4)]
    s = [[_SBOX[b] for b in col] for col in s]
    s = [[s[(c + r) % 4][r] for r in range(4)] for c in range(4)]
    s = [[a ^ b for a, b in zip(s[c], w[40 + c])] for c in range(4)]
    out = bytearray(16)
    for c in range(4):
        for r in range(4):
            out[4 * c + r] = s[c][r]
    return bytes(out)

def _decrypt_block(block, w):
    s = [list(block[4 * c:4 * c + 4]) for c in range(4)]
    s = [[a ^ b for a, b in zip(s[c], w[40 + c])] for c in range(4)]
    for rnd in range(9, 0, -1):
        s = [[s[(c - r) % 4][r] for r in range(4)] for c in range(4)]
        s = [[_INV_SBOX[b] for b in col] for col in s]
        s = [[a ^ b for a, b in zip(s[c], w[rnd * 4 + c])] for c in range(4)]
        s = [_inv_mix_column(col) for col in s]
    s = [[s[(c - r) % 4][r] for r in range(4)] for c in range(4)]
    s = [[_INV_SBOX[b] for b in col] for col in s]
    s = [[a ^ b for a, b in zip(s[c], w[c])] for c in range(4)]
    out = bytearray(16)
    for c in range(4):
        for r in range(4):
            out[4 * c + r] = s[c][r]
    return bytes(out)

def _pad(b):
    n = 16 - len(b) % 16
    return b + bytes([n]) * n

def _unpad(b):
    if b and 1 <= b[-1] <= 16:
        return b[:-b[-1]]
    return b

def _cbc_encrypt(data, key, iv):
    w = _expand_key(key)
    out = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        blk = bytes(a ^ b for a, b in zip(data[i:i + 16], prev))
        prev = _encrypt_block(blk, w)
        out += prev
    return bytes(out)

def _cbc_decrypt(data, key, iv):
    w = _expand_key(key)
    out = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        out += bytes(a ^ b for a, b in zip(_decrypt_block(blk, w), prev))
        prev = blk
    return bytes(out)

def enc(s):
    return _cbc_encrypt(_pad(s.encode('gbk')), KEY, IV).hex()

def dec(h):
    return _unpad(_cbc_decrypt(bytes.fromhex(h), KEY, IV)).decode('gbk')

assert dec(enc('t')) == 't'
print('[+] crypto OK (built-in pure-python AES)', flush=True)


def log(msg):
    print(time.strftime('%H:%M:%S ') + msg, flush=True)


import http.cookiejar

# 全局 Cookie 管理：像浏览器一样先拿身份，再搜索
_cj = http.cookiejar.CookieJar()
_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_cj))

def http_get(url, ua, timeout=12):
    req = urllib.request.Request(url, headers={'User-Agent': ua, 'Accept': '*/*', 'Accept-Encoding': 'gzip'})
    with _opener.open(req, timeout=timeout) as r:
        data = r.read()
        if r.headers.get('Content-Encoding') == 'gzip':
            try: data = gzip.decompress(data)
            except Exception: pass
        return data.decode('utf-8', errors='replace')

def _warm_cookies():
    """先访问 m.toutiao.com 获取 Cookie，让后续搜索更稳定"""
    try:
        http_get('https://m.toutiao.com/', UA_M)
        cookies = [c.name for c in _cj if c.domain.find('toutiao') >= 0]
        print(f'[+] cookies acquired: {cookies}')
    except Exception as e:
        print(f'[-] cookie warmup fail: {e!r}')

_warm_cookies()


# ── 真视频验证 ──────────────────────────────────────────────
verify_cache = {}   # gid -> bool

ORG_PAT = re.compile('新闻|央视|CTV|CCTV|卫视|日报|晚报|时报|人民|新华|环球|澎湃|梨视频|我们视频|星视频|闪电|青蕉|白镜|新京|南方|界面|财新|央视频|共青团|中新|国际在线|光明|经济日报|法治|检察|最高|法院|公安|融媒|广电|都市频道|民生频道')

_404_streak = [0]   # 连续404计数,用于判断限流


def resolve_play_url(tok):
    """用 playAuthTokenV2 去 VOD 换真实播放地址 + 文件体积。
    返回 (main_url, size_bytes)；拿不到地址返回 (None, None)。
    关键：VOD 宿主是 vod.bytedanceapi.com（不是 volcengineapi.com）。"""
    try:
        outer = json.loads(base64.b64decode(tok + '=' * (-len(tok) % 4)).decode('utf-8', errors='replace'))
        q = outer.get('GetPlayInfoToken') or ''
        if not q:
            return None, None
        body = http_get('https://vod.bytedanceapi.com/?' + q, UA_M)
        j = json.loads(body)
        pl = (j.get('Result', {}).get('Data', {}).get('PlayInfoList')) or []
        mu = ''
        if pl:
            mu = (pl[0].get('MainPlayUrl') or pl[0].get('BackupPlayUrl') or '')
        mu = mu.replace('\\u0026', '&') if mu else ''
        if not mu:
            return None, None
        req = urllib.request.Request(mu, headers={'User-Agent': UA_M}, method='HEAD')
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                cl = r.headers.get('Content-Length')
                return mu, (int(cl) if cl and str(cl).isdigit() else None)
        except Exception:
            return mu, None
    except Exception as e:
        log(f'[resolve] VOD fail: {e!r}')
        return None, None


def is_real_video(gid, is_news=False):
    """验证:404=死链直接拒,连续5个404=可能限流,暂停几秒再试。"""
    try:
        page = http_get(f'https://m.toutiao.com/video/{gid}/?upstream_biz=toutiao_pc', UA_M)
        _404_streak[0] = 0   # 成功访问,重置计数
        m = re.search(r'id="RENDER_DATA"[^>]*>([^<]+)<', page)
        if not m:
            return False
        data = json.loads(urllib.parse.unquote(m.group(1)))
        ai = data.get('articleInfo', {}) if isinstance(data, dict) else {}
        tok = ai.get('playAuthTokenV2') or ''
        dur = ai.get('videoDuration')
        if not tok or dur in (None, 0, '0', ''):
            return False
        pub = str(ai.get('detailSource') or ai.get('source') or '')
        if pub and ORG_PAT.search(pub):
            log(f'[verify] {gid}: reject 新闻机构 ({pub[:20]})')
            return False
        # ── 质量过滤：播放量+点赞+发布时间 ──
        views = ai.get('videoPlayCount') or 0
        digg = ai.get('diggCount') or 0
        cmt = ai.get('commentCount') or 0
        try:
            views = int(views); digg = int(digg); cmt = int(cmt)
        except (ValueError, TypeError):
            views = digg = cmt = 0
        if views < 500:
            log(f'[verify] {gid}: reject 播放量太低 ({views})')
            return False
        if views > 100000:
            log(f'[verify] {gid}: reject 太爆款易被检测 ({views})')
            return False
        inter = digg + cmt
        if inter < 3:
            log(f'[verify] {gid}: reject 零互动 (赞{digg}评{cmt})')
            return False
        # 时长过滤：低于10秒是垃圾；超过 MAX_VIDEO_SECONDS 的文件大、脚本下载超时必废
        try:
            if float(dur) < 10:
                log(f'[verify] {gid}: reject 视频太短 ({dur}s)')
                return False
            if float(dur) > MAX_VIDEO_SECONDS:
                log(f'[verify] {gid}: reject 视频太长 ({dur}s > {MAX_VIDEO_SECONDS}s, 下载必超时)')
                return False
        except (ValueError, TypeError):
            pass
        # ── 真实地址核验：拿不到地址才拒绝；体积只提示（大文件可能踩"没下完就发布"竞态）──
        if VERIFY_PLAY_URL:
            main_url, size_bytes = resolve_play_url(tok)
            if not main_url:
                log(f'[verify] {gid}: reject 无法解析真实播放地址')
                return False
            if size_bytes:
                mb = size_bytes // 1024 // 1024
                warn = ' ⚠大文件,可能踩竞态' if mb > MAX_VIDEO_MB else ''
                log(f'[verify] {gid}: 真实地址OK 体积 {mb}MB{warn}')
        # ── 发布时间过滤：只对【新闻类】生效；其它类型不限时间 ──
        if is_news:
            pub_time = ai.get('publishTime')
            if pub_time:
                try:
                    age_hours = (time.time() - float(pub_time)) / 3600
                    if age_hours < MIN_AGE_HOURS:
                        log(f'[verify] {gid}: reject 发布不足{MIN_AGE_HOURS}h ({int(age_hours)}h,易被删)')
                        return False
                    if age_hours > MAX_AGE_HOURS:
                        log(f'[verify] {gid}: reject 发布太旧 ({int(age_hours)}h > {MAX_AGE_HOURS}h,过期新闻)')
                        return False
                except (ValueError, TypeError):
                    pass
        return True
    except urllib.error.HTTPError as e:
        if e.code == 404:
            _404_streak[0] += 1
            if _404_streak[0] >= 5:
                # 连续5个404:大概率是限流,等30秒让限制解除
                log('[verify] 连续404,等待30秒(可能限流)')
                time.sleep(30)
                _404_streak[0] = 0
            # 单个404:死链,拒绝
            log(f'[verify] {gid}: 404 死链')
            return False
        return False   # 其他HTTP错误也拒绝
    except Exception:
        return False


# ── 候选收割 ────────────────────────────────────────────────
def harvest_keyword(kw):
    found = []
    for attempt in range(2):
        try:
            # pd=video + mobile UA returns REAL video pages (not articles about videos)
            src = http_get('https://so.toutiao.com/search?dvpf=m&keyword='
                           + urllib.parse.quote(kw) + '&source=input&pd=video', UA_M)
            for gid in re.findall(r'"(?:gid|group_id|groupId|video_id)"\s*[:=]\s*"?(7\d{17,19})', src):
                if gid not in found:
                    found.append(gid)
            return found
        except Exception as e:
            log(f'[harvest] "{kw}" attempt{attempt+1} fail: {e!r}')
            time.sleep(3)
    return found

HARVEST_STATE = {'cycle': 0}


def load_device_tag():
    """多台手机防重复：设备标签优先级 = device_tag.txt 手动标签 > MAC 地址自动编号。
    多台设备各自算 slot（0..N-1），同关键词候选按 gid 排序后取第 slot%N 名——
    不同手机自然分到不同视频，无需任何手动设置。"""
    p = os.path.join(BASE, 'device_tag.txt')
    try:
        with open(p, encoding='utf-8') as f:
            t = f.read().strip().upper()
        return t[:1] if t else None
    except Exception:
        pass
    # 自动模式：MAC 地址稳定哈希 → 0..9 的编号（换脚本/重启都不变）
    try:
        import hashlib, socket
        mac = ''
        try:
            # 设备身份证 = Termux uid + 本机 hostname + wifi MAC，稳定且各机不同
            mac = ('uid=%s host=%s' % (__import__('os').getuid(), socket.gethostname()))
        except Exception:
            pass
        try:
            with open('/sys/class/net/wlan0/address') as f:
                mac += ' ' + f.read().strip()
        except Exception:
            pass
        try:
            with open('/sys/class/net/eth0/address') as f:
                mac += ' ' + f.read().strip()
        except Exception:
            pass
        n = int(hashlib.md5(mac.encode('utf-8', 'replace')).hexdigest()[:6], 16)
        return 'AUTO%d' % n
    except Exception:
        return None


def live_pick(skip=None, exclude=None):
    """按需取号（唯一入口）：
    1. 池里有没发过的 → 直接派
    2. 池空 → 随机抽 1 个关键词搜（防重复：抽过的词标记，全部用完后才重抽）
       候选按发布时间降序（新的先验先派）→ 验到第一条能用的即派即停
    3. 这个词全不行 → 换下一个词（本次最多试 3 个词，防止死循环）
    4. 全都不行 → 不派兜底，返回无号信号，App 安静等下个周期"""
    with _LIVE_REAP_LOCK:
        v = next_vid(skip, exclude)
        if v != FALLBACK:
            return v

        import random
        # 防重复抽词：用过没轮完的词优先，全用完才重新开始
        global _kw_cycle
        try:
            _kw_cycle
        except NameError:
            _kw_cycle = []
        if not _kw_cycle:
            _kw_cycle = random.sample(KEYWORDS, len(KEYWORDS))  # 打乱一轮
        kws_tried = []

        for _ in range(3):  # 最多试 3 个词
            if not _kw_cycle:
                _kw_cycle = random.sample(KEYWORDS, len(KEYWORDS))
            kw = _kw_cycle.pop(0)
            kws_tried.append(kw)
            is_news = kw in NEWS_KEYWORDS
            log(f'[live] 池空，搜 [{kw}]')
            cands = []
            for gid in harvest_keyword(kw):
                if gid not in sent_ids and gid not in verify_cache and gid not in failed_ids:
                    cands.append(gid)
            if not cands:
                log(f'[live] [{kw}] 搜到 0 条候选')
                continue
            # 新鲜度：拉每条的发布时间排序，新的先验
            fresh = fetch_publish_time(cands)
            fresh.sort(key=lambda x: -x[1])
            log(f'[live] [{kw}] {len(cands)} 候选，按时间降序验前 6 个')
            for gid, _pt in fresh[:6]:
                if is_real_video(gid, is_news=is_news):
                    log(f'[live] 现场验过 {gid}（来自 {kw}），直接派发')
                    auto_pool.append(gid)
                    save_auto()
                    return gid
                time.sleep(1)
            log(f'[live] [{kw}] 前 6 条都没验过')

        # 3 个词都没货：不派兜底 —— 回复让 App 等待，下个周期再来
        log(f'[live] 3 个词都无可用 ({",".join(kws_tried)})，本轮不派号')
        return None


def fetch_publish_time(gids):
    """拉每条候选的发布时间（秒）。拉不到的排最后。返回 [(gid, ts)]。"""
    out = []
    for gid in gids:
        ts = 0
        try:
            page = http_get(f'https://m.toutiao.com/video/{gid}/?upstream_biz=toutiao_pc', UA_M)
            m = re.search(r'id="RENDER_DATA"[^>]*>([^<]+)<', page)
            if m:
                data = json.loads(urllib.parse.unquote(m.group(1)))
                ai = data.get('articleInfo', {}) if isinstance(data, dict) else {}
                ts = float(ai.get('publishTime') or 0)
        except Exception:
            pass
        out.append((gid, ts))
    return out

# ── 池子管理 ────────────────────────────────────────────────
pinned = []
auto_pool = []
vid_i = 0

def load_pinned():
    global pinned
    try:
        with open(PIN_FILE, encoding='utf-8-sig') as f:
            pinned = [l.strip() for l in f if l.strip().isdigit()]
    except Exception:
        pinned = []

def load_auto():
    global auto_pool
    try:
        with open(POOL_FILE, encoding='utf-8') as f:
            auto_pool = [l.strip() for l in f if l.strip().isdigit()]
    except Exception:
        auto_pool = []
    # 审计放后台，不阻塞启动
    if auto_pool:
        def audit():
            global auto_pool
            old_count = len(auto_pool)
            cleaned = []
            for gid in list(auto_pool):
                try:
                    page = http_get(f'https://m.toutiao.com/video/{gid}/?upstream_biz=toutiao_pc', UA_M)
                    m = re.search(r'id="RENDER_DATA"[^>]*>([^<]+)<', page)
                    if not m:
                        cleaned.append(gid)
                        continue
                    data = json.loads(urllib.parse.unquote(m.group(1)))
                    ai = data.get('articleInfo', {}) if isinstance(data, dict) else {}
                    pub = str(ai.get('detailSource') or ai.get('source') or '')
                    if pub and ORG_PAT.search(pub):
                        log(f'[audit] {gid}: reject ({pub[:20]})')
                    else:
                        cleaned.append(gid)
                except Exception:
                    cleaned.append(gid)
            auto_pool = cleaned
            if len(auto_pool) < old_count:
                log(f'[audit] cleaned: {old_count} -> {len(auto_pool)}')
                save_auto()
        threading.Thread(target=audit, daemon=True).start()

def save_auto():
    try:
        with open(POOL_FILE, 'w', encoding='utf-8') as f:
            f.write('\n'.join(auto_pool))
    except Exception:
        pass

def next_vid(skip=None, exclude=None):
    global vid_i
    allv = pinned + [x for x in auto_pool if x not in pinned]
    # 永不重发：跳过已派发过的
    fresh = [x for x in allv if x not in sent_ids]
    if exclude:
        fresh = [x for x in fresh if x not in exclude]
    if not fresh:
        # 池子全发过了：如果 pinned 也发过了就用兜底（避免死锁）
        return FALLBACK
    for _ in range(len(fresh)):
        v = fresh[vid_i % len(fresh)]
        vid_i += 1
        if v != skip:
            return v
    return fresh[0]


_LIVE_REAP_LOCK = threading.Lock()


# ── WS 服务端（协议不变） ───────────────────────────────────
clients = set()

def load_sent():
    """已派发过的视频ID集合（含发布成功+失败）"""
    try:
        with open(SENT_FILE, encoding='utf-8') as f:
            return set(l.strip() for l in f if l.strip())
    except Exception:
        return set()

def add_sent(gid):
    """记录已派发"""
    try:
        with open(SENT_FILE, 'a', encoding='utf-8') as f:
            f.write(gid + '\n')
    except Exception:
        pass

sent_ids = load_sent()  # 启动时加载历史派发记录
failed_ids = set()     # 脚本处理失败的黑名单（本次会话）

async def push_loop():
    """只推心跳（到期时间）；视频 ID 改为按需派发：脚本请求一个才发一个。"""
    while True:
        await asyncio.sleep(3)
        if not clients:
            continue
        dead = set()
        msg = enc('卡密到期时间|1799999999999')
        for ws in list(clients):
            try:
                await ws.send(msg)
            except Exception:
                dead.add(ws)
        clients.difference_update(dead)

async def handle(ws):
    addr = ws.remote_address
    log(f'[+] connected: {addr}')
    clients.add(ws)
    last_sent = None
    try:
        async for raw in ws:
            try:
                pt = dec(raw)
                log(f'[recv] {pt[:80]}')
            except Exception:
                continue
            try:
                if '处理失败' in pt or '采集失败' in pt or '采集创作失败' in pt:
                    if last_sent:
                        failed_ids.add(last_sent)
                        log(f'[feedback] {last_sent} 处理失败，不再派发 (共{len(failed_ids)}条黑名单)')
                if '取文件号' in pt:
                    vid = live_pick(skip=last_sent, exclude=failed_ids)
                    if vid is None:
                        # 搜空不派兜底：回一个空号让 App 本轮跳过、安静等下个周期
                        await ws.send(enc('取文件号|0'))
                        log('[send] 本轮无可用号（不派兜底），App 等待下周期')
                        continue
                    last_sent = vid
                    add_sent(vid)  # 持久化记录
                    sent_ids.add(vid)
                    # 发完即出队：池子只存"待发"，用过的立刻清掉
                    if vid in auto_pool:
                        try: auto_pool.remove(vid)
                        except ValueError: pass
                        save_auto()
                    await ws.send(enc(f'取文件号|{vid}'))
                    log(f'[send] 取文件号|{vid} (已发过{len(sent_ids)}个)')
                elif '文件号|' in pt and '****' in pt:
                    m = re.search(r'\|(\d{15,22})\*\*\*\*', pt)
                    if m:
                        log(f'[done] 脚本处理完: {m.group(1)}')
            except Exception as e:
                log(f'[handle-err] {e!r}')
    except Exception as e:
        log(f'[-] {addr}: {e}')
    finally:
        clients.discard(ws)
        log(f'[-] disconnected: {addr}')

# ── 自更新：后台定时从 UPDATE_URL 拉取新版本，替换自己并重启 ──
def _file_sha(path):
    try:
        with open(path, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()
    except Exception:
        return ''


def update_loop():
    if not UPDATE_URL:
        return
    fail = 0
    while True:
        time.sleep(UPDATE_INTERVAL if fail == 0 else 60)
        try:
            remote = http_get(UPDATE_URL, UA_M, timeout=30).replace('\r\n', '\n')
            if 'websockets' not in remote or 'def ' not in remote:
                fail += 1
                if fail == 1 or fail % 10 == 0:
                    log(f'[update] 拉到的内容不像脚本本体，跳过 (len={len(remote)})')
                continue
            if hashlib.sha256(remote.encode('utf-8', 'replace')).hexdigest() == _file_sha(__file__):
                fail = 0
                continue
            tmp = __file__ + '.new'
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(remote)
            os.replace(tmp, __file__)
            if CLEAR_POOL_ON_UPDATE:
                for _p in (POOL_FILE, SENT_FILE):
                    try:
                        if os.path.exists(_p):
                            os.remove(_p)
                            log(f'[update] 已清空素材池 {os.path.basename(_p)}')
                    except Exception:
                        pass
            log('[update] 检测到新版本，已替换自身并清空素材池，3 秒后重启重新收割 ……')
            try:
                with open(UPDATE_MARK, 'w') as f:
                    f.write('1')
            except Exception:
                pass
            time.sleep(3)
            os.execv(sys.executable, [sys.executable] + sys.argv)
        except Exception as e:
            fail += 1
            if fail == 1 or fail % 10 == 0:
                log(f'[update] 检查失败: {e!r}')


def control_enabled():
    """读 GitHub 上的 control.txt。「0」/off/stop = 停用；其它或网络失败 = 正常。"""
    if not CONTROL_URL:
        return True
    try:
        v = http_get(CONTROL_URL, UA_M, timeout=15).strip()
        return not (v == '0' or v.lower() in ('off', 'false', 'stop', 'disable', 'disabled', 'no'))
    except Exception:
        return True   # 网络失败时放行，避免误杀（开关下次检查会再读）


def control_loop():
    """后台定时检查开关，被关了就立即停止服务。"""
    if not CONTROL_URL:
        return
    while True:
        time.sleep(CONTROL_INTERVAL)
        if not control_enabled():
            log('[control] 远程开关已关闭 → 停止服务')
            time.sleep(2)
            os._exit(0)


def report_update_ok():
    """更新成功后回报电脑（电脑端 更新服务器.py 会打印成功提示）。"""
    try:
        if not UPDATE_URL:
            return
        m = re.match(r'(https?://[^/]+)', UPDATE_URL)
        if not m:
            return
        http_get(m.group(1) + '/update_ok', UA_M, timeout=5)
    except Exception:
        pass


async def main():
    if not control_enabled():
        print('[control] 远程开关已关闭 → 软件已停用。恢复方法：GitHub 上把 control.txt 改成 1')
        time.sleep(5)
        return   # 直接退出，不启动服务器（重启 f 也照样停用）
    # ── 启动即清空：素材池+已发记录全新开始（池子只做当轮缓冲，不存隔夜货）──
    for _p in (POOL_FILE, SENT_FILE):
        try:
            if os.path.exists(_p):
                os.remove(_p)
                print(f'[startup] 清空 {os.path.basename(_p)}（全新开始）')
        except Exception:
            pass
    global auto_pool, sent_ids
    auto_pool = []
    sent_ids = set()
    load_pinned()
    log(f'[startup] 池已清空，全新按需取号模式')
    threading.Thread(target=update_loop, daemon=True).start()
    threading.Thread(target=control_loop, daemon=True).start()
    if os.path.exists(UPDATE_MARK):
        try:
            os.remove(UPDATE_MARK)
            threading.Thread(target=report_update_ok, daemon=True).start()
            log('[update] 本次为自动更新后的重启，已回报电脑')
        except Exception:
            pass
    import websockets
    log('[*] v7.1 pure-phone on 0.0.0.0:32662')
    asyncio.get_event_loop().create_task(push_loop())
    async with websockets.serve(handle, '0.0.0.0', 32662,
                                 ping_interval=None, ping_timeout=None,
                                 close_timeout=None, max_size=10*1024*1024):
        await asyncio.Future()

if __name__ == '__main__':
    asyncio.run(main())
