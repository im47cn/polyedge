# PolyEdge / 多利锋

Polymarket 加密货币短期预测市场自动交易机器人。通过双边套利 + 方向性策略在二元期权市场中获取利润，并以 Uncommon-Oat 交易者作为基准进行实时性能对标。

## 核心策略

### 套利策略（主策略）

当 YES + NO 的最优卖价之和 < 1.00 USDC 时，同时买入两侧，无论结果如何均可在结算时赎回 1.00 USDC，锁定无风险利润。

```
示例：YES 卖价 0.35 + NO 卖价 0.63 = 0.98
价差 = 1.00 - 0.98 = 0.02（2%）
买入 50 份双边 → 结算获利 $1.00（扣除手续费前）
```

### 方向性策略（辅助策略）

基于 EMA 价格动量偏离和订单簿买卖量不平衡检测高置信度方向性机会，叠加 Uncommon-Oat 交易偏向作为信号增强。默认关闭，需手动启用。

### 崩溃恢复（WAL 机制）

采用 Write-Ahead Log 模式保障套利双腿的原子性：

1. 提交 YES 腿**之前**，将完整套利意图持久化到 `pending_arb_legs` 表
2. YES 成交后更新状态，继续提交 NO 腿
3. 双腿均完成后清除 WAL 记录
4. 若进程崩溃，重启时自动扫描未完成记录并补偿缺失的腿

## 架构

```
                    ┌─────────────────────────────────────────────┐
                    │              PolyEdge 主进程                 │
                    │         (单进程 asyncio 事件循环)             │
                    └─────────────────────────────────────────────┘
                                        │
        ┌───────────────┬───────────────┼───────────────┬────────────────┐
        ▼               ▼               ▼               ▼                ▼
  ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────┐    ┌──────────┐
  │  市场扫描  │   │  价格流   │   │  策略引擎  │   │  基准监控  │    │  看门狗   │
  │ Gamma API │   │ WebSocket│   │ 套利+方向 │   │ Oat对标  │    │ 健康检查  │
  │  30s 轮询  │   │ 实时订单簿│   │  1s 评估  │   │ 10s 轮询 │    │  5s 检查  │
  └──────────┘   └──────────┘   └──────────┘   └──────────┘    └──────────┘
        │               │               │               │                │
        └───────────────┴───────────────┼───────────────┴────────────────┘
                                        ▼
                              ┌──────────────────┐
                              │    订单执行器      │
                              │  FAK 双腿套利     │
                              │  WAL 崩溃恢复     │
                              │  心跳管理 (5s)    │
                              └──────────────────┘
                                        │
                    ┌───────────────────┼───────────────────┐
                    ▼                   ▼                   ▼
              ┌──────────┐       ┌──────────┐       ┌──────────┐
              │ SQLite DB │       │ Telegram │       │ Dashboard│
              │ WAL 模式  │       │ 三级告警  │       │ FastAPI  │
              └──────────┘       └──────────┘       └──────────┘
```

## 模块说明

