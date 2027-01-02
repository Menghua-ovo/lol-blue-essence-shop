<div align="center">

<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/repo-hero-en-dark.svg" />
    <img src="assets/repo-hero-en-light.svg" width="100%" alt="LOL Blue Essence Shop Helper" />
  </picture>
</p>

<p><b>English · <a href="README_CN.md">简体中文</a></b></p>


<p>Combines <b>Tencent Daojucity Web + local LCU Client dual channels (~1,842 items verified)</b>, <b>embedded browser QR login &amp; role binding</b>, <b>buying BE chromas without owning base skins</b>, <b>auto-select by balance + cart checkout</b>, and <b>one-click mystery chibi icon chest opening</b>. Portable Windows app—no Python required, zero game injection, zero memory modification.</p>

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
  <a href="https://qm.qq.com/q/8QIkbbEARG"><img height="20" src="https://img.shields.io/badge/Project%20MHT%20QQ%20Community-1139289736-12B7F5?style=flat-square&logo=qq&logoColor=white" alt="QQ Community: Project MHT (1139289736)" /></a>
</p>

<p>
  <a href="#download--quick-start">Quick Start</a> ·
  <a href="#key-features">Features</a> ·
  <a href="#dual-channel-architecture">Dual-Channel</a> ·
  <a href="#project-layout--building">Build</a> ·
  <a href="#technical-notes">Technical Notes</a> ·
  <a href="#feedback-license--disclaimer">Disclaimer</a>
</p>

</div>

---

## Download & Quick Start

