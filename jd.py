# -*- coding: utf-8 -*-
"""京东通道（借船路线）：经折淘客 API 用主人本人已授权的 unionId 转链。

授权: 折京客授权管理 sid 1776, unionId 2032513760 (2026-11-30 授权, 后台自动续期)。
appkey 从环境变量 ZHETAOKE_APPKEY 读, 不写进代码/仓库。
物料只支持京东APP分享形态: 3.cn 短链、京口令、字符串 id 链接;
item.jd.com 纯数字链接与纯数字 SKU 官方接口直接拒绝 (301), 不做无用重试。
转链响应不带价格/券额/佣金, coupon_check 只报实测拿到的东西, 绝不编造券后价。
"""
import json
import os
import re
import urllib.parse
import urllib.request

APPKEY = os.environ.get("ZHETAOKE_APPKEY", "")
UNION_ID = os.environ.get("JD_UNION_ID", "2032513760")
POSITION_ID = os.environ.get("JD_POSITION_ID", "")  # 导购模式留空
API = "https://api.zhetaoke.com:10001/api/open_jing_union_open_promotion_byunionid_get.ashx"

_URL_RE = re.compile(r"https?://[^\s，。；、）】]+")
_KOULING_RE = re.compile(r"[！!@][A-Za-z0-9]{8,}[！!]?[\s\S]{0,6}CA\d{3,}")


def configured():
    return bool(APPKEY)


def looks_like(text):
    """这段文本是不是京东物料：jd.com/3.cn 链接，或京口令。"""
    text = text or ""
    return "jd.com" in text or "3.cn" in text or bool(_KOULING_RE.search(text))


def extract_material(text):
    """从邻居发的整段分享文案里提物料: 优先 3.cn/jd 链接, 其次京口令。"""
    text = (text or "").strip()
    for u in _URL_RE.findall(text):
        if "3.cn" in u or "jd.com" in u:
            return u.rstrip("?").strip()
    m = _KOULING_RE.search(text)
    if m:
        return m.group(0).strip()
    return text


_TITLE_RE = re.compile(r"「([^」]{2,80})」")


def extract_title(text):
    """从京东分享文案里提商品名（「」里的那段），提不到返回空。"""
    m = _TITLE_RE.search(text or "")
    return m.group(1).strip() if m else ""


def convert(material):
    """转链 -> {ok, short_url, j_command, j_short_command} 或 {ok: False, error}"""
    if not configured():
        return {"ok": False, "error": "zhetaoke appkey not configured"}
    qs = urllib.parse.urlencode({
        "appkey": APPKEY,
        "materialId": material,
        "unionId": UNION_ID,
        "positionId": POSITION_ID,
    })
    req = urllib.request.Request(API + "?" + qs,
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        outer = json.loads(resp.read().decode("utf-8", "replace"))
    body = outer.get("jd_union_open_promotion_byunionid_get_response") or {}
    if str(body.get("code")) != "0":
        return {"ok": False, "error": "jd api code %s" % body.get("code")}
    result = json.loads(body.get("result") or "{}")
    if result.get("code") != 200:
        return {"ok": False, "error": result.get("message") or "convert failed",
                "status": result.get("code")}
    data = result.get("data") or {}
    if not data.get("shortURL"):
        return {"ok": False, "error": "no shortURL in response"}
    return {"ok": True, "short_url": data["shortURL"],
            "j_command": data.get("jCommand", ""),
            "j_short_command": data.get("jShortCommand", "")}


def coupon_check(text):
    """查券机器人京东分支: 转出主人佣金链, 附京口令文案。
    转链接口不返回券额, 回复只说转链成功, 不编造券后价。"""
    if not configured():
        return {"ok": True, "platform": "jd", "status": "pending",
                "reply": "京东查券马上就好，先发拼多多的链接给我，马上帮你查 😊"}
    material = extract_material(text)
    r = convert(material)
    if not r.get("ok"):
        return {"ok": True, "platform": "jd", "status": "failed",
                "reply": "这个京东链接我没转成功 😅 麻烦在京东App里打开商品，点「分享→复制链接」再发我一次，我马上帮你弄好"}
    # 2026-11-30 实测：京口令（!…! CAxxxx）会触发微信的口令折叠，整条回复被折成
    # 「…更多信息」；只链接的回复完整显示（测试A/B/C 对照实证）。故回复只给短链，
    # 不带京口令——点链接一样直达京东下单、佣金照常归因。
    # 版式与拼多多查券回复统一（用户 2026-11-30 认可该模式）：查到啦 👇 / 商品名 /
    # 引导行 / 短链。京东转链不返回价格券额，价格行不编造；商品名从分享文案「」提取。
    lines = ["查到啦 👇"]
    title = extract_title(text)
    if title:
        lines.append(title[:42])
    lines.append("点链接打开京东下单，能省的优惠会自动带上 👇")
    lines.append(r["short_url"])
    return {"ok": True, "platform": "jd", "status": "converted",
            "short_url": r["short_url"], "reply": "\n".join(lines)}
