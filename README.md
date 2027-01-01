<p align="center">
  <img src="docs/assets/readme-header.svg" width="520" alt="MT 与 cMT 触摸屏工程双向换型">
</p>

<h1 align="center">WEINTEK-MCP</h1>

<p align="center">
  <strong>让 AI 读懂威纶通触摸屏工程，在 MT 与 cMT 之间转换并核对差异</strong><br>
  EasyBuilder Pro · MT <code>.emtp</code> ↔ cMT <code>.cmtp</code> · MCP stdio
</p>

<p align="center">
  <a href="https://github.com/AMXZzzz/WEINTEK-MCP/releases/tag/v0.1.0"><img src="docs/assets/readme-checks.svg" alt="v0.1.0 · 本机测试 29 项通过 · 81 个工具 · Windows x64"></a>
</p>

<p align="center">
  <a href="https://github.com/AMXZzzz/WEINTEK-MCP/releases/download/v0.1.0/WEINTEK-MCP-v0.1.0.zip"><strong>下载源码安装包</strong></a> ·
  <a href="https://github.com/AMXZzzz/WEINTEK-MCP/releases/download/v0.1.0/MT-cMT-Role-1.0.1.zip">三角色 Demo</a> ·
  <a href="https://github.com/AMXZzzz/WEINTEK-MCP/releases/download/v0.1.0/SHA256SUMS.txt">SHA-256</a> ·
  <a href="https://github.com/AMXZzzz/WEINTEK-MCP/releases/tag/v0.1.0">正式发布</a> ·
  <a href="CHANGELOG.md">更新日志</a>
</p>

**已经装好，想直接换型？** 将一个可编辑工程拖到 [Convert-Project.cmd](Convert-Project.cmd)。工具自动选择同分辨率的目标机型，在原件旁新建目录，生成可编辑副本、`CHECK.md` 和 `report.json`。无需配套索引，重复转换会自动加序号。

