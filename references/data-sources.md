# 数据源映射：FTShare 接口对照表
本 Skill 的数据采集（M1）优先调用 **FTShare** 金融数据服务获取真实数据。FTShare 提供三种接入方式，**优先使用 FTShare MCP（方式 A）**，其次使用 ftshare-skills 的 run.py（方式 B），最后降级为 Python SDK（方式 C）。**接口返回的任何数字都必须原样使用，禁止编造或心算替代；所有方式调用失败时标注"数据不足"，不得臆测。**

---

## FTShare 三种接入方式

FTShare 是一套面向投研场景的金融数据服务，底层是同一套数据 API。三种方式的**优先级为 A > B > C**：

| 方式 | 适用场景 | 调用形态 | 配置要求 |
|---|---|---|---|
| **A. FTShare MCP**（推荐） | 本技能 Agent 运行时 | MCP 工具调用（实测 250 个，前缀 `ft_v1_`/`ft_v2_`/`ft_v3_`） | MCP server 已配置 + `FTSHARE_API_KEY` |
| **B. ftshare-skills run.py** | 无 MCP 环境时的备选 | `python run.py <子skill> [参数]` | 已安装 FTShare-market-data / kline-data 技能 + API Key |
| **C. ftshare-python-sdk** | Python 脚本/离线分析 | Python `import ftshare` + SDK 调用 | `pip install ftshare-python-sdk` + API Key |

### 方式 A：FTShare MCP（优先推荐）

FTShare MCP 是 Streamable HTTP MCP 服务，直接在 TRAE 等支持 MCP 的客户端中作为工具调用。

**MCP Server 配置**（需在客户端 MCP 配置中注册）：
```json
{
  "mcpServers": {
    "ftshare": {
      "type": "streamable-http",
      "url": "https://market.ft.tech/gateway/mcp",
      "headers": {
        "FTSHARE_API_KEY": "<YOUR_FTSHARE_API_KEY>"
      }
    }
  }
}
```