| 模块 | 文件 | 职责 |
|------|------|------|
| 配置管理 | `src/config.py` | Pydantic 配置加载（YAML + 环境变量） |
| 数据模型 | `src/models.py` | Market、Opportunity、Signal 等冻结数据类 |
| 数据库 | `src/db.py` | 异步 SQLite，WAL 模式，7 张表 |
| 市场扫描 | `src/market_scanner.py` | Gamma API 轮询，按加密货币/时间框架过滤 |
| 价格流 | `src/price_stream.py` | WebSocket 实时订单簿镜像，指数退避重连 |
| 机会检测 | `src/opportunity.py` | 价差计算，手续费调整后利润估算 |
| 套利策略 | `src/strategy/arbitrage.py` | 套利信号评估与仓位控制 |
| 方向策略 | `src/strategy/directional.py` | EMA 动量 + 订单簿不平衡检测 |
| 策略引擎 | `src/strategy/engine.py` | 主循环：遍历市场 → 评估信号 → 触发执行 |
| 风控 | `src/strategy/risk.py` | 敞口限制、日亏损上限、到期保护窗口 |
| 订单构建 | `src/execution/order_builder.py` | Tick 对齐、negRisk 处理 |
| 订单执行 | `src/execution/executor.py` | FAK 双腿提交、WAL 崩溃恢复、单腿告警 |
| 心跳 | `src/execution/heartbeat.py` | 5 秒间隔心跳保活 |
| 仓位管理 | `src/positions/manager.py` | 加权平均成本追踪 + SQLite 持久化 |
| 结算 | `src/positions/settlement.py` | 结算 P&L 计算 |
| 基准追踪 | `src/benchmark/tracker.py` | Uncommon-Oat 交易轮询（指数退避限速） |
| 性能对比 | `src/benchmark/comparator.py` | P&L / 胜率 / Alpha 计算 |
| 信号增强 | `src/benchmark/enricher.py` | 叠加 Oat 交易偏向增强置信度 |
| Telegram | `src/notifications/telegram.py` | 三级告警 + 静默时段过滤 |
| 看门狗 | `src/watchdog.py` | 组件健康监控，关键组件失联自动暂停交易 |
| 仪表盘 | `src/dashboard/server.py` | FastAPI REST API（5 个端点） |
| 前端 | `src/dashboard/static/index.html` | Alpine.js + Chart.js 单文件深色主题面板 |
| 入口 | `src/main.py` | 预检、崩溃恢复、组件编排、优雅关闭 |

## 快速开始

### 环境要求

- Python 3.11+
- Polygon 链上的 EOA 钱包 + USDC 余额

### 安装

```bash
git clone <repository-url> polyedge
cd polyedge

python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-dev.txt  # 开发/测试依赖
```

### 配置

```bash
# 1. 复制模板
cp config.example.yaml config.yaml
cp .env.example .env

# 2. 编辑 .env，填入敏感凭证
POLY_PRIVATE_KEY=你的Polygon私钥
POLY_API_KEY=你的API密钥
POLY_API_SECRET=你的API密钥
POLY_PASSPHRASE=你的密码短语
TELEGRAM_BOT_TOKEN=你的Telegram机器人Token
TELEGRAM_CHAT_ID=你的Telegram聊天ID

# 3. 编辑 config.yaml，调整策略参数
```

### 关键配置参数

```yaml
strategy:
  markets: ["BTC", "ETH"]      # 监控的加密货币
  timeframes: ["5m", "15m"]     # 监控的时间框架
  arbitrage:
    min_spread: 0.02            # 最低价差阈值（2%）
    max_size_usdc: 50.0         # 单笔最大金额
  directional:
    enabled: false              # 方向性策略（建议先关闭）
    confidence_threshold: 0.7   # 置信度阈值

risk:
  max_daily_loss: 0.05          # 日最大亏损（占总余额比例）
  max_single_market: 0.15       # 单市场最大敞口
  max_concurrent_markets: 10    # 同时参与的市场上限
  end_time_no_new_orders: 60    # 到期前 60 秒停止开仓
```

### 运行

```bash
# 只读模式（无私钥，仅扫描市场 + 启动仪表盘）
python -m src.main

# 实盘交易模式（需配置完整凭证）
python -m src.main

# 访问仪表盘
open http://127.0.0.1:8080
```

### 运行测试

```bash
python -m pytest tests/ -v
```

## 风险警告

- **真金白银**：Polymarket 没有测试网，所有交易使用真实 USDC
- **非原子套利**：双腿顺序提交，存在单腿成交风险（已通过 WAL 机制缓解）
- **市场风险**：方向性策略可能亏损，建议先以套利为主
- **API 依赖**：依赖 Polymarket API 可用性，故障时机器人自动暂停
- **监管风险**：请确保在当地法律允许的范围内使用

## 技术栈

| 组件 | 技术 |
|------|------|
| 语言 | Python 3.11 |
| 异步框架 | asyncio |
| 交易 SDK | py-clob-client |
| HTTP | httpx |
| WebSocket | websockets |
| 数据库 | SQLite (aiosqlite, WAL 模式) |
| 配置 | Pydantic + PyYAML |
| 仪表盘 | FastAPI + Alpine.js + Chart.js |
| 通知 | python-telegram-bot (via HTTP API) |
| 测试 | pytest + pytest-asyncio (60 tests) |

## 许可证

MIT
