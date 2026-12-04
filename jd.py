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
PID_FULL = os.environ.get("JD_PID", "2032513760_4110696508_3111192656")
API = "https://api.zhetaoke.com:10001/api/open_jing_union_open_promotion_byunionid_get.ashx"
API_BASE = "https://api.zhetaoke.com:10001/api"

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


# ---------- 京东自动选品（2026-11-30 晚建：折淘客透传京东联盟官方商品库） ----------
# 数据源：open_jing_union_open_goods_query（关键词查询，须带 unionId）+
# open_jing_union_open_goods_jingfen_query（京粉精选频道 25 超市 / 27 家具日用）。
# 两者都只用折淘客 appkey（已授权 unionId），不需要京东 appSecret。
# 选品门槛/打分与拼多多 _pick_eval 同一套（品类表、品牌梯队、价格带、佣金门槛），
# 复用 pdd 模块的分类/规格/防重，保证双平台标准一致。


def _ztk_get(endpoint, params):
    qs = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    req = urllib.request.Request(API_BASE + "/" + endpoint + "?" + qs,
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _unwrap_goods(outer, resp_key):
    """折淘客透传响应：outer[resp_key].result 是 JSON 字符串，里面 {code:200, data:[...]}。"""
    body = outer.get(resp_key) or {}
    if str(body.get("code")) != "0":
        return []
    try:
        result = json.loads(body.get("result") or "{}")
    except Exception:
        return []
    if result.get("code") != 200:
        return []
    data = result.get("data") or []
    return data if isinstance(data, list) else []


def goods_query(keyword, page=1, page_size=20):
    if not configured():
        return []
    outer = _ztk_get("open_jing_union_open_goods_query.ashx", {
        "appkey": APPKEY, "keyword": keyword, "unionId": UNION_ID,
        "pricefrom": "5", "priceto": "200", "commissionShareStart": "5",
        "sortName": "inOrderCount30Days", "pageIndex": str(page),
        "pageSize": str(page_size)})
    return _unwrap_goods(outer, "jd_union_open_goods_query_response")


def jingfen_query(elite_id, page=1, page_size=20):
    if not configured():
        return []
    outer = _ztk_get("open_jing_union_open_goods_jingfen_query.ashx", {
        "appkey": APPKEY, "eliteId": str(elite_id), "pid": PID_FULL,
        "sortName": "inOrderCount30DaysSku", "sort": "desc",
        "pageIndex": str(page), "pageSize": str(page_size)})
    return _unwrap_goods(outer, "jd_union_open_goods_jingfen_query_response")


def _jd_eval(g):
    import pdd  # 复用同一套选品标准，避免双平台规则漂移
    title = g.get("skuName") or ""
    cat = pdd._pick_classify(title)
    if not cat:
        return None
    brand = (g.get("brandName") or "").strip()
    if not brand or brand in ("无品牌", "无注册商标", "其他", "其它"):
        return None
    shop = g.get("shopInfo") or {}
    if shop.get("commentFactorScoreRankGrade") == "低":
        return None
    pi = g.get("priceInfo") or {}
    price = float(pi.get("price") or 0)
    if price <= 0:
        return None
    # 券：优先官方券后价字段，其次最优券（满额可用才算）
    coupon = 0.0
    final = price
    best = None
    for c in ((g.get("couponInfo") or {}).get("couponList") or []):
        if str(c.get("isBest")) == "1":
            best = c
            break
    lcp = float(pi.get("lowestCouponPrice") or 0)
    if best and float(best.get("discount") or 0) > 0 and price >= float(best.get("quota") or 0):
        coupon = float(best["discount"])
        final = price - coupon
    elif 0 < lcp < price:
        final = lcp
        coupon = round(price - lcp, 2)
    if final < 5 or final > 200:
        return None
    orders = int(g.get("inOrderCount30Days") or 0)
    comments = int(g.get("comments") or 0)
    if orders < 10 and comments < 100:
        return None  # 无销量无评价，口碑未验证
    ci = g.get("commissionInfo") or {}
    rate = float(ci.get("commissionShare") or 0) / 100.0
    commission = round(final * rate, 2)
    if rate < 0.08 and commission < 0.5:
        return None
    premium = final > 100
    if premium:
        # 高客单通道（100–200）与拼多多同规（2026-11-30 19:14 用户定：200 内可、80/100 内为主）
        if not (coupon >= 15 or (final > 0 and coupon / final >= 0.12) or final <= price * 0.7):
            return None
        if orders < 500:
            return None
        if rate < 0.05:
            return None
    s = 50.0
    if premium:
        s += min(coupon / final * 100, 18) if final > 0 else 0
    elif 9.9 <= final <= 49.9:
        s += 12
    elif final <= 100:
        s += 6
    if any(k in title for k in ("整箱", "囤货", "大桶", "24斤", "20斤", "10kg", "10斤装")):
        s -= 10
    s += min(rate * 120, 30)
    s += min(commission * 4, 20)
    if brand in pdd.PICK_TIER1:
        s += 15
    gcs = float(g.get("goodCommentsShare") or 0)
    if gcs >= 99:
        s += 8
    elif gcs >= 95:
        s += 4
    if orders >= 10000:
        s += 10
    elif orders >= 1000:
        s += 6
    elif orders < 50:
        s -= 20
    elif orders < 100:
        s -= 8
    if coupon >= 10:
        s += 10
    elif coupon >= 3:
        s += 6
    imgs = ((g.get("imageInfo") or {}).get("imageList") or [])
    image_url = ""
    if imgs and isinstance(imgs[0], dict):
        image_url = imgs[0].get("url") or ""
    return {"score": round(s, 1), "category": cat, "brand": brand, "title": title,
            "price": round(price, 2), "coupon": round(coupon, 2), "final": round(final, 2),
            "rate_pct": round(rate * 100, 1), "commission": commission,
            "sales": orders, "sku_id": str(g.get("skuId") or g.get("spuid") or ""),
            "item_id": g.get("itemId") or "",
            "material_url": g.get("materialUrl") or "",
            "premium": premium, "image_url": image_url}


def picks(limit=10):
    import pdd
    import time
    pool = {}
    # 查询之间留间隔、空了重试一次（防透传接口偶发空返）。
    # 教训（2026-11-30）：goods_query 返回的商品标识字段是 spuid 不是 skuId，
    # 第一版按 skuId 建池导致 candidates 恒 0，数据其实一直是通的。
    for kws in pdd.PICK_CATEGORIES.values():
        for kw in kws:
            try:
                gs = goods_query(kw, 1, 20)
                if not gs:
                    time.sleep(3)
                    gs = goods_query(kw, 1, 20)
                for g in gs:
                    sid = g.get("skuId") or g.get("spuid")
                    if sid:
                        pool[str(sid)] = g
            except Exception:
                continue
            time.sleep(1.2)
    for elite in (25, 27):
        try:
            for g in jingfen_query(elite, 1, 20):
                sid = g.get("skuId") or g.get("spuid")
                if sid:
                    pool[str(sid)] = g
        except Exception:
            continue
        time.sleep(1.2)
    try:
        seen = set(pdd._signs_load().keys())
    except Exception:
        seen = set()
    scored = []
    for g in pool.values():
        ev = _jd_eval(g)
        if ev and ("jd-" + ev["sku_id"]) not in seen:
            scored.append(ev)
    scored.sort(key=lambda x: -x["score"])
    return {"candidates": len(pool), "passed": len(scored), "picks": scored[:limit]}


def make_copy(p, short_url):
    import pdd
    title = (p.get("title") or "")[:42]
    lines = [title]
    spec = pdd.extract_spec(p.get("title") or "")
    if spec:
        lines.append("规格：" + spec)
    if p.get("coupon", 0) >= 3:
        lines.append("京东价 ¥%.2f，券后 ¥%.2f，京东发货。" % (p["price"], p["final"]))
    else:
        lines.append("京东价 ¥%.2f，京东发货，家里正缺的可以下手。" % p["final"])
    unit = pdd.unit_price_line(p.get("title") or "", p.get("final") or 0)
    if unit:
        lines.append(unit)
    lines.append("点链接打开京东下单 👇")
    lines.append(short_url)
    lines.append(pdd.FOOTER)
    return "\n".join(lines)


def publish(limit=3):
    """京东选品 → 价格带配比挑（与拼多多共享当日累计）→ 转链 → 文案 → 队列条目。"""
    import pdd
    r = picks(max(limit * 6, 30))
    pool = r.get("picks") or []
    chosen = pdd._mix_plan(pool, limit)
    chosen_ids = {id(c) for c in chosen}
    order = chosen + [c for c in pool if id(c) not in chosen_ids and c["final"] <= 100]
    entries = []
    used = []
    for p in order:
        if len(entries) >= limit:
            break
        if not p.get("image_url"):
            continue  # 无图不发（2026-11-30 19:41 用户截图：手挑两件无图裸发，定为硬规矩）
        material = p.get("material_url") or ""
        if material and not material.startswith("http"):
            material = "https://" + material
        if not material and p.get("item_id"):
            material = "https://jingfen.jd.com/detail/%s.html" % p["item_id"]
        if not material:
            continue
        cv = convert(material)
        if not cv.get("ok"):
            continue
        short = cv["short_url"]
        entries.append({"key": "jd-" + p["sku_id"][:16], "title": p["title"],
                        "category": p["category"], "score": p["score"], "promo_url": short,
                        "convert_status": "jd-live", "needs_price_check": False,
                        "copy": make_copy(p, short), "image_url": p.get("image_url", "")})
        used.append("jd-" + p["sku_id"])
        pdd._mix_record(p["final"])
    if used:
        import pdd
        from datetime import datetime, timedelta, timezone
        pdd.signs_record(used, datetime.now(timezone(timedelta(hours=8))).date().isoformat())
    return {"ok": True, "published": len(entries), "entries": entries}


def image_for_title(title):
    """按标题找同款主图（手挑商品补图用）。注意：京东联盟 API 自 2024-12-03 起
    不再支持用京东 SKUID 入参查询（skuIds 返回 code 411），只能按关键词找同款。"""
    import pdd
    kw = pdd._deal_keyword(title or "")
    if not kw:
        return ""
    try:
        cands = goods_query(kw, 1, 20)
    except Exception:
        return ""
    best_url, best_sim = "", 0.3
    for g in cands:
        sim = pdd._title_sim(title, g.get("skuName") or "")
        if sim > best_sim:
            imgs = ((g.get("imageInfo") or {}).get("imageList") or [])
            if imgs:
                best_url, best_sim = imgs[0].get("url") or "", sim
    return best_url


# ---------- 京东订单统计（2026-11-30 晚建：每日战报用） ----------
# 接口：折淘客透传 jd.union.open.order.row.query（订单行查询，不在权限组里），
# 端点 open_jing_union_openz_order_row_query.ashx（折淘客文档里就是 openz，别"纠正"）。
# 需要主人自己的京东应用 appKey+appSecret（环境变量 JD_APP_KEY/JD_APP_SECRET）。
# 单次查询窗口 ≤1 小时，按下单时间(type=1)逐小时拉全天。
# validCode 16=已付款、17=已完成计为有效单；其余只计数、不计金额。

JD_APP_KEY = os.environ.get("JD_APP_KEY", "")
JD_APP_SECRET = os.environ.get("JD_APP_SECRET", "")
ORDERS_API = "open_jing_union_openz_order_row_query.ashx"


def _orders_window(start, end, page=1):
    # 实测（2026-11-30 21:03）：这个透传端点不直接返回订单，而是返回一个已签名的
    # 京东 routerjson URL（{status:200, content:"https://api.jd.com/routerjson?...&sign=..."}），
    # 须再 GET 一次该 URL 才拿到数据（文档所谓"使用自己的京东应用流量"即此）。
    # JD 响应键名是 jd_union_open_order_row_query_responce（官方拼写少个 s，别改），
    # 其 queryResult 是 JSON 字符串，无订单时只有 {code:200,message:success} 无 data。
    outer = _ztk_get(ORDERS_API, {
        "appkey": APPKEY, "jd_app_key": JD_APP_KEY, "jd_app_secret": JD_APP_SECRET,
        "pageIndex": str(page), "pageSize": "500", "type": "1",
        "startTime": start, "endTime": end})
    url = outer.get("content") or ""
    if isinstance(url, str) and url.startswith("http"):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8", "replace"))
        node = body.get("jd_union_open_order_row_query_responce") or {}
        if str(node.get("code")) != "0":
            raise RuntimeError("jd router code %s" % node.get("code"))
        qr = node.get("queryResult")
    else:
        node = outer.get("jd_union_open_order_row_query_response") or {}
        qr = node.get("queryResult")
    if isinstance(qr, str):
        try:
            qr = json.loads(qr or "{}")
        except Exception:
            qr = {}
    qr = qr or {}
    if str(qr.get("code")) != "200":
        raise RuntimeError("orders code %s %s" % (qr.get("code"), qr.get("message")))
    data = qr.get("data") or []
    if isinstance(data, dict):
        data = [data]
    return data, str(qr.get("hasMore")).lower() == "true"


def orders_for_day(day_str):
    """day_str: YYYY-MM-DD（北京时间）。返回当日京东订单汇总。"""
    if not JD_APP_KEY or not JD_APP_SECRET:
        return {"ok": False, "error": "JD_APP_KEY/JD_APP_SECRET 未配置"}
    if not configured():
        return {"ok": False, "error": "zhetaoke appkey not configured"}
    from datetime import datetime, timedelta
    day = datetime.fromisoformat(day_str)
    rows = []
    for h in range(24):
        s = day + timedelta(hours=h)
        e = s + timedelta(minutes=59, seconds=59)
        page = 1
        while True:
            # 折淘客/JD 链路偶发连接重置与 TLS 握手超时（已知毛病），单窗失败重试一次
            try:
                data, more = _orders_window(s.strftime("%Y-%m-%d %H:%M:%S"),
                                            e.strftime("%Y-%m-%d %H:%M:%S"), page)
            except Exception:
                data, more = _orders_window(s.strftime("%Y-%m-%d %H:%M:%S"),
                                            e.strftime("%Y-%m-%d %H:%M:%S"), page)
            rows.extend(data)
            if not more or page >= 10:
                break
            page += 1
    valid = [r for r in rows if str(r.get("validCode")) in ("16", "17")]
    order_ids = {r.get("orderId") for r in valid if r.get("orderId")}
    gmv = round(sum(float(r.get("estimateCosPrice") or 0) for r in valid), 2)
    fee = round(sum(float(r.get("estimateFee") or 0) for r in valid), 2)
    by_sku = {}
    for r in valid:
        name = (r.get("skuName") or "")[:24]
        if name:
            by_sku[name] = by_sku.get(name, 0) + 1
    top = sorted(by_sku.items(), key=lambda kv: -kv[1])[:5]
    return {"ok": True, "rows": len(rows), "orders": len(order_ids), "gmv": gmv,
            "fee_est": fee, "aov": round(gmv / len(order_ids), 2) if order_ids else 0,
            "top": [{"name": k, "orders": v} for k, v in top]}


def merge_deals_jd(items, queued_keys, sent_today, queued_total, max_new=3):
    """羊毛合并·京东版（2026-11-30 19:14 用户要求）：折扣扫描命中 → 京东同款 →
    转链进群队列。与 pdd.merge_deals 同一套同款判定（同品牌+核心品类词必中+
    男女/儿童守卫+相似度下限+规格优先），数据源换成京东商品查询。
    queued_keys 传队列里已有的完整 entry key 集合。返回 (new_entries, report)。"""
    import pdd
    import time
    from datetime import datetime, timedelta, timezone
    _cn = timezone(timedelta(hours=8))
    today = datetime.now(_cn).date()
    signs = pdd._signs_load()
    recent = set()
    for s, dstr in signs.items():
        try:
            if datetime.fromisoformat(dstr).date() >= today - timedelta(days=3):
                recent.add(s)
        except Exception:
            recent.add(s)
    report = {"considered": 0, "matched": 0, "queued": [], "skipped": []}
    new_entries = []
    new_signs = []
    for it in items or []:
        if len(new_entries) >= max_new:
            break
        title = (it.get("title") or "").strip()
        if not title:
            continue
        report["considered"] += 1
        deal_cat = pdd._pick_classify(title)
        if not deal_cat:
            report["skipped"].append(title[:20] + "：非小区品类")
            continue
        if deal_cat == "生鲜":
            # 2026-11-30 19:24 用户提醒：什么值得买等平台监控的是全国羊毛，
            # 京东生鲜区域供货不稳、兰州常无货——生鲜不走京东合并通道。
            report["skipped"].append(title[:20] + "：生鲜不走京东合并（兰州供货不稳）")
            continue
        deal_brand = next((b for b in pdd.PICK_TIER1 if b in title), "")
        kw = pdd._deal_keyword(title)
        core_kw = ""
        for _kws in pdd.PICK_CATEGORIES.values():
            for _k in _kws:
                if _k in title:
                    core_kw = _k
                    break
            if core_kw:
                break
        deal_male = ("男士" in title) or ("男款" in title)
        deal_female = ("女士" in title) or ("女款" in title) or ("女性" in title)
        deal_kid = any(k in title for k in ("儿童", "婴儿", "宝宝", "婴幼儿"))
        deal_spec = set(pdd.extract_spec(title).split(" · ")) if pdd.extract_spec(title) else set()
        try:
            cands = goods_query(kw, 1, 20)
        except Exception as ex:
            report["skipped"].append(title[:20] + "：京东搜索失败 " + str(ex)[:40])
            continue
        time.sleep(0.6)
        best, best_rank = None, None
        for g in cands:
            ev = _jd_eval(g)
            if not ev:
                continue
            if ev["category"] == "生鲜" or ev["sales"] < 100:
                continue  # 同上：区域品/低销量品无法证明兰州有货，不进群
            if not ev["image_url"]:
                continue  # 无图不发（同 publish）
            gname = g.get("skuName") or ""
            if deal_brand and deal_brand not in gname and deal_brand != ev["brand"]:
                continue
            if core_kw and core_kw not in gname:
                continue
            c_male = ("男士" in gname) or ("男款" in gname)
            c_kid = any(k in gname for k in ("儿童", "婴儿", "宝宝", "婴幼儿"))
            if deal_male and not c_male:
                continue
            if deal_female and c_male:
                continue
            if deal_kid != c_kid:
                continue
            sim = pdd._title_sim(title, gname)
            if sim < 0.15:
                continue
            c_spec = set(pdd.extract_spec(gname).split(" · ")) if pdd.extract_spec(gname) else set()
            spec_hit = 1 if (deal_spec and c_spec and deal_spec & c_spec) else 0
            rank = (spec_hit, sim, ev["score"])
            if best_rank is None or rank > best_rank:
                best, best_rank = ev, rank
        if not best:
            report["skipped"].append(title[:20] + "：京东无合格同款")
            continue
        sku = best["sku_id"]
        if ("jd-" + sku) in recent or ("jd-" + sku[:16]) in queued_keys or ("dealjd-" + sku[:16]) in queued_keys:
            report["skipped"].append(title[:20] + "：京东同款已发过")
            continue
        if sent_today + queued_total + len(new_entries) >= 30:
            report["skipped"].append(title[:20] + "：今日总量已满")
            break
        material = best.get("material_url") or ""
        if material and not material.startswith("http"):
            material = "https://" + material
        if not material and best.get("item_id"):
            material = "https://jingfen.jd.com/detail/%s.html" % best["item_id"]
        if not material:
            report["skipped"].append(title[:20] + "：京东无物料")
            continue
        cv = convert(material)
        if not cv.get("ok"):
            report["skipped"].append(title[:20] + "：京东转链失败")
            continue
        short = cv["short_url"]
        new_entries.append({"key": "dealjd-" + sku[:16], "title": best["title"],
                            "category": best["category"], "score": best["score"],
                            "promo_url": short, "convert_status": "jd-live",
                            "needs_price_check": False, "source": "deal-merge-jd",
                            "deal_url": it.get("url", ""), "deal_title": title,
                            "copy": make_copy(best, short),
                            "image_url": best.get("image_url", "")})
        queued_keys.add("dealjd-" + sku[:16])
        new_signs.append("jd-" + sku)
        report["matched"] += 1
        report["queued"].append(best["title"][:24])
    if new_signs:
        pdd.signs_record(new_signs, today.isoformat())
    return new_entries, report
