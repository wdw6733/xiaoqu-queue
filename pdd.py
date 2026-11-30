#!/usr/bin/env python3
"""多多进宝 API 客户端（NAS 容器内运行，Secret 只从环境变量读，不落盘不回显）
网关 https://gw-api.pinduoduo.com/api/router，签名 MD5(secret + 排序键值拼接 + secret) 大写。
"""
import hashlib
import json
import os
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