- API Key 获取：登录 [FTShare 账号中心](https://ftai.chat/me/profile)
- 实时工具清单：以 MCP `tools/list` 返回为准（实测 **250 个**，前缀 `ft_v1_`＝免费版、`ft_v2_`＝基础版、`ft_v3_`＝进阶/专业版）
- 工具属性：只读，调用后获得结构化 JSON 结果

**本技能中 MCP 调用规范**：
1. 直接使用 MCP 工具调用（不需要 Shell），工具名形如 `ft_v1_stock_description`
2. 代码格式：A股 `600519.SH` / `000001.SZ` / `688295.XSHG`，港股 `00700.HK`，美股 `AAPL`
3. 日期格式：`YYYYMMDD`（如 `20261103`）
4. 接口权限以账号套餐为准，403 时如实告知"需升级 FTShare 套餐"，严禁编造替代

**MCP 与 run.py 子 skill 的映射对照**（常用数据模块）：

| 数据模块 | MCP 工具名（实测） | run.py 子 skill 名 |
|---|---|---|
| 全部 A 股列表 | `stock_list_all_stocks` | `stock-list-all-stocks` |
| 单股行情与估值 | `stock_security_info` | `stock-security-info` |
| 股票 K 线（日/周/月/年） | `stock_ohlcs` | `stock-ohlcs` |
| 1 分钟分时 | `stock_prices` | `stock-prices` |
| 利润表 | `stock_income_single_stock_all_periods` | `stock-income-single-stock-all-periods` |
| 现金流量表 | `stock_cashflow_single_stock_all_periods` | `stock-cashflow-single-stock-all-periods` |
| 资产负债表 | `stock_balance_single_stock_all_periods` | `stock-balance-single-stock-all-periods` |
| 十大股东 | `stock_holder_ten` | `stock-holder-ten` |
| 股东人数 | `stock_holder_nums` | `stock-holder-nums` |
| 股权质押详情 | `pledge_detail` | `pledge-detail` |
| 股东增减持 | `stock_share_chg` | `stock-share-chg` |
| 宏观 GDP | `economic_china_gdp_quarterly` | `economic-china-gdp-quarterly` |
| 大宗交易 | `block_trades` | `block-trades` |
| 融资融券 | `margin_trading_details` | `margin-trading-details` |
| **特色：K 线形态标注** | `kline_pattern_annotations` | （MCP 独有） |
| **特色：新闻情绪因子** | `news_sentiment_factor` | （MCP 独有） |
| **特色：相关性 Top-K** | `correlation_topk` | （MCP 独有） |

> ⚠️ 以上为常用映射，MCP 工具名以实时 `tools/list` 为准。MCP 独有特色因子（K 线形态标注、新闻情绪等）在 run.py 子技能中不可用。

### 方式 B：ftshare-skills run.py（备选）

通过本地 skill 的 `run.py` 调用，适用于已安装 FTShare-market-data / kline-data 技能但未配置 MCP 的环境。

**调用格式**：
```bash
python <SKILL_DIR>/run.py <子skill名> [参数...]
```
- `<SKILL_DIR>` 为 FTShare-market-data 或 FTShare-kline-data 技能 SKILL.md 所在目录
- 子 skill 名与下表、MCP 映射表中的子 skill 名列一致
- 参数分隔符（`--stock-code` vs `--stock_code` vs `--symbol`）以各子 skill 实际 SKILL.md 为准

### 方式 C：ftshare-python-sdk（降级）

```bash
pip install ftshare-python-sdk
```
适用于需要在 Python 脚本中批量取数的场景，本技能不默认使用。

### 多源优先级与冲突取舍
调用顺序：FTShare MCP → ftshare-skills run.py → ftshare-python-sdk → 用户自备数据（用户提供的财报、研报、行情截图等）。
- 同一指标多源不一致：优先取「数据截止日期更新 + 口径更完整」的一方，并在报告中注明差异与来源。
- 无法判断孰对：并列给出两个值并注明来源，下调该维度置信度。
- 任一来源都取不到：标注"数据不足"并列入"本次未核实项"，**禁止用模型记忆或常识填充**。

---

## 接入状态与路由说明（2026-10-28 实测，run.py 方式）
- **路由已迁移**：FTShare 平台已将 `/data/**` 迁移至 `/gateway/**`。本地 handler 已批量更新（59 个子 skill），响应 `{code,data}` 信封已自动解包，并统一对齐为 `items / total_items / total_pages` 字段。调用方式无需改变。
- **已验证可用（A 股）**：`stock-list-all-stocks`、`stock-security-info`、`stock-income / stock-cashflow / stock-balance-single-stock-all-periods`、`stock-holder-ten / -ften / -nums`、`stock-share-chg`、`pledge-detail`、`pledge-summary`、`block-trades`、`margin-trading-details`、`index-description-all`、`stock-ipos`、`stock-ohlcs`、`stock-prices`。
- **⛔ 套餐无权限（返回 403 `route_not_allowed`，代码无法修复，需升级 API Key）**：`stock-quotes-list`、`semantic-search-news`、`get-nth-trade-date`、`index-ohlcs`、`index-prices`、`hk-view`、`company-hk`、`hk-candlesticks`、`hk-valuatnanalyd`。
- 遇到 403 时：明确告知用户"该接口需升级 FTShare 套餐"，改用表中标注的替代方案，**不得用编造数据填补**。
- 上表为 2026-10-28 的实测状态，**不是永久规则**：套餐升级或接口恢复后可能可用，调用前应以实际返回（成功/403）为准，并按需更新本表与 `evals.json`。

## 代码格式约定
- A 股代码带市场后缀：`600519.SH` / `000001.SZ` / `688295.XSHG`（不同子 skill 要求 .SH/.SZ 或 .XSHG/.XSHE 后缀，调用前看参数说明）
- K 线接口代码格式：`688295.XSHG`（沪）/ `000001.SZ`（深）
- 用户只给名称时：先调 `stock-list-all-stocks` 将名称映射为代码，映射不唯一时让用户确认
## 按模块的数据源映射表
### M1 数据采集 / M0 意图解析
| 数据 | 子 skill | 关键参数 |
|---|---|---|
| 全部 A 股代码名称（名称→代码映射） | `stock-list-all-stocks` | 无 |
| 单股实时行情与估值（开高低收、多周期涨跌幅、PE、PB、每股净资产） | `stock-security-info` | `--symbol 600519.SH` |
| ⛔ 行情列表（板块筛选、排序，原用于同行对比与 recommend 初筛） | `stock-quotes-list` | **403 套餐无权限**。替代：`stock-list-all-stocks` 取全量代码 + 逐只 `stock-security-info` 取估值，再自行筛选/排序 |
| IPO 记录（上市年限核查） | `stock-ipos` | `--page`、`--page_size` |
| ⛔ 前 N 个交易日（时间基准） | `get-nth-trade-date` | **403 套餐无权限**。替代：用 `stock-ohlcs` 返回的日期序列自行推算 |
### M2 生意定性 / 行业与政策
| 数据 | 子 skill | 关键参数 |
|---|---|---|
| ⛔ 语义搜索新闻（公司事件、行业动态） | `semantic-search-news` | **403 套餐无权限，当前完全不可用**。M2 的新闻素材、M6 的公告降级排查均无数据源，须向用户明确说明"新闻/公告数据不可用" |
| ⚠️ 单股研报历史（券商观点、盈利预测） | `stock-reports-single-stock-all-periods` | **接口不存在**，且新闻接口 403，无替代来源。定性分析仅能依赖用户自行提供的研报 |
| ⚠️ 指定日期全市场研报 | `stock-reports-all-stocks-specific-date` | **接口不存在**。降级同上 |
| ⚠️ 研报/公告 PDF 下载 | `stock-reports-specific-url-hash` / `stock-announcements-specific-url-hash` | **接口不存在**。无法下载 PDF，仅能依赖新闻搜索的文字摘要 |
| 宏观经济（行业景气背景：GDP、PMI、PPI、CPI、社零、进出口、固投等 15 项） | `economic-china-gdp-quarterly` 等 | 无参 |
| 美国经济指标（外向型公司参考） | `economic-us-economic-by-type` | `--type cpi-yoy` 等 |
### M3 财务体检（3—5 年趋势的报表来源）
| 数据 | 子 skill | 关键参数 |
|---|---|---|
| 利润表（营收、净利润、毛利率、净利率） | `stock-income-single-stock-all-periods` | `--stock-code` |
| 现金流量表（经营现金流/净利润比值） | `stock-cashflow-single-stock-all-periods` | `--stock-code` |
| 资产负债表（负债率、有息负债、货币资金、应收、存货） | `stock-balance-single-stock-all-periods` | `--stock-code` |
| 指定报告期全市场报表（同行横向对比） | `stock-income/cashflow/balance-all-stocks-specific-period` | `--year`、`--report-type`（q1/q2/q3/annual）、分页 |
| 业绩快报 / 业绩预告（最新业绩方向） | `stock-performance-express/forecast-single-stock-all-periods` | `--stock-code` |
### M4 估值判断
| 数据 | 子 skill | 关键参数 |
|---|---|---|
| 单股当前 PE/PB/市值 | `stock-security-info` | `--symbol` |
| 同行估值对比 | 逐只 `stock-security-info` | `--symbol`（`stock-quotes-list` 已 403；需先圈定 2—4 家可比公司后逐只取数） |
| 可比公司圈定（单股→行业） | `ft_v1_stock_description`（`/api/v1/market/data/stock-description`） | `symbol_id`；返回 `sectors.industry.name_zh`，**未标明行业分类体系** |
| 可比公司圈定（行业→成分股） | `ft_v1_sw_industry_constituent_history`（`/api/v1/market/data/sw-industry/constituent-history`） | `industry_code` 必填，`.SI` 后缀（如 `801010.SI`）；全量返回 `stockCode` + `sw_level1/2/3`；**不支持按股票代码反查** |
| 行业代码来源 | `ft_v1_sw_industry_overview`（申万行业总览）；同花顺备选 `ft_v1_ths_industry_constituents` | 无；取一级/二级/三级行业代码供上一条使用 |
| 指数 PB/PE TTM（大盘估值参照） | `index-description-all` | 无 |
| 历史估值分位 | — | **FTShare 无直接接口**，`stock-security-info` 只返回当前 PE/PB。计算方法：取 `stock-ohlcs` 近 3—5 年日收盘价，配合 `stock-income-single-stock-all-periods` 的历史 EPS/BPS 回溯计算每日 PE/PB，再求当前值在历史序列中的百分位。**口径要求**：TTM EPS 滚动、价格复权、负 PE 剔除并单列、样本默认 5 年（不足 3 年标注"样本不足"）、送转/增发按调整后股本重算。历史财务数据不足时标注"分位数据不足" |
### M5 治理与股东（质押、减持数据的关键来源）
| 数据 | 子 skill | 关键参数 |
|---|---|---|
| 十大股东（历期，含变动类型） | `stock-holder-ten` | `--stock_code` |
| 十大流通股东 | `stock-holder-ften` | `--stock_code` |
| 股东人数变化（筹码集中度辅助） | `stock-holder-nums` | `--stock_code` |
| 股权质押详情（**M6 一票否决"高质押"的判定依据**） | `pledge-detail` | `--stock_code`，可选分页 |
| 全市场质押总揽 | `pledge-summary` | 无 |
| 股东增减持（**减持记录核查**） | `stock-share-chg` | `--stock_code`，可选分页 |
| 股本（含 B/H/境外股本） | `ft_v2_share_get_stock_share`（`/api/v2/market/data/share/get-stock-share`，基础版） | `date` 必填（YYYYMMDD）；`stock_code` 可选（不传=全市场分页）；`date_type` 取 `publish_date`/`end_date`；返回 `totshare_num`、`ashare_circ_num`、`ashare_circ_limit_num`、`bshare_num`、`hshare_num` 等 |
| 限售解禁 | `ft_v1_unlock_stock_unlock`（免费版） | 参数以工具 inputSchema 为准；不可用时标注"解禁数据未核实"，不得编造解禁时间表 |
### M6 风险排查
| 数据 | 子 skill | 关键参数 |
|---|---|---|
| ⛔ 单股公告历史（立案调查、问询函、审计意见线索） | `stock-announcements-single-stock-all-periods` | **接口不存在**，且 `semantic-search-news` 也 403，**当前无任何可用数据源**。必须在报告中明确"公告与舆情数据不可用，风险排查仅基于财务与质押数据"，并降低评级置信度 |
| ⛔ 指定日期全市场公告 | `stock-announcements-all-stocks-specific-date` | **接口不存在**，同上无替代 |
| 融资融券明细（杠杆资金情绪） | `margin-trading-details` | `--page`、`--page_size`，支持 `--all` |
| 大宗交易（折溢价、接盘方线索） | `block-trades` | 无参数，返回最新列表；若需历史数据，在返回结果中按 `date` 字段过滤 |
### M7 技术面辅助
| 数据 | 子 skill | 关键参数 |
|---|---|---|
| 日/周/月/年 K 线 + MA5/10/20 | `stock-ohlcs` | `--stock 600519.SH --span DAY1 --limit 50`；span 取 DAY1/WEEK1/MONTH1/YEAR1 |
| 1 分钟分时（当日/多日走势、量价） | `stock-prices` | `--stock`、`--since TODAY/FIVE_DAYS_AGO/TRADE_DAYS_AGO(n)` |
| 大盘指数 K 线/分时（相对强弱对照） | `index-ohlcs` / `index-prices`（位于 **FTShare-market-data**，不在 kline 技能） | ⛔ **403 套餐无权限**。**基准替代**：用基准 ETF（沪深300 `510300.SH`、中证500 `510500.SH`、创业板 `159915.SZ`）通过 `stock-ohlcs` / `stock-prices` 取数计算相对强弱；ETF 也取不到才填"数据不可用"，不得用个股走势替代 |
## 变更同步清单（改接口状态、评级枚举或评分口径时必须执行）
任何一次修改都要同步检查以下五处，避免"文档改了、evals 没改"的分裂：
1. `SKILL.md`：铁律、M1—M8 接口、评分卡与评级映射
2. `references/data-sources.md`：接口状态、参数、数据层级限制、组合锚点可得性
3. `references/analyze-mode.md` / `references/recommend-mode.md`：报告模板与筛选规则
4. `references/portfolio-*.md` / `assets/matrices/*` / `assets/templates/*`：组合矩阵、阈值与模板字段
5. `evals/evals.json`：期望输出是否仍成立（尤其港股、ST、数据不足、未完成问卷四类用例）
同时更新本文件"接入状态"段的**最后复核日期**；403 状态须运行时探测，不得写成永久规则。

### M7+ 实时盘口：数据层级限制（必须如实告知用户）
**FTShare 不提供五档、Level-2、逐笔成交、逐笔委托、集合竞价明细、内外盘、龙虎榜数据**。执行 M7+ 时：
- 可用的最高层级是 **1 分钟分时**（`stock-prices`）：分钟成交量、成交额、均价，可做量价节奏、VWAP 关系、量能脉冲与尾盘/开盘窗口观察。
- **集合竞价不可得**，只能用"开盘缺口（开盘价 vs `prev_close`）+ 首 5 分钟成交量占全天比例"作为代理，输出时必须标注"代理指标"；**内外盘不可得**，只能用"上涨分钟成交额占比 / 下跌分钟成交额占比"代理，同样标注"代理"。
- 输出"执行层结论"时，数据层级必须标注为"分钟级"，字段固定为：分时强弱、开盘基调、量价关系、日内位置、尾盘信号、均价偏离、流动性、相对强弱、执行建议，并列出不可得项，**不得根据分钟数据虚构五档/内外盘/逐笔结论**。
- 用户明确需要 Level-2 或集合竞价明细时，如实说明当前数据技能不支持，建议用户补充 Level-2 数据源，不要降级编造。
## recommend 模式的股票池构建链路
```text
stock-list-all-stocks（全量代码）
→ 逐只取 stock-security-info（硬性过滤估值/流动性；原 stock-quotes-list 已 403）
→ 逐只取 pledge-detail / stock-share-chg（一票否决排查；公告与新闻接口均不可用）
→ 逐只取 stock-income/cashflow（质量评分）
```
全市场逐只分析成本高。由于 `stock-quotes-list` 已 403，先用 `stock-list-all-stocks` 按板块/代码前缀缩小到 30—50 只，再逐只用 `stock-security-info` 做估值与流动性筛选；数据调用失败或超时的股票移入观察名单并注明"数据未核实"。
## 调用纪律
1. 每个数字记录：接口名 + 查询时间（即数据截止时间），写入报告第 9 节。
2. 接口报错/超时：重试 1 次，仍失败则该项标注"数据不足"，不得用旧记忆或编造值填充。**连续 2 次失败后，该模块整体降级为定性分析，并在报告中标注"定量数据缺失"。**
3. 金额单位以接口返回为准（元/万元/亿元混用时在报告中统一换算并注明）。
4. 新闻/研报观点仅作为定性参考素材，引用时注明来源站点（source_site）与链接。

## 参数分隔符注意
FTShare 各接口参数命名不统一，调用前务必核对各子 skill SKILL.md 的执行示例：
- **财务报表类**（income/cashflow/balance/performance）：`--stock-code`（连字符）
- **股东/质押/增减持类**（holder-ten/holder-ften/holder-nums/pledge-detail/pledge-summary/share-chg）：`--stock_code`（下划线）
- **行情/K线类**（security-info/ohlcs/prices/quotes-list）：`--symbol` 或 `--stock`
- **指数类**（index-ohlcs/index-prices）：`--index`

## 港股接口映射（当前全部 403，暂不可用）
输入支持港股时，以下 FTShare 接口**实测均返回 403 套餐无权限**，需升级 API Key 后才能使用（代码格式如 `00700.HK`）：

| 数据 | 子 skill | 状态 |
|---|---|---|
| 港股公司概况 | `company-hk` | ⛔ 403 `route_not_allowed` |
| 港股估值分析 | `hk-valuatnanalyd` | ⛔ 403 |
| 港股 K 线 | `hk-candlesticks` | ⛔ 403 |
| 港股快照/行情 | `hk-view` | ⛔ 403 |
| 港股公告/研报 | 无接口 | ⛔ 无数据源 |

**处理方式**：用户请求港股时，明确告知"当前 FTShare 套餐不包含港股数据权限"，建议升级套餐或提供数据源，仅能做定性框架分析，禁止编造数字。

## 美股数据覆盖说明
当前 FTShare **无美股数据接口**。用户请求美股时：
- 明确告知用户当前数据技能不覆盖美股，无法获取行情/财务/估值数据。
- 建议用户补充数据源（如 Yahoo Finance、同花顺 iFinD、Wind 等）。
- 若用户坚持，仅能基于公开常识做定性框架分析，严禁编造任何数字，所有定量字段标注"数据不足"。

## 组合配置模块（portfolio）数据可得性

> 原则同前：先确认能取到，再设计指标；不可得一律降级并列"未核实项"。

| 锚点/数据 | 接口（以 tools/list 为准） | 频率 | 状态 | 降级/替代 |
|---|---|---|---|---|
| 宽基/行业 ETF 日线 | `stock-ohlcs`（如 510300.SH） | 日 | 可得 | 无 |
| 指数日线 | `index-ohlcs` | 日 | 403 | 用对应 ETF 代理，标注"ETF 代理" |
| 估值历史分位 | 自算（ETF 日线 + 历史 EPS） | 月 | 可算 | 样本 < 3 年标"参考性弱" |
| 申万行业估值/行情 | 申万行业日度指标（免费版） | 日 | 可得 | 申万指数 403 时用行业 ETF |
| 10Y 国债收益率 | 无直接接口 | — | **不可得** | 不输出 ERP，仅用估值分位 |
| 信用利差 | 无 | — | **不可得** | 不用于配置决策 |
| ETF 溢价/折价（IOPV） | 无 | — | **不可得** | 用"涨跌幅 vs 跟踪指数"代理并降置信度 |
| ETF 规模/份额 | 无 | — | **不可得** | 用近 20 日成交额代理流动性 |
| 组合波动/回撤/相关性 | 自算（ETF 日线 60—120 日） | 日/周 | 可得 | 样本 < 60 日标"样本不足" |

### 黄金数据可得性（实物与价格预判）

> 下表是实物黄金定价与预判的最低数据需求。状态需在实际环境用 `tools/list` 验证，不得假设可得；缺失时按降级规则处理，禁止估算。

| 数据 | 用途 | 状态 | 缺失降级 |
|---|---|---|---|
| 伦敦金现价 / 上金所 Au9999 | 实物基准价、预判起点 | 需实测 | 缺失 → 不做价格预判 |
| USDCNY | 境内金价换算 | 需实测 | 缺失 → 不输出境内到手价 |
| 美国 10Y TIPS 实际利率 | 预判核心因子 | 需实测 | 用 10Y 名义利率 − 通胀预期代理，并标注"代理" |
| 美元指数 DXY | 预判因子 | 需实测 | 该因子不给分，列入未核实项 |
| 黄金 ETF 持仓/资金流 | 预判因子 | 需实测 | 该因子不给分 |
| 央行购金 | 预判因子 | 需核实（季度） | 标注未核实，不参与打分 |
| 境内实物溢价/回购价 | 到手价与往返成本 | 需用户提供渠道报价 | 无法核实 → 不用实物表达黄金暴露 |
| 保管费/保险费 | 持有成本 | 需用户提供 | 缺失 → 按经验上限标注，不省略 |

**刷新与过期**：低频（财报/分红）季度、>120 天暂停；中频（日线/估值/成交额）每日、>5 交易日降置信度、>10 日暂停；高频（分钟）仅执行参考，隔日失效。

**组合专用一致性规则**：估值分位固定 5 年与沪深300口径；收益比较用净值口径；多源冲突以 FTShare 为主，并列两值与来源，不擅自取舍。

完整规则见 `portfolio-input.md`、`portfolio-decision.md`、`portfolio-tracking.md`。