👉 **[ChromaShopHelper-v2.8.5-win64.zip](https://github.com/Menghua-ovo/lol-blue-essence-shop/releases/download/v2.8.5/ChromaShopHelper-v2.8.5-win64.zip)** (~`28.5 MB` ZIP, ~`70–75 MB` extracted) or browse [Latest Releases](https://github.com/Menghua-ovo/lol-blue-essence-shop/releases/latest).

1. **Extract the entire folder** (keep `_internal/` alongside the `.exe`; do not copy only the `.exe`).
2. **Sign in to League of Legends CN Client** (WeGame or official launcher) and wait until your friends list loads.
3. **Launch `精粹商店助手-v2.8.5.exe`**: summoner ID, level, and Blue Essence balance load automatically from LCU.
4. **QR Login to Daojucity (first time)**: Click **Login**, scan via WeChat/QQ in the embedded Edge/Chrome window (bind your server role if buying chromas without base skins), then click **Capture Login**—no manual F12 cookie copying needed.
5. **Browse & Select**: Filter by champion / category / skin / price, check desired items (or click **Select by Balance** to auto-fill cheapest unowned items within budget), and add to **Cart**.
6. **Verify & Checkout**: Review total cost and remaining BE (over-budget checkout is hard-blocked), then confirm purchase.
7. **Open Loot Chests**: Click **Open Chests** anytime to batch-open purchased Mystery Chibi Icon chests into permanent icons.

> **Requirements**: Windows 10/11 x64 + League of Legends CN Client. No Python, .NET, or extra WebView2 installer required. See bundled [使用说明.txt](使用说明.txt) for Chinese FAQ.

---

## Key Features

### Verified Catalog Coverage (~1,842 BE Items)

<table>
  <thead>
    <tr>
      <th align="left">Category</th>
      <th align="left">Verified Count</th>
      <th align="left">BE Price Tiers</th>
      <th align="left">Source Channel</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Chromas</strong></td>
      <td>1,463 (1,405 at 2,000 BE)</td>
      <td>Mostly 2,000 / some 10,000</td>
      <td>Daojucity Web + LCU</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><strong>Champions</strong></td>
      <td>174</td>
      <td>225 / 675 / 1,575 / 2,400+</td>
      <td>LCU Client</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><strong>Eternals</strong></td>
      <td>179</td>
      <td>2,500 / 14,750</td>
      <td>LCU Client</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><strong>Mystery Chibi Icons</strong></td>
      <td><strong>13</strong> (limit 1, loot chest)</td>
      <td>2,500 BE (hidden in LCU)</td>
      <td>Daojucity Exclusive</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><strong>Icons</strong></td>
      <td><strong>2</strong> (Little Devil Tristana, Baron Hat Poro)</td>
      <td>2,000 / 2,500 BE</td>
      <td>Daojucity Exclusive</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><strong>Other</strong></td>
      <td>11 (wards, rune pages, banners, titles)</td>
      <td>6,000 / 6,300 / 250,000</td>
      <td>Daojucity Exclusive</td>
    </tr>
  </tbody>
</table>

- **4D Grouping & Local Artwork Preview**: Group by Champion / Category / Skin / Price, filter by price tier or unowned status, preview local client chroma artwork (`chromaPath`) and dominant color swatches with zero external image traffic.
- **Safe Cart, Checkout & Loot Opening**: Enforces quantity limits, blocks over-budget orders, never spends RP (BE-only guard), batch-crafts `NOT_REDEEMABLE` chests via `POST /lol-loot/v1/recipes/{id}_OPEN/craft`, and logs crashes to `%LOCALAPPDATA%\ChromaShopHelper`.
- **Shortcuts**: `F5` async refresh · `Ctrl+F` search focus · Fixed `1280×720` PySide6 MIUIX-styled window.

---

## Dual-Channel Architecture

```
Tencent Daojucity Web Store (Primary Checkout & Exclusive Catalog)
  ├─ Covers 13 Mystery Chibi Icons, exclusive icons, wards, and titles absent from LCU
  ├─ Avoids LCU purchase-service lockups (exponential backoff on transient busy errors)
  └─ Allows buying BE chromas without owning the base skin once server role is bound

Local LCU Client API (Catalog Complement, Artwork, Balance & Fallback)
  ├─ Supplies LCU BE chromas, champions, Eternals, BE balance, and local HD artwork
  ├─ Dual-source ownership union with Daojucity UUID list (fixes empty WeChat-server lists)
  └─ Automatic fallback checkout when an item is BE-priced only in LCU
```

- **Safe Reconnect (`v2.8.0+`)**: Never blindly kills `LeagueClientUx`. On single-order LCU RPC failure: retries in place twice → non-destructive reconnect → only restarts Ux if strictly needed under a 90s cooldown, max-3-per-batch cap, and process-age guard.

---

## Project Layout & Building

```
lol-blue-essence-shop/
├── main.py                 Entry point + 3-layer crash logger (main/worker/faulthandler)
├── build_release.py        Version sync, PyInstaller --onedir build, slimming & zipping
├── slim.py                 Post-build trimmer (~110 MB -> ~70-75 MB)
├── ui/                     PySide6 main window, cart & embedded Daojucity login dialog
├── core/                   LCU client, catalog, Daojucity API, dual-source market & loot opener
├── assets/                 Compressed catalog (goods.json.gz) & app icons
└── requirements.txt
```

```bash
# Run from source
pip install -r requirements.txt
python main.py

# Build portable Windows release ZIP
pip install pyinstaller
python build_release.py 2.8.5
```

---

## Technical Notes

<table>
  <thead>
    <tr>
      <th align="left">Topic</th>
      <th align="left">Verified Finding &amp; Handling</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>LCU batch order freezes</td>
      <td>Offload primary checkout to Daojucity Web; LCU fallback uses 2× in-place retry + safe cooldown reconnect</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td>Chromas without base skin</td>
      <td>LCU rejects with <code>purchase.summonerMissingRequiredItems</code>; Daojucity Web permits BE purchase once server role is bound</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td>Daojucity catalog &amp; prices</td>
      <td><code>_service=goods.hs.res</code> fetches <code>tblolGoods.json</code> (4,787 items); <code>sJbPriceInfo.iPrice</code> = BE, <code>sDqPriceInfo.iPrice</code> = RP</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td><code>p_tk</code> &amp; WeChat/QQ tokens</td>
      <td><code>p_tk = hash33(access_token.substr(22,10))</code>; preserve <code>acctype=wx</code> vs <code>acctype=qc</code> strictly</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td>Loot chest redemption</td>
      <td><code>POST /lol-loot/v1/recipes/{id}_OPEN/craft</code> with JSON array <code>["CHEST_xxx"]</code></td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td>LCU <code>purchaseItems</code> 400/500</td>
      <td><code>purchaseCurrencyInfo</code> key must be <code>price</code> (not <code>cost</code>)</td>
    </tr>
  </tbody>
  <tbody>
    <tr>
      <td>Qt thread safety &amp; packaging</td>
      <td>Construct <code>QPixmap</code> only on GUI thread; ship <code>--onedir</code> to avoid <code>--onefile</code> temp extraction failures</td>
    </tr>
  </tbody>
</table>

---

## Feedback, License & Disclaimer

- **Maintainer**: GitHub [**@Menghua-ovo**](https://github.com/Menghua-ovo) / Coolapk [**@使一颗心免于哀伤_**](https://www.coolapk.com/u/2890594) · Issues: [GitHub Issues](https://github.com/Menghua-ovo/lol-blue-essence-shop/issues) (attach `crash.log` via Diagnostics → Open Log Folder).
- **Community**: QQ Group [**Project MHT · Menghua Modding Community**](https://qm.qq.com/q/8QIkbbEARG) (`1139289736`) — multi-project open-source & modding community maintained by the author.
- Uses only official local **LCU** and public **Tencent Daojucity Web** endpoints; zero process injection, zero memory access, zero forged credentials. All BE purchases are irreversible—review your cart carefully before checkout.
- Free and open-source **"AS-IS"** under the [MIT License](LICENSE). Never pay third parties for this tool.
