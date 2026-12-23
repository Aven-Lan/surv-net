# SURV-NET

**面向野外生存的物联网导航与数据闭环系统**

SURV-NET 以程序化野外世界为实验场，以虚拟环境站、可穿戴设备和无人机为感知层，以 ThingsBoard Cloud 为物联网云平台，以 Flask + Three.js 为应用层。项目名称中的 `NET` 表示设备网络、云端数据与应用服务之间的连接。

## 1. 功能

- 35 个真实地点预设，10 km × 10 km、384 × 384 网格
- 地形、气候、水文、植被、灾害、道路、聚落、水源点和动物分布
- 环境站、可穿戴设备、无人机三类虚拟感知设备
- A* 导航、自动取水、营地、下撤、火山/山洪/泥石流避让
- 水分、能量、疲劳、心率、血氧、体温、跌倒等状态模型
- 高海拔低血氧慢行、短休息和下撤策略
- SOS 触发、冻结行走、解除和本地兜底
- 3D 场景、2D 地图、VRM 人物、帐篷/垫子/水瓶、历史曲线和事件日志
- ThingsBoard MQTT、RPC、离线补传和本地 SQLite 历史
- 事件/样本 CSV 导出与可打印日志视图

## 2. 技术架构

```text
虚拟世界 worldgen
        ↓
环境站 / 可穿戴 / 无人机
        ↓ MQTT
ThingsBoard Cloud
        ↓ REST / RPC
Flask + Runtime
        ↓
Three.js / 2D / SVG / SQLite
```

## 3. 目录

```text
app/
  app.py            Flask 启动入口
  runtime*.py       状态、环境、猛兽、路线、风险、历史
  web.py            Flask 路由
  tb_service.py     ThingsBoard 服务适配层
  history_store.py  SQLite 历史库
  templates/        页面结构
  static/           样式、JS、模型、VRM、Three.js
world/worldgen.py   程序化世界生成
devices/bridge.py   三设备 MQTT/RPC 桥
tests/              单元测试和 35 预设回归
scripts/            检查与 API 冒烟
assets_src/         Blender 建模脚本
```

## 4. 运行

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
bash web.sh
```

浏览器打开：

```text
http://127.0.0.1:5050/
```

命令行生成世界：

```bash
bash world.sh --list
bash world.sh --preset 35
```

## 5. ThingsBoard 配置

复制示例配置：

```bash
cp devices/tokens.example.json devices/tokens.json
```

填写三台设备 token、ThingsBoard 账号和密码后启动桥：

```bash
.venv/bin/python devices/bridge.py
```

默认使用低额度模式；短时演示可切换完整字段：

```bash
SURV_BRIDGE_MODE=demo .venv/bin/python devices/bridge.py
```

真实 token 不应提交到仓库。

> **MQTT 桥说明**：仓库只提供 `devices/bridge.py` 代码，`bridge` 不会随仓库或网页自动启动。默认未启动时，页面显示 `bridge_online: false`，ThingsBoard 不会收到实时遥测；需要云端数据时手动启动，使用结束后停止即可。

## 6. 主要 API

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/current` | 当前世界、路线和位置 |
| GET | `/api/generate` | 生成世界 |
| POST | `/api/route/select` | 切换路线 |
| GET | `/api/env/state` | 读取环境与身体状态 |
| POST | `/api/env/move` | 前进一步 |
| POST | `/api/env/rest` | 休息 |
| POST | `/api/env/camp` | 扎营 |
| POST | `/api/env/reset` | 回到起点 |
| GET | `/api/history` | 读取历史样本与事件 |
| GET | `/api/history/export?kind=events\|samples` | 导出事件或样本 CSV |
| GET | `/api/history/print` | 打印日志视图 |
| GET | `/api/offline/status` | 读取上传/补传状态 |
| POST | `/api/sos` | 触发 SOS |
| POST | `/api/sos/clear` | 解除 SOS |
| POST | `/api/tb/rpc` | 下发 ThingsBoard RPC |
| GET | `/api/tb/telemetry` | 读取 ThingsBoard 遥测 |

## 7. 测试

```bash
.venv/bin/python -m unittest discover -s tests -v
```

包含 27 个测试方法：SQLite、风险规则、安全规则、高海拔、路线辅助、ThingsBoard mock 和 35 个预设回归。

快速检查：

```bash
make check
```

全量测试 + API 冒烟：

```bash
make check-all
```

## 8. GitHub Actions

仓库包含 `.github/workflows/ci.yml`。push 或 pull request 时自动执行：

- Python 依赖安装
- Python / JavaScript 语法检查
- 单元测试和 35 预设回归
- 启动 Flask
- API 冒烟测试

CI 不连接真实 ThingsBoard，不消耗云端额度。
