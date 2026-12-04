#!/usr/bin/env python3
"""多多进宝 API 客户端（NAS 容器内运行，Secret 只从环境变量读，不落盘不回显）
网关 https://gw-api.pinduoduo.com/api/router，签名 MD5(secret + 排序键值拼接 + secret) 大写。
"""
import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request

GW = "https://gw-api.pinduoduo.com/api/router"
CLIENT_ID = os.environ.get("PDD_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("PDD_CLIENT_SECRET", "")
PID = os.environ.get("PDD_PID", "")
CUSTOM = json.dumps({"uid": "xiaoqu01"}, ensure_ascii=False)


def call(method, biz):
    if not CLIENT_ID or not CLIENT_SECRET:
        return {"error": "PDD_CLIENT_ID / PDD_CLIENT_SECRET 未配置"}
    params = {
        "type": method,
        "client_id": CLIENT_ID,
        "timestamp": str(int(time.time())),
        "data_type": "JSON",
    }
    params.update(biz)
    keys = sorted(params)
    raw = CLIENT_SECRET + "".join(k + str(params[k]) for k in keys) + CLIENT_SECRET
    params["sign"] = hashlib.md5(raw.encode("utf-8")).hexdigest().upper()
    data = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(GW, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as ex:
        return {"error": "http: " + str(ex)}


def unwrap(resp):
    """成功返回 *_response 内容；失败返回 {error_code, error_msg, sub_msg}"""
    if "error_response" in resp:
        e = resp["error_response"]
        return {"ok": False, "error_code": e.get("error_code"), "error_msg": e.get("error_msg"),
                "sub_code": e.get("sub_code"), "sub_msg": e.get("sub_msg")}
    for k, v in resp.items():
        if k.endswith("_response"):
            return {"ok": True, "data": v}
    return {"ok": False, "error_msg": "unexpected response", "raw": resp}


def pid_query(page=1, page_size=10):
    """查本应用名下的推广位（网页后台建的 PID 未必归属到应用）"""
    return unwrap(call("pdd.ddk.goods.pid.query",
                       {"page": str(page), "page_size": str(page_size)}))


def pid_generate(number=1, name="小区群主位"):
    """用应用身份新建推广位（归属本 client 的 PID 可能自动完成备案关联）"""
    return unwrap(call("pdd.ddk.goods.pid.generate",
                       {"number": str(number), "p_id_name_list": json.dumps([name]),
                        "media_id": "11428737438"}))


def auth_link(goods_sign):
    """未授权时用 generate_authority_url=true 生成授权链接（推手点开确认即完成授权备案）"""
    return unwrap(call("pdd.ddk.goods.promotion.url.generate",
                       {"p_id": PID, "goods_sign_list": json.dumps([goods_sign]),
                        "custom_parameters": CUSTOM, "generate_short_url": "true",
                        "generate_we_app": "false", "generate_authority_url": "true"}))


def rp_auth_link():
    """生成授权备案链接（QA218 官方流程第 2 步）：推手打开链接登录确认授权后，备案即完成"""
    return unwrap(call("pdd.ddk.oauth.rp.prom.url.generate",
                       {"p_id_list": json.dumps([PID]), "custom_parameters": CUSTOM,
                        "generate_short_url": "true", "generate_schema_url": "false",
                        "generate_we_app": "false"}))


def media_bind(media_id):
    """把主 PID 批量绑定到已备案的媒体 ID"""
    return unwrap(call("pdd.ddk.pid.mediaid.bind",
                       {"media_id": str(int(media_id)), "pid_list": json.dumps([PID])}))


def authority():
    """查主 PID 的备案/授权状态"""
    return unwrap(call("pdd.ddk.member.authority.query",
                       {"pid": PID, "pid_list": json.dumps([PID]), "custom_parameters": CUSTOM}))


def search(keyword, page=1, page_size=10):
    page_size = max(10, min(100, int(page_size)))  # 平台要求 10–100
    return unwrap(call("pdd.ddk.goods.search",
                       {"keyword": keyword, "pid": PID, "custom_parameters": CUSTOM,
                        "page": str(page), "page_size": str(page_size),
                        "with_coupon": "true", "sort_type": "0"}))


def recommend(page=1, page_size=10):
    """商品推荐（不需要关键词；看是否同样卡备案）"""
    return unwrap(call("pdd.ddk.goods.recommend.get",
                       {"pid": PID, "custom_parameters": CUSTOM,
                        "offset": str((page - 1) * page_size), "limit": str(page_size)}))


def convert_goods(goods_id):
    """按 goods_id 生成推广链接（短链）"""
    return unwrap(call("pdd.ddk.goods.promotion.url.generate",
                       {"p_id": PID, "goods_id_list": json.dumps([int(goods_id)]),
                        "custom_parameters": CUSTOM, "generate_short_url": "true",
                        "generate_we_app": "false"}))


def convert_goods_sign(goods_sign):
    """按 goods_sign 生成推广链接（新版首选）"""
    return unwrap(call("pdd.ddk.goods.promotion.url.generate",
                       {"p_id": PID, "goods_sign_list": json.dumps([goods_sign]),
                        "custom_parameters": CUSTOM, "generate_short_url": "true",
                        "generate_we_app": "false"}))


def convert_url(source_url):
    """任意拼多多商品链接转成带 PID 的推广链接"""
    return unwrap(call("pdd.ddk.goods.zs.unit.url.gen",
                       {"source_url": source_url, "pid": PID, "custom_parameters": CUSTOM}))


def detail_by_sign(goods_sign):
    """按 goods_sign 查商品详情（goods_id_list 已下线，只能用 sign）"""
    return unwrap(call("pdd.ddk.goods.detail", {"goods_sign": goods_sign}))


def _sign_from_url(u):
    m = re.search(r"goods_sign=([A-Za-z0-9_\-]+)", u or "")
    return m.group(1) if m else ""


# ---------- 拼多多订单统计（2026-11-30 晚建：每日战报用） ----------
# 接口名以多多进宝「订单数据」权限包为准：pdd.ddk.order.list.increment.get
# （按更新时间同步已支付订单）。教训：旧名 pdd.ddk.order.list.query /
# .range.query 平台已不用，调用回 10017「type不正确」，一度误判成未授权——
# 其实是接口名写错，现行名一律以 .get 结尾，实测现凭据直接可调、无需额外授权。
# 查询窗口 ≤24 小时；按 order_pay_time 把订单归到支付日。金额字段单位为分。

def _orders_window(start_ts, end_ts):
    rows, page = [], 1
    while page <= 20:
        u = unwrap(call("pdd.ddk.order.list.increment.get", {
            "start_update_time": str(start_ts), "end_update_time": str(end_ts),
            "page": str(page), "page_size": "100"}))
        if not u.get("ok"):
            raise RuntimeError("pdd orders: %s %s" % (u.get("error_msg"), u.get("sub_msg")))
        data = u.get("data") or {}
        rows.extend(data.get("order_list") or [])
        if len(rows) >= int(data.get("total_count") or 0) or not data.get("order_list"):
            break
        page += 1
    return rows


def orders_for_day(day_str):
    """day_str: YYYY-MM-DD（北京时间）。返回当日拼多多订单汇总。"""
    from datetime import datetime, timedelta, timezone
    cn = timezone(timedelta(hours=8))
    day = datetime.fromisoformat(day_str).replace(tzinfo=cn)
    start = int(day.timestamp())
    # 更新时间覆盖 [当日 00:00, 次日 24:00)，分两段 ≤24h 拉，去重后按支付日归属
    raw = _orders_window(start, start + 86400) + _orders_window(start + 86400, start + 2 * 86400)
    by_sn = {}
    for r in raw:
        if r.get("order_sn"):
            by_sn[r["order_sn"]] = r
    valid = []
    for r in by_sn.values():
        if int(r.get("order_status") or 0) == 4:
            continue  # 审核失败不算单
        pay = r.get("order_pay_time") or r.get("order_create_time") or 0
        try:
            pay_day = datetime.fromtimestamp(int(pay), cn).date().isoformat()
        except Exception:
            pay_day = day_str
        if pay_day == day_str:
            valid.append(r)
    gmv = round(sum(int(r.get("order_amount") or 0) for r in valid) / 100.0, 2)
    fee = round(sum(int(r.get("promotion_amount") or 0) for r in valid) / 100.0, 2)
    by_goods = {}
    for r in valid:
        name = (r.get("goods_name") or "")[:24]
        if name:
            by_goods[name] = by_goods.get(name, 0) + 1
    top = sorted(by_goods.items(), key=lambda kv: -kv[1])[:5]
    return {"ok": True, "orders": len(valid), "gmv": gmv, "fee_est": fee,
            "aov": round(gmv / len(valid), 2) if valid else 0,
            "top": [{"name": k, "orders": v} for k, v in top]}


def coupon_check(url):
    """私聊查券：任意拼多多商品链接 → 转链 + 券价信息 + 回复文案"""
    url = (url or "").strip()
    if not url:
        return {"ok": False, "error": "empty url"}
    conv = convert_url(url)
    data = conv.get("data") or {}
    short = (data.get("multi_group_mobile_short_url") or data.get("mobile_short_url")
             or data.get("short_url") or "")
    landing = data.get("multi_group_url") or data.get("mobile_url") or data.get("url") or ""
    if not short:
        return {"ok": False, "error": "convert failed", "raw": str(conv)[:200]}
    info = {"ok": True, "platform": "pdd", "short_url": short}
    gd = {}
    sign = _sign_from_url(landing)
    if sign:
        try:
            dd = detail_by_sign(sign)
            gds = (dd.get("data") or {}).get("goods_details") or []
            gd = gds[0] if gds else {}
        except Exception:
            gd = {}
    if gd:
        name = gd.get("goods_name") or ""
        gp = (gd.get("min_group_price") or 0) / 100.0
        np_ = (gd.get("min_normal_price") or 0) / 100.0
        coupon = (gd.get("coupon_discount") or gd.get("coupon_price") or 0) / 100.0
        spec = extract_spec(name)
        info.update({"title": name, "spec": spec, "group_price": gp,
                     "normal_price": np_, "coupon": coupon,
                     "has_coupon": bool(gd.get("has_coupon"))})
        lines = ["查到啦 👇", name[:42]]
        if spec:
            lines.append("规格：" + spec)
        price_line = "拼单价 ¥%.2f" % gp
        if np_ and np_ > gp:
            price_line += "（原价 ¥%.2f）" % np_
        lines.append(price_line)
        if coupon >= 1:
            lines.append("有 ¥%s 券可领，点链接领券再下单 👇" % ("%.0f" % coupon))
        elif info["has_coupon"]:
            lines.append("有券可领，点链接进去领券下单 👇")
        else:
            lines.append("这件暂时没查到额外的券，点链接看看 👇")
        lines.append(short)
        info["reply"] = "\n".join(lines)
    else:
        info["reply"] = "查到啦，点这个链接进去看券后价 👇\n" + short
    return info


# ---------- 选品（2026-11-30 用户标准：品牌优先、利润厚、口碑好） ----------
PICK_CATEGORIES = {
    "母婴": ["纸尿裤", "婴儿面霜"],
    "日用": ["抽纸", "湿巾", "卷纸", "棉柔巾", "洗脸巾"],
    "家清": ["洗衣液", "洗手液", "洗衣凝珠", "洗洁精", "洗衣粉", "洁厕灵", "油污净"],
    "食品": ["牛奶", "挂面", "大米", "食用油"],
    "个护": ["洗发水", "洗发露", "沐浴露", "护发素", "牙膏", "牙刷", "香皂"],
    "生鲜": ["鸡蛋", "苹果"],
    "家居": ["毛巾", "拖鞋"],
    "宠物": ["猫砂", "猫粮"],
    "数码": ["充电宝", "数据线"],
}
PICK_DENY = ["男装", "男鞋", "女鞋", "手机壳", "钢化膜", "螺丝", "钻头", "机油", "香烟", "白酒"]
PICK_TIER1 = ["清风", "心相印", "维达", "洁柔", "蓝月亮", "立白", "超能", "奥妙", "威露士",
              "金龙鱼", "福临门", "海天", "李锦记", "三只松鼠", "百草味", "良品铺子", "蒙牛",
              "伊利", "英氏", "帮宝适", "好奇", "花王", "苏菲", "高洁丝", "云南白药", "佳洁士",
              "高露洁", "舒肤佳", "清扬", "海飞丝", "潘婷", "美的", "苏泊尔", "九阳", "小熊",
              "飞科", "飞利浦", "安克", "小米", "得力", "晨光", "南极人", "猫人", "全棉时代"]


def _pick_classify(title):
    if any(k in title for k in PICK_DENY):
        return None
    if any(k in title for k in ("数据线", "充电线", "快充", "充电器", "充电宝")):
        return "数码"  # 「苹果数据线」别误判成生鲜水果
    for cat, kws in PICK_CATEGORIES.items():
        if any(k in title for k in kws):
            return cat
    return None


def _pick_sales(g):
    s = str(g.get("sales_tip") or "0")
    try:
        return float(s.replace("万", "")) * (10000 if "万" in s else 1)
    except ValueError:
        return 0.0


def _pick_eval(g):
    title = g.get("goods_name") or ""
    cat = _pick_classify(title)
    if not cat:
        return None
    brand = (g.get("brand_name") or "").strip()
    if not brand or brand in ("无品牌", "无注册商标", "其他", "其它"):
        return None
    if g.get("desc_txt") == "低":
        return None
    price = (g.get("min_group_price") or 0) / 100.0
    coupon = (g.get("coupon_price") or 0) / 100.0
    final = price - coupon
    if final < 5 or final > 200:
        return None
    sales = _pick_sales(g)
    premium = final > 100
    if premium:
        # 高客单通道（100–200）：只放行性价比特别好的——大券或直降3成 + 高销量验证 + 有佣金
        # （2026-11-30 19:14 用户定：200 以内都可以，80/100 以内为主——80–100 回到普通门槛）
        normal = (g.get("min_normal_price") or 0) / 100.0
        deep_cut = normal > 0 and final <= normal * 0.7
        if not (coupon >= 15 or (final > 0 and coupon / final >= 0.12) or deep_cut):
            return None
        if sales < 3000:
            return None
    rate = (g.get("promotion_rate") or 0) / 1000.0
    commission = final * rate
    if rate < 0.08 and commission < 0.5:
        return None
    if premium and rate < 0.05:
        return None
    s = 50.0
    if premium:
        s += min(coupon / final * 100, 18) if final > 0 else 0  # 券越深性价比越突出
    elif 9.9 <= final <= 49.9:
        s += 12  # 黄金价格带：随手下单无压力
    elif final <= 100:
        s += 6  # 主力带上沿（50–100）：日常大件可接受
    if any(k in title for k in ("整箱", "囤货", "大桶", "24斤", "20斤", "10kg", "10斤装")):
        s -= 10  # 囤货大包装扣分（小规格同款优先）
    s += min(rate * 120, 30)
    s += min(commission * 4, 20)
    if brand in PICK_TIER1:
        s += 15
    if g.get("desc_txt") == "高":
        s += 8
    if g.get("lgst_txt") == "高":
        s += 4
    if sales >= 10000:
        s += 10
    elif sales >= 1000:
        s += 6
    elif sales < 50:
        s -= 20  # 几乎没人买，口碑未验证，重扣
    elif sales < 100:
        s -= 8
    if coupon >= 10:
        s += 10  # 有券才有「捡漏感」
    elif coupon >= 3:
        s += 6
    return {"score": round(s, 1), "category": cat, "brand": brand, "title": title,
            "price": price, "coupon": coupon, "final": round(final, 2),
            "rate_pct": round(rate * 100, 1), "commission": round(commission, 2),
            "sales": int(sales), "goods_sign": g.get("goods_sign"),
            "goods_id": g.get("goods_id"), "premium": premium,
            "image_url": g.get("goods_thumbnail_url") or g.get("image_url") or ""}


def picks(limit=10):
    pool = {}
    try:
        rec = recommend(1, 10)
        for g in (rec.get("data") or {}).get("list") or []:
            pool[g["goods_sign"]] = g
    except Exception:
        pass
    for kws in PICK_CATEGORIES.values():
        for kw in kws:
            try:
                r = search(kw, 1, 10)
            except Exception:
                continue
            for g in (r.get("data") or {}).get("goods_list") or []:
                if g.get("goods_sign"):
                    pool[g["goods_sign"]] = g
    scored = []
    for g in pool.values():
        ev = _pick_eval(g)
        if ev:
            scored.append(ev)
    scored.sort(key=lambda x: -x["score"])
    return {"candidates": len(pool), "passed": len(scored), "picks": scored[:limit]}


# ---------- 文案（2026-11-30 定版：无【邻居捡漏】前缀；带规格行，价格不用点开看） ----------
_SPEC_COMBO = re.compile(r"\d+(?:\.\d+)?\s*(?:斤|公斤|千克|克|kg|g|ml|毫升|升)\s*[×xX*]\s*\d+\s*(?:包|瓶|抽|片|个|盒|袋|支|卷|罐|提)?|\d+\s*[×xX*]\s*\d+\s*(?:包|瓶|抽|片|个|盒|袋|支|卷|罐|提)")
_SPEC_ONE = re.compile(r"\d+(?:\.\d+)?\s*(?:斤|公斤|千克|克|kg|ml|毫升|升|抽|包|瓶|片|枚|个|盒|袋|支|卷|提|双|只|件|粒|颗|张|罐|桶)")


def extract_spec(title):
    frags = []
    rest = title or ""
    for m in _SPEC_COMBO.finditer(rest):
        frags.append(re.sub(r"\s+", "", m.group(0)))
    if frags:
        rest = _SPEC_COMBO.sub(" ", rest)
    for m in _SPEC_ONE.finditer(rest):
        f = re.sub(r"\s+", "", m.group(0))
        if f not in frags:
            frags.append(f)
        if len(frags) >= 3:
            break
    return " · ".join(frags[:3])


# 查券引导尾巴（2026-11-30 21:41 用户拍板，学京生活群的自助入口尾巴）：
# 每条帖子都给查券机器人露脸，培养邻居发链接查券的习惯。群内查券已上线（v6），
# 私聊同样可用，所以文案写「发群里或发我」。
FOOTER = "🔍 查别的优惠：把商品链接发群里或发我，机器人秒回券价。"

_COUNT_RE = re.compile(r"(\d+)\s*(支|袋|瓶|盒|包|片|卷|个|条|罐|提|双|只|枚|粒|颗|张|套|件)")
_PREFER_NOUN = ("包", "袋", "瓶", "盒", "支", "罐", "提", "条", "卷", "个")
_COMBO_N_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:ml|毫升|g|克|斤)\s*[×xX*]\s*(\d+)\s*(瓶|包|袋|盒|罐|支|个|提)?")
_JIN_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(斤|kg|公斤|千克)")


def unit_price_line(title, final):
    """折合单价行（2026-11-30 21:41 用户拍板，学京生活群「折8.4元/袋」的算账行）。
    从标题解析件数/重量，用券后价算折合价；算不出或不划算就不加，绝不编造。"""
    try:
        final = float(final or 0)
    except Exception:
        return ""
    if final <= 0:
        return ""
    t = title or ""
    m = _COMBO_N_RE.search(t)
    if m and int(m.group(1)) >= 2:
        per = final / int(m.group(1))
        if 0.1 <= per < final:
            return "🔴 折 ¥%.2f/%s" % (per, m.group(2) or "件")
    cands = [(int(n), u) for n, u in _COUNT_RE.findall(t) if int(n) >= 2]
    if cands:
        pref = [c for c in cands if c[1] in _PREFER_NOUN]
        n, u = (pref or cands)[0]
        per = final / n
        if 0.1 <= per < final:
            return "🔴 折 ¥%.2f/%s" % (per, u)
    m = _JIN_RE.search(t)
    if m:
        jin = float(m.group(1)) * (1 if m.group(2) == "斤" else 2)
        if jin >= 2:
            per = final / jin
            if 0.1 <= per < final:
                return "🔴 折 ¥%.2f/斤" % per
    return ""


def make_copy(p, short_url):
    title = (p.get("title") or "")[:42]
    lines = [title]
    spec = extract_spec(p.get("title") or "")
    if spec:
        lines.append("规格：" + spec)
    if p.get("coupon", 0) >= 3:
        lines.append("拼单价 ¥%.2f，券后 ¥%.2f，品牌店发货。" % (p["price"], p["final"]))
    else:
        lines.append("拼单价 ¥%.2f，品牌店发货，家里正缺的可以下手。" % p["final"])
    unit = unit_price_line(p.get("title") or "", p.get("final") or 0)
    if unit:
        lines.append(unit)
    lines.append("点链接打开拼多多下单 👇")
    lines.append(short_url)
    lines.append(FOOTER)
    return "\n".join(lines)


# ---------- 价格带配比（2026-12-04 用户定：≤50 占 80%、50–100 占 20%） ----------
# 双平台 publish 共享当日累计（publish-mix.json），每批按累计缺口挑带，
# 不是每批硬凑——小批量下配比靠全天累计拉齐。>100 无份额，不进 publish。
# 羊毛合并不计入（命中驱动、量小且天然偏低价）。

def _mix_path():
    import os
    return os.path.join(os.environ.get("DATA_DIR", "/data"), "publish-mix.json")


def _mix_load():
    from datetime import datetime, timedelta, timezone
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    try:
        with open(_mix_path(), encoding="utf-8") as f:
            m = json.load(f)
        if m.get("date") == today:
            return m
    except Exception:
        pass
    return {"date": today, "low": 0, "high": 0}


def _mix_record(final):
    if final > 100:
        return
    m = _mix_load()
    if final <= 50:
        m["low"] += 1
    else:
        m["high"] += 1
    try:
        with open(_mix_path(), "w", encoding="utf-8") as f:
            json.dump(m, f)
    except Exception:
        pass


def _mix_plan(cands, limit):
    """cands 已按分数排序：按当日累计配比挑 limit 件（low≤50 / high 50–100），
    一边不够用另一边补满，>100 直接排除。返回挑选序（仍按分数排）。"""
    m = _mix_load()
    low = [c for c in cands if c["final"] <= 50]
    high = [c for c in cands if 50 < c["final"] <= 100]
    want_low = int(round(0.8 * (m["low"] + m["high"] + limit))) - m["low"]
    want_low = max(0, min(limit, want_low))
    take_low = low[:want_low]
    take_high = high[:limit - len(take_low)]
    take = take_low + take_high
    if len(take) < limit:
        rest = low[len(take_low):] + high[len(take_high):]
        take += rest[:limit - len(take)]
    take.sort(key=lambda c: -c["score"])
    return take


def publish(limit=3):
    """选品 → 按价格带配比挑 → 转链 → 新文案 → 队列条目（服务端一键发布）。"""
    r = picks(max(limit * 6, 30))
    pool = r.get("picks") or []
    chosen = _mix_plan(pool, limit)
    chosen_ids = {id(c) for c in chosen}
    order = chosen + [c for c in pool if id(c) not in chosen_ids and c["final"] <= 100]
    entries = []
    used_signs = []
    for p in order:
        if len(entries) >= limit:
            break
        try:
            cv = convert_goods_sign(p["goods_sign"])
        except Exception:
            continue
        lst = ((cv.get("data") or {}).get("goods_promotion_url_list")) or []
        if not lst:
            continue
        short = lst[0].get("mobile_short_url") or lst[0].get("short_url")
        if not short:
            continue
        entries.append({"key": "pdd-" + str(p["goods_sign"])[:16], "title": p["title"],
                        "category": p["category"], "score": p["score"], "promo_url": short,
                        "convert_status": "pdd-live", "needs_price_check": False,
                        "copy": make_copy(p, short), "image_url": p.get("image_url", "")})
        used_signs.append(p["goods_sign"])
        _mix_record(p["final"])
    if used_signs:
        from datetime import datetime, timedelta, timezone
        signs_record(used_signs, datetime.now(timezone(timedelta(hours=8))).date().isoformat())
    return {"ok": True, "published": len(entries), "entries": entries}


# ---------- 羊毛合并（2026-11-30：折扣扫描命中 → 拼多多同款 → 佣金链进群队列） ----------
import os as _os
_SIGNS_FILE = _os.path.join(_os.environ.get("DATA_DIR", "/data"), "published-signs.json")


def _signs_load():
    try:
        with open(_SIGNS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _signs_save(signs):
    try:
        with open(_SIGNS_FILE, "w", encoding="utf-8") as f:
            json.dump(signs, f, ensure_ascii=False)
    except Exception:
        pass


def signs_record(sign_list, day_str):
    signs = _signs_load()
    for s in sign_list:
        if s:
            signs[s] = day_str
    # 只留最近 4 天
    keep = sorted(set(signs.values()))[-4:]
    signs = {k: v for k, v in signs.items() if v in keep}
    _signs_save(signs)


def _title_sim(a, b):
    def clean(s):
        return re.sub(r"[^0-9a-zA-Z一-鿿]", "", s or "")

    def grams(s):
        return set(s[i:i + 2] for i in range(len(s) - 1)) or set(s)

    A, B = grams(clean(a)), grams(clean(b))
    if not A or not B:
        return 0.0
    return len(A & B) / min(len(A), len(B))


def _deal_keyword(title):
    brand = next((b for b in PICK_TIER1 if b in title), "")
    kw = ""
    for kws in PICK_CATEGORIES.values():
        for k in kws:
            if k in title:
                kw = k
                break
        if kw:
            break
    return (brand + kw) if (brand or kw) else (title or "")[:12]


def merge_deals(items, queued_signs, sent_today, queued_total, max_new=3):
    """折扣扫描命中列表 [{title,url,date}] → 同款匹配 → 新队列条目。
    caps：单次 ≤max_new（调用方再按合并日 ≤8 约束）、全天总量 ≤30。
    queued_signs 传队列里已有的 sign 前 16 位集合。返回 (new_entries, report)。"""
    from datetime import datetime, timedelta, timezone
    _cn = timezone(timedelta(hours=8))
    today = datetime.now(_cn).date()
    signs = _signs_load()
    recent_signs = set()
    for s, dstr in signs.items():
        try:
            if datetime.fromisoformat(dstr).date() >= today - timedelta(days=3):
                recent_signs.add(s)
        except Exception:
            recent_signs.add(s)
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
        if not _pick_classify(title):
            report["skipped"].append(title[:20] + "：非小区品类")
            continue
        deal_brand = next((b for b in PICK_TIER1 if b in title), "")
        kw = _deal_keyword(title)
        core_kw = ""
        for _kws in PICK_CATEGORIES.values():
            for _k in _kws:
                if _k in title:
                    core_kw = _k
                    break
            if core_kw:
                break
        deal_male = ("男士" in title) or ("男款" in title)
        deal_female = ("女士" in title) or ("女款" in title) or ("女性" in title)
        deal_kid = any(k in title for k in ("儿童", "婴儿", "宝宝", "婴幼儿"))
        deal_spec = set(extract_spec(title).split(" · ")) if extract_spec(title) else set()
        try:
            r = search(kw, 1, 20)
            cands = (r.get("data") or {}).get("goods_list") or []
        except Exception as ex:
            report["skipped"].append(title[:20] + "：搜索失败 " + str(ex)[:40])
            continue
        best, best_rank = None, None
        for g in cands:
            ev = _pick_eval(g)
            if not ev:
                continue
            gname = g.get("goods_name") or ""
            if deal_brand and deal_brand not in gname and deal_brand != (g.get("brand_name") or ""):
                continue
            if core_kw and core_kw not in gname:
                continue  # 核心品类词必须同（同款的底线）
            c_male = ("男士" in gname) or ("男款" in gname)
            c_kid = any(k in gname for k in ("儿童", "婴儿", "宝宝", "婴幼儿"))
            if deal_male and not c_male:
                continue
            if deal_female and c_male:
                continue
            if deal_kid != c_kid:
                continue
            sim = _title_sim(title, gname)
            if sim < 0.15:
                continue  # 只作 sanity 下限：同品牌同品类时标题写法差异很大
            c_spec = set(extract_spec(gname).split(" · ")) if extract_spec(gname) else set()
            spec_hit = 1 if (deal_spec and c_spec and deal_spec & c_spec) else 0
            rank = (spec_hit, sim, ev["score"])
            if best_rank is None or rank > best_rank:
                best, best_rank = ev, rank
        if not best:
            report["skipped"].append(title[:20] + "：无合格同款")
            continue
        sign = best["goods_sign"]
        if sign in recent_signs or str(sign)[:16] in queued_signs:
            report["skipped"].append(title[:20] + "：同款已发过")
            continue
        if sent_today + queued_total + len(new_entries) >= 30:
            report["skipped"].append(title[:20] + "：今日总量已满")
            break
        try:
            cv = convert_goods_sign(sign)
        except Exception:
            report["skipped"].append(title[:20] + "：转链失败")
            continue
        lst = ((cv.get("data") or {}).get("goods_promotion_url_list")) or []
        short = (lst[0].get("mobile_short_url") or lst[0].get("short_url")) if lst else ""
        if not short:
            report["skipped"].append(title[:20] + "：转链无短链")
            continue
        new_entries.append({"key": "deal-" + str(sign)[:16], "title": best["title"],
                            "category": best["category"], "score": best["score"],
                            "promo_url": short, "convert_status": "pdd-live",
                            "needs_price_check": False, "source": "deal-merge",
                            "deal_url": it.get("url", ""), "deal_title": title,
                            "copy": make_copy(best, short),
                            "image_url": best.get("image_url", "")})
        queued_signs.add(str(sign)[:16])
        new_signs.append(sign)
        report["matched"] += 1
        report["queued"].append(best["title"][:24])
    if new_signs:
        signs_record(new_signs, today.isoformat())
    return new_entries, report
