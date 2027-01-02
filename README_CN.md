<div align="center">

<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/repo-hero-zh-dark.svg" />
    <img src="assets/repo-hero-zh-light.svg" width="100%" alt="精粹商店助手（LOL Blue Essence Shop Helper）" />
  </picture>
</p>

<p><b><a href="README.md">English</a> · 简体中文</b></p>


<p>支持 <b>腾讯道聚城 + 客户端 LCU 双通道合并（实测覆盖 1842 项）</b>、<b>内置浏览器扫码自动读取登录态与角色绑定</b>、<b>无原皮肤购买支持精粹支付的炫彩</b>、<b>按余额全选 + 购物车核对结算</b> 与 <b>战利品盲盒一键开箱</b>；纯绿色解压即用，不注入游戏进程、不改内存。</p>

<p>
  <a href="https://github.com/Menghua-ovo/lol-blue-essence-shop/releases/latest"><img height="20" src="https://img.shields.io/github/v/release/Menghua-ovo/lol-blue-essence-shop?style=flat-square&logo=github&label=Release&color=0969da&cacheSeconds=300" alt="Latest Release" /></a>
  <a href="https://github.com/Menghua-ovo/lol-blue-essence-shop/releases"><img height="20" src="https://img.shields.io/github/downloads/Menghua-ovo/lol-blue-essence-shop/total?style=flat-square&logo=github&label=Downloads&color=2ea44f&cacheSeconds=300" alt="Total Downloads" /></a>
  <a href="https://github.com/Menghua-ovo/lol-blue-essence-shop/stargazers"><img height="20" src="https://img.shields.io/github/stars/Menghua-ovo/lol-blue-essence-shop?style=flat-square&logo=github&label=Stars&color=e3b341&cacheSeconds=300" alt="GitHub Stars" /></a>
  <a href="https://github.com/Menghua-ovo/lol-blue-essence-shop/blob/main/LICENSE"><img height="20" src="https://img.shields.io/github/license/Menghua-ovo/lol-blue-essence-shop?style=flat-square&label=License&color=6e7681&cacheSeconds=300" alt="License" /></a>
</p>

<p>
  <img height="20" src="https://img.shields.io/badge/OS-Windows%2010%2F11%20x64-0078D6?style=flat-square&logo=windows&logoColor=white" alt="Windows 10/11 x64" />
  <img height="20" src="https://img.shields.io/badge/UI-PySide6%20(MIUIX)-41CD52?style=flat-square&logo=qt&logoColor=white" alt="PySide6 MIUIX" />
  <img height="20" src="https://img.shields.io/badge/Runtime-Standalone%20No%20Python%20Needed-6e7681?style=flat-square" alt="Standalone" />
</p>

<p>
  <a href="https://qm.qq.com/q/8QIkbbEARG"><img height="20" src="https://img.shields.io/badge/%E6%A2%A6%E5%8D%8E%E8%90%A4%E5%BE%8B%C2%B7%E7%8E%A9%E6%9C%BA%E4%BA%A4%E6%B5%81%E7%BE%A4-1139289736-12B7F5?style=flat-square&logo=qq&logoColor=white" alt="QQ 群：梦华萤律 · 玩机开源交流群（1139289736）" /></a>
</p>

<p>
  <a href="#下载与快速上手">下载与上手</a> ·
  <a href="#核心功能">核心功能</a> ·
  <a href="#双通道与购买机制">双通道机制</a> ·
  <a href="#项目结构与构建">项目结构与构建</a> ·
  <a href="#技术要点踩坑记录">技术要点</a> ·
  <a href="#开源协议与免责声明">免责声明</a>
</p>

</div>

---

## 下载与快速上手

### 直接下载（推荐）