**[让 AI 安装](#让-ai-自主安装)** · [手动安装](#快速安装) · [试用 Demo](#先用-demo-试一次) · [对话示例](#对话示例) · [支持的机型](#支持的机型) · [工具索引](#工具索引)

## 能力范围

| 交给 AI 的任务 | 得到什么 |
| --- | --- |
| 判断一份工程能否换型 | 只读检查机型、分辨率、窗口和元件，列出不兼容项。 |
| [整工程换型](#整工程换型) | 在 6 种横竖屏尺寸内同尺寸转换，保留窗口编号、宏、权限、通信、报警、配方及系统设置，按目标机型调整已适配的属性。 |
| [核对另存差异](#核对另存差异) | 定位发生变化的业务窗口、系统窗口、宏序号和取样设置。可加入同机型另存件作对照。 |
| [只迁移画面](#只迁移画面) | 从 MT 元件数据生成 cMT 画面，或从 cMT 工程导出 MT 元件包。适合已有目标工程、只需要复用部分页面的场景。 |
| [试用角色登录](examples/mt_role_login/README.md) | 导出带自动运行、手动操作、工艺参数和系统设置的独立 MT 示例，包含中文注释宏、切换角色、改密和空闲注销。 |

> **机型与版本**　整工程换型保留源文件版本。v0.1.0 暂不支持自由升降 EasyBuilder Pro 工程版本或跨分辨率整工程换型。首次安装需要联网，转换可在本机离线完成。

## 让 AI 自主安装

把下面一段发给能在 Windows 本机执行命令、配置 MCP 的 AI 助手。

```text
请为当前客户端安装 WEINTEK-MCP v0.1.0，使用 stdio，服务名 weintek。
先检查 Git、Python 3.11+、.NET 10 或 11 SDK 和 .NET 10 Desktop Runtime。
从 https://github.com/AMXZzzz/WEINTEK-MCP/releases/tag/v0.1.0
下载 WEINTEK-MCP-v0.1.0.zip 和 SHA256SUMS.txt，核对 SHA-256 后解压到独立目录。
在含 install.ps1 的目录运行 .\install.ps1 -Minimal，再运行 .\WEINTEK-MCP.cmd status。
检查 tools 是否为 81、codec 是否为 true、mtError 是否为空，报告识别到的 EBPro 路径。
使用生成的 .codex/config.toml 或 weintek.local.json 接入当前客户端。
先备份已有配置，只合并 weintek，同名配置有冲突时先问我。
重新加载后调用 wt_status，再用 wt_convert_project 预检安装目录内的
examples/mt_role_login/Login.emtp。传入绝对路径，省略 dest。
报告目标机型、窗口数、元件数和宏数量。不打开编辑器，不连接设备，不操作现场工程。
```

## 快速安装

需要 Windows x64、Git、Python 3.11 或更新版、.NET 10 或 11 SDK、.NET 10 Desktop Runtime。编译、模拟和使用原厂模板需要另行安装 EasyBuilder Pro。测试环境使用 V6.10.02.421s。

下载[源码安装包](https://github.com/AMXZzzz/WEINTEK-MCP/releases/download/v0.1.0/WEINTEK-MCP-v0.1.0.zip)并解压，在含 `install.ps1` 的目录执行下面最后两条命令。也可直接用 Git 安装正式版。

```powershell
git clone --branch v0.1.0 https://github.com/AMXZzzz/WEINTEK-MCP.git
Set-Location WEINTEK-MCP
.\install.ps1 -Minimal
.\WEINTEK-MCP.cmd status
```

安装脚本拉取固定版本的上游代码，在项目内创建虚拟环境并构建 MT 后端。需要 OCR 等可选依赖时运行 `.\install.ps1`。自定义解释器用 `-Python` 指定绝对路径。若未识别编辑器，可设置 `EBPRO_HOME` 指向安装目录。

### 连接客户端

| 客户端 | 安装后如何接入 |
| --- | --- |
| Codex | 在项目中使用生成的 `.codex/config.toml`。合并到已有配置时只复制 `[mcp_servers.weintek]` 段。 |
| 其他支持 stdio 的客户端 | 从 `weintek.local.json` 复制 `mcpServers` 下的 `weintek` 项，保留生成的绝对路径和启动参数。 |

重新加载服务后让 AI 调用 `wt_status`。正常应列出 **7 个本地工具、14 个 MT 工具和 60 个 cMT 工具**。安装脚本只生成项目内配置。如已有配置不同，会保留原文件并输出 `.new` 供比较。

## 先用 Demo 试一次

只想看触摸屏效果时，下载[三角色 Demo 1.0.1](https://github.com/AMXZzzz/WEINTEK-MCP/releases/download/v0.1.0/MT-cMT-Role-1.0.1.zip)，解压后用 EasyBuilder Pro 打开 `MT/Screen.emtp` 或 `cMT/Screen.cmtp`，选择离线模拟。这个步骤无需安装 MCP。

| 演示角色 | 演示密码 | 可验证的操作 |
| --- | --- | --- |
| 操作员 | `1111` | 自动启动。停止后进入手动页，点动应被拒绝。 |
| 技术员 | `2222` | 手动点动、修改工艺参数。系统设置仍受限。 |
| 管理员 | `3333` | 修改系统设置。空闲约 1 分钟后权限退出，注销和改密按钮隐藏。 |

示例仅使用本机地址。请勿在生产环境沿用演示密码。一般安全模式在 cMT 上的支持需按目标机型与固件确认，详见[模板说明](examples/mt_role_login/README.md)。

**验证 MCP 是否接通**　安装包内已带 MT 示例。把这句话发给 AI。

> 用 weintek 只读预检安装目录的 examples/mt_role_login/Login.emtp，告诉我能转成哪款 cMT，有多少业务窗口、元件和宏。不要生成文件。

预期目标为 **cMT2105X**，共 **6 个业务窗口、206 个元件、1 个宏**，返回 `written=false`。窗口号为 10、11、12、13、16、17。

## 对话示例

<details>
<summary><strong>只读检查 · 机型选择、兼容性和另存差异</strong></summary>

- 检查这份 MT 工程是否支持转成 cMT3072，列出要复核的弹窗、仪表和事件显示，保留原文件。
- 清点这份没有索引的 cMT 工程。列出窗口、设备、报警、配方和取样组数。如果没有同尺寸 MT 目标，请说明原因。
- 对比原件、换型另存件和同机型另存件，区分哪些宏在两次保存时都发生了变化，哪些系统窗口只在换型后变化。

</details>

<details>
<summary><strong>生成副本 · 双向转换、角色模板和画面复用</strong></summary>

- 将示例 Login.emtp 转为 cMT2105X，再转回 MT8102iE。两次用不同的新目录，比较原件与回转件的 SHA-256。
- 导出三角色登录模板，说明如何把登录、改密和密码键盘接入已有项目。先检查窗口号和寄存器冲突，不直接合并。
- 用 examples/mt.json 生成 1024×600 的 cMT 画面，给我预览、窗口映射和未迁移项。

</details>

## 支持的机型

同一机型组用斜线分隔。输入版本限已适配的 6.10.02.421、6.10.02.392 和 6.10.01.465 布局。换型不改变源文件版本。工具先检查内部机型和分辨率，随后在内存中反向转回源机型，比较完整工程容器的解码内容。这个检查不能替代编译和模拟。

| 分辨率 | MT 侧 | cMT 侧 |
|---|---|---|
| 800×480 | MT8071iE / MT8072iE / MT8072iE (V2) / MT8101iE、MT8070iE / MT8100iE | cMT3071 |
| 1024×600 | MT8102iE / MT8106iE / MT8106iE (V2)、MT8102iP | cMT2105X、cMT3072 |
| 1024×768 | MT8121iE / MT8150iE | cMT3151 |
| 480×800 | MT8071iE / MT8072iE / MT8072iE (V2) / MT8101iE、eMT3070 | cMT3071 |
| 600×1024 | MT8102iE / MT8106iE / MT8106iE (V2) | cMT3072 |
| 768×1024 | MT8121iE / MT8150iE | cMT3151 |

先查看 `wt_status` 的 `projectPairs` 和 `projectVersions` 确认整工程机型组合与版本。可读但暂时没有同尺寸目标的工程，预检会返回 `ok=false`、窗口与设备数量以及 `issues`。例如 cMT-HDM 1920×1080 可清点，整工程换型不会强行缩放到 MT。画面生成器支持的尺寸另见下文。

## 整工程换型

**MCP 工具** `wt_convert_project`。传入 `source` 绝对路径可只读预检。要写文件，请指定不存在的 `dest` 目录绝对路径。可选 `target_model` 选定同尺寸机型。1024×600 反转默认 MT8102iE，正转默认 cMT2105X，带 Monitor Mode 的 MT 副本默认转 cMT3072。反转至 MT8102iP 时请显式指定该机型。

在安装目录打开 PowerShell。第一次运行只预检，后两次分别生成 cMT 和 MT 副本。再次执行时请改用新的输出目录。

```powershell
.\WEINTEK-MCP.cmd project --source "$PWD/examples/mt_role_login/Login.emtp"
.\WEINTEK-MCP.cmd project --source "$PWD/examples/mt_role_login/Login.emtp" --dest "$PWD/work/first-cmt"
.\WEINTEK-MCP.cmd project --source "$PWD/work/first-cmt/Screen.cmtp" --target-model MT8102iE --dest "$PWD/work/first-mt"
Get-FileHash -LiteralPath examples/mt_role_login/Login.emtp,work/first-mt/Screen.emtp
```

本例两次计算的 SHA-256 应一致。先看输出目录的 `CHECK.md`，再用编辑器打开副本编译、离线模拟。

<details>
<summary><strong>报告怎么读 · 不兼容项、窗口编号和系统设置</strong></summary>

若预检判定工程不兼容，写入请求也会返回清点结果。先看 `issues`，再看 `incompatibleControls` 中阻止回转的元件。窗口号与工程一致，页内序号从 0 开始。`reviewControls` 单独列出趋势图、仪表和事件显示，用于定位需复核的属性。遇到旧版自定义系统窗口时只清点，不输出工程。

- 保留源工程配置和原有窗口编号。业务元件检查范围为窗口 10–1999，按编号和名称排除已知的系统窗口，包含 50–90 号之间空位上的业务页。窗口识别依赖 Backup、Keypad 1 - Integer、System Flat NumPad 等系统窗口。旧项目如缺少标准系统窗口，部分布局仅能预检清点。未知边界、不可逆的弹窗或菜单格式会停止输出。报告中 `reverseTargetModel` 是转回初始机型要指定的名称，`adapted` 每项为窗口号、从零开始的元件序号和类型码。
- 在带 Monitor Mode 的标准工程中同步转换账号设备类型、联锁、UAC 标签和屏保地址。MT 无法提供 cMT 的多客户端隔离。特殊 PLC 驱动、用户自定义私有寄存器、跨平台宏函数及不支持的系统设置须在目标设备配置中逐项确认。
- 800×480 反转默认 MT8071iE 组，可用 `--target-model MT8070iE` 选择另一组。资料取样组数超过已确认的目标上限时停止输出。已核对 cMT3071 为 40 组、MT8070iE 组为 256 组。其他机型请在目标编辑器确认。
- 竖屏工程保留原方向。部分竖屏模板的系统窗口止于 82 号。缺少系统数字键盘时，cMT 模拟中可能只选中数字而不弹出键盘。原工程的键盘选择保持不变，`reviewKeypads` 列出需要复核的窗口号和元件序号。新建[竖屏示例](examples/mt_portrait.json)使用 59 号整数键盘。
- 请在 EBPro 中打开输出副本，核对迁移报告，编译并做离线模拟。注意 MT 系统键盘透明度和 cMT 事件显示模式、历史保存及排序。文件中的通信、报警、配方、权限和宏保留不代表现场运行已验证。请勿将含真实配置的项目对外分发。

</details>

### 核对另存差异

`wt_compare_project` 只读核对两个工程。两者跨系列时，工具在内存中按待核对文件的机型重新换型，并与该文件比较。两者为同机型时，直接比较原件和另存件。可选的 `baseline` 是将原件副本用相同版本编辑器保存、保留原机型的对照文件。

```powershell
.\WEINTEK-MCP.cmd compare-project --source "$PWD/examples/mt_role_login/Login.emtp" --candidate "$PWD/work/first-cmt/Screen.cmtp"
```

<details>
<summary><strong>按字段查看宏、取样组和系统窗口的变化</strong></summary>

- `ok` 表示比较完成。先看 `needsReview` 和 `identicalDecodedBody`，再查 `equalSections`、`windowDifferences`、`changedMacroRows` 和 `changedSamplingSettings`。
- 宏和取样组按保存顺序从 1 编号，元件从 0 编号。取样明细比较通道数与周期设定值，原始取样段还包含地址和控制字段。明细为 `null` 时未能可靠解析。输出不列出宏正文、账号或连接信息。
- `systemWindowDifferences` 列出公共及系统窗口差异。标准布局的 3 到 9 号窗口按整块比较。其他窗口的 `descriptorChanged` 表示窗口属性块变化，`records=[]` 表示元件记录一致。`equalSections.beforeWindows` 比较窗口表之前的整个数据段，其中还包含资源和其他设置。
- `sameModelSave.alsoChangedRows` 列出两次另存中都发生变化的宏序号。`macroRowsDifferentFromCandidate` 直接比较两份另存件的宏记录。运行效果仍需离线验证。参见[换型验证记录](VALIDATION.md)。

</details>

## 只迁移画面

复用画面时用 `wt_analyze` 和 `wt_convert`。需要保留工程级通信、宏、权限、报警和配方时，请使用 [整工程换型](#整工程换型)。

<details>
<summary><strong>从 MT 元件生成 cMT 工程，再导出 MT 元件包</strong></summary>

在安装目录运行以下示例，输出目录须为新目录。

```powershell
.\WEINTEK-MCP.cmd status
.\WEINTEK-MCP.cmd analyze mt_to_cmt --source examples\mt.json
.\WEINTEK-MCP.cmd convert mt_to_cmt --source examples\mt.json --dest work\my_cmt
.\WEINTEK-MCP.cmd convert cmt_to_mt --source work\my_cmt\Screen.cmtp --dest work\my_mt
```

### MT → cMT

1. 在 EBPro 中打开 **MT 工程副本**，确认机型和活动窗口。先关闭系统参数等模态对话框。用 `eb_read_window` 导出画面。该上游工具会操作选择区和 Windows 剪贴板。未保存的工程请先备份。
2. 单页支持 `eb_read_window` 保存的 JSON、裸元件数组或支持的 MT 剪贴板 `.bin`，缺少画布信息时传入 `source_canvas`。多页格式见 [mt.json](examples/mt.json)。每页填写 id、title、objects，将有跳转关系的页面一起提供。
3. 先用 `wt_analyze`，再调用 `wt_convert`。下列参数为相对本项目目录的示例。在不同工作目录的客户端中使用文件绝对路径。

```json
{
  "direction": "mt_to_cmt",
  "source": "examples/mt.json",
  "target_canvas": [1024, 600],
  "dest": "work/first_cmt"
}
```

分析时去掉 dest。输出含 `Screen.cmtp`、`layout-index.json`、`preview.html`、`report.json`。本机按目标尺寸选取 EBPro 的原厂模板，机型由模板决定。窗口按输入顺序从 10 重编号，换页目标同步调整。保留工程和对应索引，手工另存导致内容变更后旧索引不再有效。

### cMT → MT

可输入当前适配器生成的 CMTP、上游生成且能通过其索引校验的 CMTP，或上游 `weintek-project-assembly/1` 标准需求 JSON。CMTP 默认查找同目录的 `layout-index.json`，也可传 `index`。没有配套索引时尝试直接读取原生窗口，已有索引校验失败时停止。上游设计包的原始输入可能需要先展开。

```json
{
  "direction": "cmt_to_mt",
  "source": "work/first_cmt/Screen.cmtp",
  "dest": "work/first_mt"
}
```

输出包括 `mt.json`、逐页的 `window-10.json`、`window-10.bin` 等。JSON 是 MT 后端能接受的元件数组，BIN 是原生剪贴板数据。**这些文件不能改后缀当作 EMTP。** 如需落入 MT 工程，在目标型号副本中准备对应编号的空窗口，确认窗口尺寸及驱动，逐页用 `eb_paste_objects` 的 `jsonPath` 指向该页 JSON，保留 `clearCanvasFirst=false`。随后用 EBPro 另存、编译并做离线验证。

</details>

<details>
<summary><strong>可迁移的元件、画布尺寸与限制</strong></summary>

- 适配静态文字、实心矩形、位灯、置位、复位、点动、切换、无符号 16 位数值显示和输入、基本窗口换页。覆盖 Local HMI 的 LB / LW 0～7999，以及只读时钟 LW9017～9019。目标型号的保留地址仍需复核。
- 目标 cMT 画布支持 800×480、1024×600、1024×768、480×800、600×1024、768×1024、1280×800、1920×1080、1080×1920。最多 40 个业务窗口。指定不同画布尺寸时横纵分别缩放，字号保持原值。画面外观、文字排版和按钮底图不保证相同。可为 JSON 换页键指定 `hideButtonImage: true`，配合底层矩形使用。三个新增竖屏模板的数值输入限无小数的 UINT16。
- 识别到外部 PLC 绑定、长按、权限、互锁、读写分离、缺失换页目标、动态限值或未知动作时阻止转换。未迁移宏、报警、配方、采样和工程级设置。画面导出本身可能缺少这些信息，必须与原工程逐项对照。
- MT 后端没有直线类型，装饰线会在报告中列出并省略。禁止将省略的线条视为已还原的管路关系。迁移预览仅示意坐标和绑定。预检通过仍需实际构建和编译。
- 如只需画面，可用 `wt_convert`。其中 `native_project=true` 只移植同尺寸画面，反向生成需要额外的本机空白 MT 模板（发布包未附带），目标项目设置来自模板。此选项不能保留整个工程。

</details>

## 工具索引

| 工具 | 用途 |
|---|---|
| `wt_status` | 检查整工程机型组合、支持版本、本机工具数量、编辑器位置、MT 编解码器和 cMT 模板 |
| `wt_mt_role_login` | 导出 [MT 标准角色登录模板](examples/mt_role_login/README.md)，示例参数 `{"dest":"D:/HMI/MT_Login_Demo"}`。只生成新工程副本，不修改现有项目。 |
| `wt_analyze` | 检查输入类型、画面数量、坐标、地址、目标窗口和不支持的属性，不写文件 |
| `wt_convert_project` | 同尺寸整工程双向换型。省略 dest 只读预检 |
| `wt_compare_project` | 比较原件、转换件及同机型另存对照件，定位变动的元件、宏和资料取样记录 |
| `wt_convert` | 在新目录生成工程或 MT 元件包，并生成预览和迁移报告 |
| `wt_compare_runtime` | 核对带索引的 CMTP 与官方 CXOB 业务页。比较元件类型、读写方向、地址、限值、跳页、非文本矩形和静态文字等 |
| [14 个 eb_ 工具](https://github.com/hanlele888/weintek-mcp/blob/41297ea765306b82920d85d5bfa3847380ed24db/README.md) | 调用 MT 后端，操作正在运行的 EBPro 编辑器、导入元件、编译等 |
| [60 个 hmi_ 工具](https://github.com/pcyamzguy12138/weintek-hmi-mcp/blob/322b49d2cc5fb9e9c394af7821270f066e54c3c1/docs/tools.md) | 使用 cMT 上游的 Excel、JSON、工程读回、编译和仿真工具。各工具有各自的机型、母版和资源要求 |

`wt_*` 工具不操作编辑器或现场设备。原有 `eb_*` 和 `hmi_*` 工具保留它们的原生行为，其中部分能够改动活动窗口、系统剪贴板或文件，只用于已确认的副本。

## 验证与常见问题

完整本机环境中 **29 项测试通过**。独立安装环境中 26 项通过，3 项因缺少专用样本而跳过。角色示例的两个输入和两份输出均在 EasyBuilder Pro V6.10.02.421s 编译通过，0 错误、0 注意。详见[验证记录](VALIDATION.md)。

**为什么双击启动脚本后没有输出？**　直接运行 `WEINTEK-MCP.cmd` 会等待 MCP 客户端发送 JSON-RPC 消息。需要查看结果时使用 `.\WEINTEK-MCP.cmd status`。

**为什么能清点却不能生成？**　部分旧工程使用自定义系统窗口，或没有已适配的同尺寸目标。先看报告中的 `issues`，再核对 `projectPairs` 和 `projectVersions`。

**模板就绪是否表示所有工具都能用？**　`bridge610` 检查本机 6.10 画面模板指纹。`upstream609` 单独检查上游 6.09.01.617 生成器所需的母版。两者可以有不同结果。

## 开发与上游许可

<details>
<summary><strong>重建环境与运行本机测试</strong></summary>

```powershell
.\install.ps1
.\.venv\Scripts\python.exe test_weintek.py
```

安装脚本只写入项目目录，已有上游版本不一致时会停止。可传 `-Python` 指定解释器，或 `-Minimal` 仅装核心依赖。测试在临时目录运行，不连接硬件，缺少上游发布示例或实际运行包时会标为跳过。

</details>

| 来源 | 许可 | 版本 |
|---|---|---|
| [hanlele888/weintek-mcp](https://github.com/hanlele888/weintek-mcp) | [MIT](https://github.com/hanlele888/weintek-mcp/blob/41297ea765306b82920d85d5bfa3847380ed24db/LICENSE) | 1.9.1 · 41297ea |
| [pcyamzguy12138/weintek-hmi-mcp](https://github.com/pcyamzguy12138/weintek-hmi-mcp) | [工程项目使用许可](https://github.com/pcyamzguy12138/weintek-hmi-mcp/blob/322b49d2cc5fb9e9c394af7821270f066e54c3c1/LICENSE.md) | 1.12.2 · 322b49d |

cMT 上游允许用于自有和客户工程。销售 MCP 或将其集成到收费软件、插件或服务中，需按原许可另行取得书面同意。
