# 精粹商店助手

> 英雄联盟国服「蓝色精粹商店」批量购买工具
>
> 作者：Github@menghua-ovo　·　BUG 反馈 QQ：1252529672　·　**本软件免费，请勿用于商业用途**

---

## 下载

**直接下载（推荐）**

👉 **[ChromaShopHelper-v2.7.0-win64.zip](https://github.com/Menghua-ovo/lol-blue-essence-shop/releases/download/v2.7.0/ChromaShopHelper-v2.7.0-win64.zip)** （28.5 MB）

或前往 [Releases 页面](https://github.com/Menghua-ovo/lol-blue-essence-shop/releases) 下载最新版。

**使用步骤**

1. 解压 `ChromaShopHelper-v2.7.0-win64.zip`（**必须整个文件夹一起用，不能只拷 exe**）
2. 启动英雄联盟客户端并登录
3. 双击 `精粹商店助手.exe`
4. 首次点右上角 **「登录」**，在弹出的窗口里扫码登录道聚城（微信 / QQ 均可），
   登录成功后会自动读取，**无需手动复制 Cookie**
5. 勾选商品 → 先点「预演」核对金额 → 取消预演模式 → 点「购买」

> 环境要求：Windows 10 / 11 64 位，无需安装 Python、.NET、WebView2。
> 内置登录窗口使用系统自带 Edge（Win10/11 均自带）。

---

## 这是什么

把国服蓝色精粹商店里**能用蓝色精粹买的东西全都列出来**，支持筛选、批量下单、盲盒开箱的桌面工具。

原版《炫彩收集者》已因客户端接口变更失效。本项目重新对接 **LCU + 腾讯道聚城双通道**，
覆盖客户端商城看不到的商品（神秘Q版图标、图标、守卫、头衔等）。

---

## 功能

### 商品覆盖（实测 1842 项）

| 分类 | 数量 | 来源 |
|---|---|---|
| **炫彩** | 1463（其中 1405 个 2000 精粹）| LCU 为主 |
| **英雄** | 174 | LCU |
| **永恒星碑** | 179 | LCU |
| **神秘Q版图标** | **13**（2500 精粹，LCU 拿不到）| 道聚城 |
| **图标** | **2**（小恶魔崔丝塔娜、男爵帽魄罗）| 道聚城 |
| **其他** | 11（守卫 6000、符文页 6300、旗帜/头衔 250000）| 道聚城 |

**双通道设计**：

```
LCU 客户端商城（主）
  ├─ 全量炫彩（2000 精粹，客户端才是这个真实价）
  ├─ 英雄、永恒星碑
  └─ 已拥有状态、英雄中文名、皮肤原画、精粹余额

道聚城 腾讯商城（补充）
  ├─ 神秘Q版图标 13 个（LCU 商店目录里根本没有）
  ├─ 图标、守卫、头衔、旗帜
  └─ 走 Web 接口购买，不会卡死客户端
```

> 同名商品以 LCU 为准：同一个炫彩在道聚城标「2000 点券」，
> 在 LCU 标「2000 精粹」，软件显示和购买都以精粹价走 LCU。

### 购买

- **购物车**：勾选商品加入购物车，可在购物车里改数量、单独删除、清空
- **结算前确认**：显示合计、余额、差额，余额不足会拦截
- 二次确认弹窗：列出全部条目、合计、购买后余额；余额不足标红禁用
- 中文错误提示：已拥有 / 精粹不足 / 余额不足 / 系统繁忙 / 不支持该支付
- **自动重试**：道聚城限流（「系统繁忙」）用递增退避重试最多 5 次
- **断连自恢复**：LCU 通道每 8 笔主动重启界面进程防止僵死
- **炫彩没有原皮也能买**（实测服务端只校验余额，不拦前置条件）

### 开箱（关键）

道聚城买到的「神秘Q版图标」其实是**宝箱**，买完只进战利品，
状态 `NOT_REDEEMABLE`，**必须开启才会变成图标**。

```
买「神秘Q版图标-班德尔城」 2500精粹 → 得到 CHEST_372
        ↓ 点「开箱」
POST /lol-loot/v1/recipes/CHEST_372_OPEN/craft?repeat=1
        body: ["CHEST_372"]
        ↓
得到「可爱崔丝塔娜 图标」
```

- 顶部 **「开箱」** 按钮：一键开启战利品里所有宝箱
- 买完盲盒会**自动弹窗**问「要不要立即开箱」

### 浏览

- 四种分组：按英雄（默认）/ 按分类 / 按皮肤 / 按价格
- 价格档位一键筛选（225 / 675 / 1575 / 2000 / 2500 / 10000 …）
- 搜索英雄名 / 皮肤名 / 炫彩名
- 只看可购买 / 只看未拥有
- 三态级联勾选，组头显示条数与总价

### 预览

- 右侧大图预览，炫彩显示**该炫彩自己的立绘**（chromaPath）
- 英雄显示基础皮肤原画，星碑显示英雄头像
- 图片全部来自客户端本地资源，不依赖外网
- 列表行内显示主配色**纯色圆角色块**

---

## 界面

- Qt 原生窗口（PySide6），固定 1280×720，不可缩放，无最大化
- MIUIX 风格；启动弹窗声明作者与反馈；右下角常驻反馈与免费声明

---

## 使用方法

1. 启动英雄联盟客户端并登录
2. 双击 `精粹商店助手.exe`
3. 首次使用点右上角 **「登录」**，在浏览器里登录道聚城（微信/QQ 均可），
   把 `document.cookie` 粘贴到引导页提交
4. 之后启动会自动使用上次登录

> **必须整个文件夹一起使用**，不能只拷 exe。

---

## 快捷键

| 按键 | 功能 |
|---|---|
| `F5` | 刷新数据 |
| `Ctrl+F` | 聚焦搜索框 |

---

## 运行环境

- Windows 10 / 11 64 位
- 英雄联盟国服客户端
- 无需安装 Python / .NET / WebView2

---

## 项目结构

```
精粹商店助手/
├── main.py                 程序入口
├── ui/main_window.py       Qt 主窗口
├── core/
│   ├── lcu.py              LCU 连接层（发现端口令牌、鉴权、HTTP、库存）
│   ├── catalog.py          LCU 商城目录构建（含拥有状态、原画）
│   ├── purchase.py         LCU 购买引擎（分批 + 断连重启）
│   ├── daoju.py            道聚城接口（商品库、购买、hash33/p_tk）
│   ├── market.py           双通道合并（LCU 为主 + 道聚城补充）
│   ├── purchase_dao.py     双通道购买分流（道聚城 / LCU）
│   ├── loot.py             LCU 战利品开箱
│   └── login.py            内置登录（Edge app 模式，自动抓 Cookie + roleid）
├── assets/
│   ├── goods.json.gz       内置商品库（0.87MB，压缩后）
│   └── app.ico
├── docs/                   截图
├── slim.py                 打包后精简脚本（110MB → 68MB）
└── requirements.txt
```

---

## 从源码运行

```bash
pip install -r requirements.txt
python main.py
```

## 自行打包

```bash
pip install pyinstaller
pyinstaller --noconfirm --onedir --windowed \
  --name "精粹商店助手" --icon "assets/app.ico" --add-data "assets;assets" \
  --exclude-module tkinter --exclude-module numpy --exclude-module pandas \
  --exclude-module matplotlib --exclude-module PIL --exclude-module webview \
  --noupx main.py
python slim.py      # 删掉用不到的大文件，110MB → 70MB
```

---

## 技术要点（踩坑记录）

| 问题 | 结论 |
|---|---|
| LCU 买 8 个后卡住 | LCU purchase 服务会僵死（端口还监听但不响应），只能重启 Ux。改为每 8 笔主动重启 |
| 道聚城商品库怎么拿 | `_service=goods.hs.res` 返回 `sfilePath`，下载 7.9MB 的 `tblolGoods.json`（4787 商品）|
| 道聚城价格字段 | `sPriceInfo.sJbPriceInfo.iPrice` = 蓝色精粹；`sDqPriceInfo.iPrice` = 点券 |
| `p_tk` 怎么算 | `hash33(access_token.substr(22,10))`，hash33 是 QQ 经典 g_tk 算法 |
| 微信 / QQ 登录区别 | `acctype=wx` vs `acctype=qc`，**必须原样传递**，qc 当 wx 会报「微信登录态校验失败」|
| `role.bind_list` 调不通 | 对非浏览器请求有风控。改用浏览器内 `<script>`(JSONP) 调，拿 roleid |
| 大区怎么确定 | 扫 `app.player.own_items&area=1..20`，取条目最多的（全区数据量差异巨大）|
| 买盲盒后图标没到 | 买到的是宝箱，必须 `/lol-loot/v1/recipes/{id}_OPEN/craft` 开启，body 是**字符串数组** |
| 没原皮能不能买炫彩 | 能。客户端日志显示只报 `purchase.notEnoughCurrency`，不校验前置皮肤/英雄 |
| `POST /lol-purchase-widget/v2/purchaseItems` 500 | `purchaseCurrencyInfo` 必须带 **`price`**（不是 `cost`）|
| QPixmap 不显示 | 只能在 GUI 线程创建；工作线程用信号抛字节回主线程 |
| 单文件打包报临时目录错误 | 改用 `--onedir` |

---

## 体积优化

原始 110 MB → **70 MB**（`slim.py`）：

| 删除项 | 省 |
|---|---|
| `opengl32sw.dll`（软件 OpenGL 兜底，有显卡用不到）| 19.7 MB |
| `cryptography`（urllib3 的 pyopenssl 后端带进来的）| 9.8 MB |
| `translations` 语言包（只留中文）| 6.8 MB |
| `Qt6Network.dll` / `Qt6Svg.dll`（不用）| 2.3 MB |
| 多余 imageformats 插件 | 1.6 MB |

---

## 免责声明

- 通过客户端**本地 LCU 接口**与**腾讯道聚城 Web 接口**操作，等价于用户在客户端/商城里的手动点击
- 不注入、不改内存、不伪造登录
- 所有操作使用**用户自己的蓝色精粹**，扣费不可逆，请务必先用「预演模式」核对
- 自动化脚本，**使用风险自负**
- 本项目仅供学习交流，**完全免费，请勿用于商业用途，请勿倒卖**

---

**如果这个工具帮到了你，欢迎点个 Star。**