👉 **[ChromaShopHelper-v2.8.5-win64.zip](https://github.com/Menghua-ovo/lol-blue-essence-shop/releases/download/v2.8.5/ChromaShopHelper-v2.8.5-win64.zip)**（ZIP 压缩包约 `28.5 MB`，解压后目录约 `70~75 MB`）

或前往 [Releases 页面](https://github.com/Menghua-ovo/lol-blue-essence-shop/releases/latest) 下载最新版本。

### 快速上手步骤

1. **完整解压**：将压缩包解压到任意普通目录（如桌面或 `D:\精粹商店助手\`；**必须整个文件夹连同 `_internal` 一起使用，不能只把 `.exe` 单独拷出来**）。
2. **登录游戏客户端**：启动英雄联盟国服客户端（WeGame 或官方启动器均可），登录账号并等待好友列表加载完成。
3. **启动工具**：双击文件夹内的 **`精粹商店助手-v2.8.5.exe`**，左上角会自动读取当前游戏 ID、等级与蓝色精粹余额。
4. **扫码登录道聚城（首次需要）**：点击右上角 **「登录」**，在内置浏览器窗口中用微信或 QQ 扫码登录道聚城（如需无原皮肤买炫彩，请确认窗口顶部显示已绑定当前大区角色，未绑定可在页面内点「立即绑定」），完成后点击 **「我已登录，抓取」** 即可自动保存凭证，**无需手动按 F12 复制任何 Cookie**。
5. **挑选商品**：按英雄 / 分类 / 皮肤 / 价格浏览筛选，勾选心仪商品（或点击底部 **「按余额全选」** 自动按低价优先凑满当前余额），点击右下角 **「加入购物车」**。
6. **核对并结算**：打开底部 **「购物车」** 核对商品明细、合计与剩余精粹（余额不足会自动标红拦截），确认无误后点 **「结算」** 并二次确认下单。
7. **战利品开箱**：若购买了「神秘 Q 版图标」（到账形态为战利品宝箱），可在买完弹窗或随时点击顶部 **「开箱」** 一键批量开启。

> **运行环境**：Windows 10 / 11 64 位 + 英雄联盟国服客户端；无需安装 Python、.NET 或 WebView2（内置登录自动调用系统自带 Edge / Chrome 内核）。详细图文级问答见随包附带的 [使用说明.txt](使用说明.txt)。

---

## 这是什么

把英雄联盟国服「蓝色精粹商店」里**所有能用蓝色精粹购买的商品**一次性完整列出来，支持多维筛选、按余额凑单、购物车批量结算与盲盒一键开箱的桌面工具。

早期同类工具已随客户端接口变更失效；本项目重新对接 **腾讯道聚城 Web 接口 + 客户端本地 LCU 双通道**，既补齐了客户端商城里根本看不到的道聚城独家商品（神秘 Q 版图标、特定图标、守卫、头衔等），又解决了连续下单卡死客户端与无原皮肤炫彩购买问题。

---

## 核心功能

### 商品覆盖（实测约 1842 项，以当期开放目录与账号状态为准）

<table>
  <thead>
    <tr>
      <th align="left">分类</th>
      <th align="left">实测数量</th>
      <th align="left">精粹档位参考</th>
      <th align="left">通道来源</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>炫彩</strong></td>
      <td>1463（其中 1405 款 2000 精粹）</td>
      <td>主流 2000，少量 10000</td>
      <td>道聚城 Web + LCU 双源互补</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><strong>英雄</strong></td>
      <td>174</td>
      <td>225 / 675 / 1575 / 2400 等</td>
      <td>LCU 客户端为主</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><strong>永恒星碑</strong></td>
      <td>179</td>
      <td>2500 / 14750</td>
      <td>LCU 客户端为主</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><strong>神秘 Q 版图标</strong></td>
      <td><strong>13</strong>（限购 1，盲盒宝箱）</td>
      <td>2500 精粹（LCU 目录无此项）</td>
      <td>道聚城独家</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><strong>图标</strong></td>
      <td><strong>2</strong>（小恶魔崔丝塔娜、男爵帽魄罗）</td>
      <td>2000 / 2500 精粹</td>
      <td>道聚城独家</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><strong>其他</strong></td>
      <td>11（守卫、符文页、旗帜、头衔）</td>
      <td>6000 / 6300 / 250000</td>
      <td>道聚城独家</td>
    </tr>
  </tbody>
</table>

### 浏览、预览与凑单

- **四维分组与筛选**：支持按英雄（默认）/ 按分类 / 按皮肤 / 按价格四维分组，支持价格档位一键筛选、关键词搜索（英雄名 / 皮肤名 / 炫彩名）与「只看可购买 / 只看未拥有」过滤；三态级联勾选并在组头实时汇总条数与总价。
- **按余额全选**：一键按低价优先勾选当前精粹余额买得起的未拥有商品（自动扣除购物车内已选金额，绝不超支）。
- **本地原画大图预览**：右侧预览该炫彩专属立绘（`chromaPath`）、英雄基础原画或头像，列表行内展示主配色圆角色块，资源直接取自本地客户端，零外网图片依赖。

### 购物车、安全结算与一键开箱

- **购物车与双重防呆**：支持跨分类加购、修改单品数量（限购品自动锁定 1 件）、三种方式删单品及一键清空；底部实时计算合计、余额与差额，余额不足硬拦截，结算前二次弹窗列出明细确认。
- **战利品盲盒开箱**：道聚城购入的「神秘 Q 版图标」在游戏内实为 `NOT_REDEEMABLE` 宝箱（如 `CHEST_372`），点击顶部 **「开箱」** 即可自动调用 `POST /lol-loot/v1/recipes/{id}_OPEN/craft` 批量开启为永久图标。
- **内置诊断与崩溃留痕**：顶部 **「诊断」** 按钮可实时检查双通道连接状态，并一键打开 `%LOCALAPPDATA%\ChromaShopHelper` 日志目录（内置主线程、子线程与 `faulthandler` 三层崩溃日志守护）。

---

## 双通道与购买机制

```
腾讯道聚城 Web 商城（主购买与独家商品通道）
  ├─ 覆盖 LCU 目录没有的 13 款神秘 Q 版图标、特定图标、守卫、头衔
  ├─ Web 接口下单不占用 LCU purchase 服务，无连续下单卡死问题（遇「系统繁忙」自动递增退避重试）
  └─ 不校验前置原皮肤：只要道聚城配了精粹价且账号已绑定大区角色，无原皮肤炫彩也能直接买

LCU 客户端本地接口（目录互补、原画余额与自动保底通道）
  ├─ 提供客户端精粹价炫彩、英雄、永恒星碑、召唤师精粹余额与本地高清立绘
  ├─ 与道聚城 UUID 清单组成「双源已拥有联判」（解决微信区道聚城清单偶发返回空的问题，买完即刻刷新）
  └─ 保底下单：道聚城不支持精粹支付或未绑角色时自动回退客户端下单
```

- **只买蓝色精粹商品**：同一商品若在道聚城仅标点券而在 LCU 标 2000 蓝色精粹，自动走 LCU 蓝色精粹通道，**绝不消耗点券**。
- **安全重连策略（不乱杀客户端）**：自 `v2.8.0+` 起废除了早期“每 8 笔主动重启客户端 Ux”的做法；仅当单笔 LCU 下单确实发生 RPC/断连异常时，先**原地重试 2 次（不碰客户端）** → 仍失败优先尝试**免杀重连** → 确需重启 `LeagueClientUx` 时受 **90 秒冷却与单批最多 3 次上限 + 进程年龄保护** 约束，彻底避免误杀或拖死客户端。

---

## 界面与快捷键

- **界面**：Qt 原生窗口（PySide6），MIUIX 视觉风格，固定 `1280×720`。
- **快捷键**：`F5` 后台异步刷新拥有状态与余额（不卡界面） · `Ctrl+F` 聚焦搜索框。

---

## 项目结构与构建

### 项目结构

```
lol-blue-essence-shop/
├── main.py                 程序入口（含主线程/子线程/C 层三路崩溃日志守护）
├── build_release.py        一键版本号同步、PyInstaller 打包、瘦身与归档脚本
├── slim.py                 打包后体积精简脚本（约 110 MB → 70~75 MB）
├── 使用说明.txt            面向普通用户的详细步骤与常见问题说明书（随包分发）
├── ui/
│   ├── main_window.py      Qt 主窗口（浏览、筛选、预览、按余额全选、诊断）
│   ├── cart.py             购物车与结算确认窗口
│   └── login_dialog.py     道聚城内置登录、大区识别与角色绑定检测窗口
├── core/
│   ├── lcu.py              LCU 连接层（发现端口令牌、鉴权、HTTP、库存、安全重连）
│   ├── catalog.py          LCU 商城目录构建（含拥有状态与本地原画读取）
│   ├── purchase.py         LCU 购买请求封装与降级重试
│   ├── daoju.py            道聚城接口（商品库解析、下单、hash33/p_tk 计算）
│   ├── market.py           道聚城 + LCU 双通道合并与双源已拥有状态联判
│   ├── purchase_dao.py     双通道顺序下单分流、道聚城退避重试与 LCU 保底控制
│   ├── loot.py             LCU 战利品宝箱一键开启
│   ├── login.py            登录态管理、Cookie 与 roleid 提取
│   └── embed_browser.py    调用系统自带 Edge/Chrome 调试端口的内嵌扫码登录支持
├── assets/
│   ├── goods.json.gz       内置压缩商品库（约 0.87 MB）
│   └── app.ico / app.png   应用图标资源
├── docs/                   界面预览截图
└── requirements.txt        Python 依赖清单
```

### 从源码运行

```bash
pip install -r requirements.txt
python main.py
```

### 一键打包发布（推荐）

```bash
pip install pyinstaller
python build_release.py 2.8.5
```

`build_release.py` 会自动同步版本号、调用 PyInstaller（`--onedir --windowed --collect-all websocket --hidden-import psutil` 并剔除无用重型模块）、执行 `slim.py` 剔除 `opengl32sw.dll` / 多余语言包 / `cryptography` 等冗余文件（解压目录从约 `110 MB` 精简至 `70~75 MB`），最终生成带版本号的 `精粹商店助手-v<版本>.exe` 与 `ChromaShopHelper-v<版本>-win64.zip`（约 `28.5 MB`）。

---

## 技术要点（踩坑记录）

<table>
  <thead>
    <tr>
      <th align="left">问题</th>
      <th align="left">实测结论与处理方案</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>LCU 连续下单偶发无响应</td>
      <td>LCU <code>purchase</code> 服务高压下易假死；优先走道聚城 Web 接口分流，LCU 保底单笔异常时先原地重试 2 次 + 免杀重连，确需重启 Ux 受 90s 冷却与单批 3 次上限保护</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td>无原皮肤炫彩怎么买</td>
      <td>客户端商城会隐藏且接口拒单（<code>purchase.summonerMissingRequiredItems</code>）；道聚城 Web 接口不校验前置原皮，绑定大区角色后可直接用精粹购入（游戏内获得原皮后即可使用）</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td>道聚城商品库与价格字段</td>
      <td><code>_service=goods.hs.res</code> 拉取 <code>tblolGoods.json</code>（4787 商品）；<code>sPriceInfo.sJbPriceInfo.iPrice</code> 为蓝色精粹价，<code>sDqPriceInfo.iPrice</code> 为点券价</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><code>p_tk</code> 与微信 / QQ 登录态</td>
      <td><code>p_tk = hash33(access_token.substr(22,10))</code>；<code>acctype=wx</code> 与 <code>acctype=qc</code> 必须原样透传，混用会报「微信登录态校验失败」</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><code>role.bind_list</code> 风控与微信区空清单</td>
      <td>非浏览器直调易受风控，改为内置浏览器页面内读取绑定角色；已拥有状态采用「道聚城 UUID 清单 + 客户端库存」双源联判，买完 2~3 秒快速刷新</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td>买完盲盒没看到新图标</td>
      <td>购入的是战利品宝箱，需调用 <code>POST /lol-loot/v1/recipes/{id}_OPEN/craft</code>（请求体为字符串数组 <code>["CHEST_xxx"]</code>）开启后才变为图标</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><code>POST /lol-purchase-widget/v2/purchaseItems</code> 报 400/500</td>
      <td><code>purchaseCurrencyInfo</code> 字段必须命名为 <strong><code>price</code></strong>（写 <code>cost</code> 会报 <code>purchase.itemOrder.cost.required</code>）</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td>Qt 线程安全与打包形式</td>
      <td><code>QPixmap</code> 仅限 GUI 主线程创建（后台线程通过 Signal 传原始字节）；单文件 <code>--onefile</code> 易触发临时解压异常，统一采用 <code>--onedir</code> 文件夹分发</td>
    </tr>
  </tbody>
</table>

---

## 反馈与交流

- **作者**：GitHub [**@Menghua-ovo**](https://github.com/Menghua-ovo) / 酷安 [**@使一颗心免于哀伤_**](https://www.coolapk.com/u/2890594)
- **BUG 反馈**：提交 [GitHub Issue](https://github.com/Menghua-ovo/lol-blue-essence-shop/issues) 或联系 QQ `1252529672`（闪退或异常请点顶部「诊断 → 打开日志文件夹」附带 `crash.log`）。
- **开源交流群**：QQ 群 [**梦华萤律 · 玩机开源交流群（Project MHT）**](https://qm.qq.com/q/8QIkbbEARG)（群号 `1139289736`）— 作者维护的多项目开源与折腾交流群，欢迎交流工具体验与反馈建议。

---

## 开源协议与免责声明

- 本工具通过英雄联盟客户端**本地 LCU 接口**与**腾讯道聚城公开 Web 接口**执行操作，等价于用户在客户端或网页商城内的手动点击；**不注入游戏进程、不读写游戏内存、不伪造登录凭证**。
- 所有购买均消耗**用户本人账号内的蓝色精粹**，游戏内精粹消费不可撤销、无法退款，点击「结算」前请务必核对购物车明细与合计金额。
- 本项目完全免费并基于 [MIT License](LICENSE) 按「原样（AS-IS）」开源，不附带任何明示或暗示担保；**请勿在任何第三方渠道付费购买谨防受骗**，使用本自动化工具产生的一切风险与后果均由使用者自行承担。

---

**如果这个工具帮到了你，欢迎点个 Star ⭐**
