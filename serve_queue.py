#!/usr/bin/env python3
"""小区捡漏群 · 队列服务（NAS 容器）
GET  /queue-today.json  -> {"items":[{"id","sendAt","text"}]}，由当天队列文件映射生成
POST /queue-today.json  -> 发布端（流水线）推送当天队列原始 JSON 数组；带 X-Queue-Token（.env 设置了才校验）
POST /sender-report     -> 发送端回执，追加写 /data/sender.log
队列原始条目字段（流水线产出）：key/title/category/score/slot("午市 12:00")/promo_url/copy
只绑局域网使用，不要暴露公网。
build: 2026-11-30 v3（media-bind 路由）
"""
import json
import os
import re
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import jd
import pdd

CN = timezone(timedelta(hours=8))  # 排班时间一律按北京时间，不依赖容器时区
DATA = Path(os.environ.get("DATA_DIR", "/data"))
TOKEN = os.environ.get("QUEUE_TOKEN", "")
PORT = int(os.environ.get("PORT", "8899"))
DATA.mkdir(parents=True, exist_ok=True)


def queue_path(d=None):
    return DATA / ("queue-" + (d or datetime.now(CN).date()).isoformat() + ".json")


def _load_raw_queue():
    f = queue_path()
    if f.exists():
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
            return raw if isinstance(raw, list) else []
        except Exception:
            return []
    return []


def _sent_today():
    """今日已发条数：数 sender.log 里北京时间今天的 sent 回执"""
    f = DATA / "sender.log"
    if not f.exists():
        return 0
    today = datetime.now(CN).date()
    n = 0
    try:
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                j = json.loads(line)
            except Exception:
                continue
            if j.get("status") != "sent" or not j.get("at"):
                continue
            try:
                at = datetime.fromisoformat(str(j["at"]).replace("Z", "+00:00"))
                if at.astimezone(CN).date() == today:
                    n += 1
            except Exception:
                continue
    except Exception:
        return 0
    return n


SEND_GAP_MIN = 20  # 发布节奏（2026-12-04 用户定：20 分钟一条，不要太频繁）


def _stagger(raw, new_entries):
    """给新入队条目排 sendAt：接在今日已有最晚 sendAt 之后、每条间隔 20 分钟；
    没有未来排期时第一条立即发。sendAt 必须整秒（手机端 Rhino 解析不了小数秒）。"""
    if not new_entries:
        return
    now = datetime.now(CN).replace(microsecond=0)
    base = now
    for e in raw:
        s = e.get("sendAt")
        if s:
            try:
                t = datetime.fromisoformat(re.sub(r"\.\d+", "", str(s)))
                if t > base:
                    base = t
            except Exception:
                continue
    t = base
    for i, e in enumerate(new_entries):
        if i > 0 or t > now:
            t = t + timedelta(minutes=SEND_GAP_MIN)
        e["sendAt"] = t.isoformat()


def to_items(raw, day):
    items = []
    for e in raw if isinstance(raw, list) else []:
        if e.get("sendAt"):  # 发布端给了明确时间就用它（去掉小数秒，手机端 Rhino 解析不了）
            send_at = re.sub(r"\.\d+", "", e["sendAt"])
        else:
            m = re.search(r"(\d{1,2}):(\d{2})", e.get("slot", ""))
            if m:  # 兼容旧档期格式
                send_at = datetime(day.year, day.month, day.day, int(m.group(1)), int(m.group(2)), tzinfo=CN).isoformat()
            else:  # 事件驱动：没给时间 = 立即发（整秒，勿带小数）
                send_at = datetime.now(CN).replace(microsecond=0).isoformat()
        items.append({"id": e.get("key", ""), "sendAt": send_at, "text": e.get("copy", ""),
                      "imageUrl": e.get("image_url", "")})
    return {"items": [i for i in items if i["id"] and i["text"]]}


