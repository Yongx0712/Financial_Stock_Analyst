项目树形结构

Financial_Stock_Analyst/
├── .env                           # 环境配置（勿提交 Git，参考 .env.example）
├── .env.example                   # 环境变量模板
├── .gitignore
├── requirements.txt
├── package.json
├── main.py                        # 项目入口（`python main.py`）
├── config/
│   └── settings.yaml              # GraphRAG 扩展配置
├── scripts/
│   └── sync_stock_graph.py        # CLI：东方财富 -> Neo4j 同步
├── backend/                       # Python 后端
│   ├── main.py                    # FastAPI + LangGraph 应用
│   ├── config.py                  # 统一加载 .env
│   ├── core/graphrag_core.py
│   ├── data/                      # 数据抓取 + Neo4j 同步
│   ├── multi_agent/               # 多智能体
│   ├── memory/                    # 记忆系统（扩展用）
│   └── tools/                     # Agent 工具（扩展用）
├── frontend/                      # React + Vite 前端（推荐）
└── web/                           # 静态备用 UI（后端托管）

## 第一次使用


```bash

# 1. 复制环境变量模板并填写密钥

copy .env.example .env

# 2. 安装 Python 依赖

pip install -r requirements.txt

# 3. 确保 Neo4j 已启动，并填写 .env 中的 NEO4J_* 配置

```

## 启动方式

```bash

# 终端 1：启动后端（项目根目录）

python main.py

# 终端 2：启动前端（项目根目录）

npm run dev

```

浏览器访问：http://localhost:5173/

也可只开后端，访问静态页：http://localhost:8000/

### 竞价扫描（9:25 后）

1. 打开前端，顶部选 **「竞价扫描」** 页
2. **交易日 9:25** 集合竞价结束后点 **「立即扫描」**（可勾选 9:25～9:27 自动扫一次）
3. 默认筛选 **竞价高开 4%～10%**，结果按 **所属行业板块当日涨跌幅** 从高到低排序
4. 勾选量柱模板或粘贴自定义数字（逗号分隔，至少 5 个），系统会推荐 **成交量形态相似** 的股票
5. 预设模板可在 `config/volume_templates.json` 中修改（见文件内说明）

## 使用说明

1. 首次分析某只股票前，可先点 **「同步到 Neo4j」**（可选；分析时也会自动按需同步）

2. 在 **分析需求** 中写清你的问题，例如：  
   `从短线角度，分析明日（下一交易日）的买点和卖点，并给出依据`

3. 点 **「开始分析」**：规划 → 检索（含**每次实时拉取**行情/K 线）→ 分析 → 反思成稿

4. Neo4j 图谱同一股票 **1 小时内** 可跳过重复同步（`.env` 中 `SYNC_TTL_SECONDS`）；**行情数据每次分析都会重新抓取**

5. 结果页优先看 **「分析结论（终稿）」** 与 **「实时行情摘要」**；是否 ST 以证券简称为准，不会把概念里的「ST股」误判为戴帽

6. 分析需调用大模型，通常 **30～60 秒**

### 准确性说明

- 买卖点价位须与页面中的最新价、均线、近 5 日高低等数据一致；模型被要求不得捏造未提供的数字。
- 已接入（每次分析实时拉取）：**主力资金日频/汇总**、**龙虎榜近期记录**、**最近交易日 5 分钟 K（开盘 15 分钟统计 + 分时 VWAP）**、**量价分布估算的筹码/套牢压力区**。
- 筹码压力为基于历史 K 线的**估算**，非券商软件官方 CYQ；龙虎榜不含逐席位机构明细。
- **下一交易日盘中**的实时分时突破/跌破，需在交易时段重新分析或人工盯盘。
- 股市有风险，系统输出仅供研究参考，下单前请以券商行情软件为准。

## 命令行同步

```bash

python scripts/sync_stock_graph.py 600519

```


