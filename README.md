# 小区捡漏群 · 队列服务（NAS）

发送端（备用手机 AutoX）和流水线（VM）之间的队列中转，只在局域网用。

## 接口
- `GET /queue-today.json` → `{"items":[{"id","sendAt","text"}]}`，发送端拉取。由当天队列文件映射：id=key、text=copy、sendAt=当天+slot 时间（早市 07:30 / 午市 12:00 / 晚市 20:00）。
- `POST /queue-today.json` → 流水线发布当天队列（原始 JSON 数组）。`.env` 里设了 `QUEUE_TOKEN` 时需带请求头 `X-Queue-Token`。
- `POST /sender-report` → 发送端回执，追加到 `data/sender.log`。
- `GET /health` → `{"ok":true}`。

## NAS 部署
目录只放 `docker-compose.yml` + `.env`（照 `.env.example`，可全空）+ `data/`（自动生成）：
```
docker compose up -d
curl http://192.168.124.251:8899/health
```
升级：`docker compose down && docker compose up -d`（compose 带 pull_policy: always，自动拉新镜像）。

## 数据
- `data/queue-YYYY-MM-DD.json`：当天待发队列（流水线 POST 写入，也可手工放文件）。
- `data/sender.log`：发送回执，一行一条。

<!-- build nudge 2026-11-30 14:32 -->

<!-- build nudge 2026-11-30 jd-publish -->

<!-- build nudge 2026-11-30 jd-merge -->

<!-- build nudge 2026-12-04 mix -->