class H(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/queue-today"):
            f = queue_path()
            if f.exists():
                try:
                    self._json(200, to_items(json.loads(f.read_text(encoding="utf-8")), datetime.now(CN).date()))
                    return
                except Exception as ex:
                    self._json(500, {"error": str(ex)})
                    return
            self._json(200, {"items": []})
        elif self.path.startswith("/health"):
            self._json(200, {"ok": True})
        elif self.path.startswith("/queue-raw"):
            self._json(200, {"entries": _load_raw_queue()})
        elif self.path.startswith("/pdd-authority"):
            self._json(200, pdd.authority())
        elif self.path.startswith("/stats-daily"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            dstr = (q.get("date") or [datetime.now(CN).date().isoformat()])[0]
            try:
                d = date.fromisoformat(dstr)
            except Exception:
                self._json(400, {"error": "bad date"})
                return
            f = queue_path(d)
            entries = []
            if f.exists():
                try:
                    entries = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    entries = []
            if not isinstance(entries, list):
                entries = []
            pub = {"pdd": 0, "jd": 0, "deal": 0, "total": 0}
            for e in entries:
                k = e.get("key", "")
                pub["total"] += 1
                if k.startswith("jd-") or k.startswith("dealjd-"):
                    pub["jd"] += 1
                elif k.startswith("deal-"):
                    pub["deal"] += 1
                elif k.startswith("pdd-"):
                    pub["pdd"] += 1
            keys = {e.get("key") for e in entries}
            sent = 0
            lf = DATA / "sender.log"
            if lf.exists():
                for line in lf.read_text(encoding="utf-8").splitlines():
                    try:
                        j = json.loads(line)
                    except Exception:
                        continue
                    if j.get("status") != "sent" or not j.get("at") or j.get("id") not in keys:
                        continue
                    try:
                        at = datetime.fromisoformat(str(j["at"]).replace("Z", "+00:00"))
                        if at.astimezone(CN).date() == d:
                            sent += 1
                    except Exception:
                        continue
            try:
                jo = jd.orders_for_day(dstr)
            except Exception as ex:
                jo = {"ok": False, "error": str(ex)[:120]}
            try:
                po = pdd.orders_for_day(dstr)
            except Exception as ex:
                po = {"ok": False, "error": str(ex)[:120]}
            self._json(200, {"date": dstr, "published": pub, "sent": sent,
                             "jd_orders": jo, "pdd_orders": po})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(n).decode("utf-8", "replace")
        if self.path.startswith("/queue-today"):
            if TOKEN and self.headers.get("X-Queue-Token") != TOKEN:
                self._json(403, {"error": "bad token"})
                return
            try:
                raw = json.loads(body)
                if not isinstance(raw, list):
                    raise ValueError("queue must be a JSON array")
            except Exception as ex:
                self._json(400, {"error": str(ex)})
                return
            queue_path().write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            self._json(200, {"saved": len(raw)})
        elif self.path.startswith("/sender-report"):
            with (DATA / "sender.log").open("a", encoding="utf-8") as fh:
                fh.write(body.strip() + "\n")
            self._json(200, {"ok": True})
        elif self.path.startswith("/pdd-recommend"):
            try:
                q = json.loads(body or "{}")
                self._json(200, pdd.recommend(int(q.get("page", 1)), int(q.get("page_size", 10))))
            except Exception as ex:
                self._json(400, {"error": str(ex)})
        elif self.path.startswith("/pdd-pid-query"):
            self._json(200, pdd.pid_query())
        elif self.path.startswith("/pdd-pid-generate"):
            self._json(200, pdd.pid_generate())
        elif self.path.startswith("/pdd-auth-link"):
            try:
                q = json.loads(body or "{}")
                self._json(200, pdd.auth_link(q.get("goods_sign", "")))
            except Exception as ex:
                self._json(400, {"error": str(ex)})
        elif self.path.startswith("/pdd-rp-link"):
            self._json(200, pdd.rp_auth_link())
        elif self.path.startswith("/pdd-media-bind"):
            try:
                q = json.loads(body or "{}")
                self._json(200, pdd.media_bind(q.get("media_id", 0)))
            except Exception as ex:
                self._json(400, {"error": str(ex)})
        elif self.path.startswith("/pdd-search"):
            try:
                q = json.loads(body or "{}")
                self._json(200, pdd.search(q.get("keyword", "纸巾"), int(q.get("page", 1)), int(q.get("page_size", 5))))
            except Exception as ex:
                self._json(400, {"error": str(ex)})
        elif self.path.startswith("/pdd-publish"):
            try:
                q = json.loads(body or "{}")
                res = pdd.publish(int(q.get("limit", 3)))
                raw = _load_raw_queue()
                have = {e.get("key") for e in raw}
                added = [e for e in res["entries"] if e.get("key") not in have]
                _stagger(raw, added)
                raw.extend(added)
                queue_path().write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
                self._json(200, {"saved": len(added), "total": len(raw),
                                 "titles": [e["title"][:24] for e in added]})
            except Exception as ex:
                self._json(400, {"error": str(ex)})
        elif self.path.startswith("/merge-deals"):
            try:
                q = json.loads(body or "{}")
                items = q.get("items") or []
                raw = _load_raw_queue()
                merged_today = sum(1 for e in raw if e.get("source") in ("deal-merge", "deal-merge-jd"))
                allow = max(0, 8 - merged_today)
                if allow == 0:
                    self._json(200, {"ok": True, "queued": [], "note": "合并今日已达 8 条上限"})
                    return
                queued_signs = set()
                for e in raw:
                    k = e.get("key", "")
                    if "-" in k:
                        queued_signs.add(k.split("-", 1)[1])
                new_entries, report = pdd.merge_deals(
                    items, queued_signs, _sent_today(), len(raw), max_new=min(3, allow))
                existing = list(raw)
                raw.extend(new_entries)
                # 京东版合并（2026-11-30 19:14 用户要求）：同一批羊毛命中再去京东找同款，
                # 与拼多多合并共享单次 ≤3、合并日 ≤8 的额度。
                jd_entries, jd_report = [], None
                room = min(3 - len(new_entries), allow - len(new_entries))
                if room > 0:
                    queued_keys = {e.get("key", "") for e in raw}
                    jd_entries, jd_report = jd.merge_deals_jd(
                        items, queued_keys, _sent_today(), len(raw), max_new=room)
                    raw.extend(jd_entries)
                _stagger(existing, new_entries + jd_entries)
                queue_path().write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
                self._json(200, {"ok": True, "added": len(new_entries) + len(jd_entries),
                                 "total": len(raw), "report": report, "jd_report": jd_report})
            except Exception as ex:
                self._json(400, {"error": str(ex)})
        elif self.path.startswith("/pdd-picks"):
            try:
                q = json.loads(body or "{}")
                self._json(200, pdd.picks(int(q.get("limit", 10))))
            except Exception as ex:
                self._json(400, {"error": str(ex)})
        elif self.path.startswith("/jd-picks"):
            try:
                q = json.loads(body or "{}")
                self._json(200, jd.picks(int(q.get("limit", 10))))
            except Exception as ex:
                self._json(400, {"error": str(ex)})
        elif self.path.startswith("/jd-publish"):
            try:
                q = json.loads(body or "{}")
                res = jd.publish(int(q.get("limit", 3)))
                raw = _load_raw_queue()
                have = {e.get("key") for e in raw}
                added = [e for e in res["entries"] if e.get("key") not in have]
                _stagger(raw, added)
                raw.extend(added)
                queue_path().write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
                self._json(200, {"saved": len(added), "total": len(raw),
                                 "titles": [e["title"][:24] for e in added]})
            except Exception as ex:
                self._json(400, {"error": str(ex)})
        elif self.path.startswith("/convert"):
            try:
                q = json.loads(body or "{}")
                if q.get("platform", "pdd") == "jd":
                    if q.get("url"):
                        self._json(200, jd.convert(jd.extract_material(q["url"])))
                    else:
                        self._json(400, {"error": "jd convert needs url (3.cn share link or kouling)"})
                elif q.get("goods_sign"):
                    self._json(200, pdd.convert_goods_sign(q["goods_sign"]))
                elif q.get("goods_id"):
                    self._json(200, pdd.convert_goods(q["goods_id"]))
                elif q.get("url"):
                    self._json(200, pdd.convert_url(q["url"]))
                else:
                    self._json(400, {"error": "need goods_id or url"})
            except Exception as ex:
                self._json(400, {"error": str(ex)})
        elif self.path.startswith("/coupon-check"):
            try:
                q = json.loads(body or "{}")
                u = (q.get("url") or "").strip()
                if jd.looks_like(u):
                    self._json(200, jd.coupon_check(u))
                elif "pinduoduo.com" in u or "yangkeduo.com" in u:
                    self._json(200, pdd.coupon_check(u))
                elif u:
                    self._json(200, {"ok": True, "platform": "other",
                                     "reply": "这个链接我暂时还查不了，先支持拼多多、京东的商品链接，发我试试 😊"})
                else:
                    self._json(400, {"error": "need url"})
            except Exception as ex:
                self._json(400, {"error": str(ex)})
        else:
            self._json(404, {"error": "not found"})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
