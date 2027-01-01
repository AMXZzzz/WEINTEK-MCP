# WEINTEK-MCP

用于威纶通 EasyBuilder Pro 的 Windows 本地工具集。支持 MT 与 cMT 同尺寸工程换型、画面迁移、工程差异检查和三角色登录模板。通过一个 stdio 服务提供 7 个本地工具、14 个 MT 工具和 60 个 cMT 工具。

[下载 v0.1.0](https://github.com/AMXZzzz/WEINTEK-MCP/releases/tag/v0.1.0) · [验证记录](VALIDATION.md) · [更新日志](CHANGELOG.md)

## 快速安装

需要 Windows x64、Git、Python 3.11 或更新版、.NET 10 或 11 SDK、.NET 10 Desktop Runtime。编译、模拟和使用原厂模板需要另行安装 EasyBuilder Pro。测试环境使用 V6.10.02.421s。

```powershell
git clone https://github.com/AMXZzzz/WEINTEK-MCP.git
Set-Location WEINTEK-MCP
.\install.ps1 -Minimal
.\WEINTEK-MCP.cmd status
```

也可以下载发布包，解压后在项目目录执行最后两条命令。安装脚本会联网拉取两个固定版本的上游仓库，在项目内创建虚拟环境、构建 MT 后端、生成本机配置。需要 OCR 等可选依赖时运行 `.\install.ps1`。使用自定义 Python 时可传 `-Python` 和解释器绝对路径。

**换型会保留源工程版本。** 本版本不提供指定版本的升级或降级。先在副本上编译和离线模拟，确认地址、权限与机型兼容性。

## MT 和 cMT 整工程换型

将**一个可编辑工程**拖到 [Convert-Project.cmd](Convert-Project.cmd)。工具读入 `.emtp` 或 `.cmtp`，自动选择同分辨率的另一系列机型，在原件旁创建新目录。重复转换自动加序号。输出包含可编辑工程、`CHECK.md` 核对清单和 `report.json`。不需要配套索引，不会打开编辑器或向设备下载。

可用[角色登录 1.0.1 离线验证包](https://github.com/AMXZzzz/WEINTEK-MCP/releases/download/v0.1.0/MT-cMT-Role-1.0.1.zip)试转。包内有两个独立输入、两份已编译的可编辑输出、带注释的宏和连续改密测试说明。MT 的标准模板也可通过 `wt_mt_role_login` 导出。

| 分辨率 | MT 侧 | cMT 侧 |
|---|---|---|
| 800×480 | MT8071iE / MT8072iE / MT8072iE (V2) / MT8101iE、MT8070iE / MT8100iE | cMT3071 |
| 1024×600 | MT8102iE / MT8106iE / MT8106iE (V2)、MT8102iP | cMT2105X、cMT3072 |
| 1024×768 | MT8121iE / MT8150iE | cMT3151 |
| 480×800 | MT8071iE / MT8072iE / MT8072iE (V2) / MT8101iE、eMT3070 | cMT3071 |
| 600×1024 | MT8102iE / MT8106iE / MT8106iE (V2) | cMT3072 |
| 768×1024 | MT8121iE / MT8150iE | cMT3151 |

同一机型组用斜线分隔。输入版本限已适配的 6.10.02.421、6.10.02.392 和 6.10.01.465 布局。换型不改变源文件版本。工具先检查内部机型和分辨率，随后在内存中反向转回源机型，比较完整工程容器的解码内容。这个检查不能替代编译和模拟。

**MCP 工具** `wt_convert_project`。传入 `source` 绝对路径可只读预检。要写文件，请指定不存在的 `dest` 目录绝对路径。可选 `target_model` 选定同尺寸机型。1024×600 反转默认 MT8102iE，正转默认 cMT2105X，带 Monitor Mode 的 MT 副本默认转 cMT3072。反转至 MT8102iP 时请显式指定该机型。

先查看 `wt_status` 的 `projectPairs` 和 `projectVersions` 确认整工程机型组合与版本。可读但暂时没有同尺寸目标的工程，预检会返回 `ok=false`、窗口与设备数量以及 `issues`。例如 cMT-HDM 1920×1080 可清点，整工程换型不会强行缩放到 MT。画面生成器支持的尺寸另见下文。

能完成清点时，MCP 和命令行写入失败也返回相同的诊断。先看 `issues`，再看 `incompatibleControls` 中阻止回转的元件。窗口号与工程一致，页内序号从 0 开始。`reviewControls` 单独列出趋势图、仪表和事件显示，用于定位需复核的属性。遇到旧版自定义系统窗口时只清点，不输出工程。

```powershell
.\WEINTEK-MCP.cmd project --source "$PWD/examples/mt_role_login/Login.emtp"
.\WEINTEK-MCP.cmd project --source "$PWD/examples/mt_role_login/Login.emtp" --dest "$PWD/work/first-cmt"
.\WEINTEK-MCP.cmd project --source "$PWD/work/first-cmt/Screen.cmtp" --target-model MT8102iE --dest "$PWD/work/first-mt"
```

### 比较换型与编辑器另存结果

`wt_compare_project` 只读核对两个工程。两者跨系列时，工具在内存中按待核对文件的机型重新换型，并与该文件比较。两者为同机型时，直接比较原件和另存件。可选的 `baseline` 是将原件副本用相同版本编辑器保存、保留原机型的对照文件。

```powershell
.\WEINTEK-MCP.cmd compare-project --source "$PWD/examples/mt_role_login/Login.emtp" --candidate "$PWD/work/first-cmt/Screen.cmtp"
```

- `ok` 表示比较完成。先看 `needsReview` 和 `identicalDecodedBody`，再查 `equalSections`、`windowDifferences`、`changedMacroRows` 和 `changedSamplingSettings`。
- 宏和取样组按保存顺序从 1 编号，元件从 0 编号。取样明细比较通道数与周期设定值，原始取样段还包含地址和控制字段。明细为 `null` 时未能可靠解析。输出不列出宏正文、账号或连接信息。
- `systemWindowDifferences` 列出公共及系统窗口差异。标准布局的 3 到 9 号窗口按整块比较。其他窗口的 `descriptorChanged` 表示窗口属性块变化，`records=[]` 表示元件记录一致。`equalSections.beforeWindows` 比较窗口表之前的整个数据段，其中还包含资源和其他设置。
- `sameModelSave.alsoChangedRows` 列出两次另存中都发生变化的宏序号。`macroRowsDifferentFromCandidate` 直接比较两份另存件的宏记录。运行效果仍需离线验证。参见[换型验证记录](VALIDATION.md)。

### 兼容性与复核

- 保留源工程配置和原有窗口编号。业务元件检查范围为窗口 10–1999，按编号和名称排除已知的系统窗口，包含 50–90 号之间空位上的业务页。窗口识别依赖 Backup、Keypad 1 - Integer、System Flat NumPad 等系统窗口。旧项目如缺少标准系统窗口，部分布局仅能预检清点。未知边界、不可逆的弹窗或菜单格式会停止输出。报告中 `reverseTargetModel` 是转回初始机型要指定的名称，`adapted` 每项为窗口号、从零开始的元件序号和类型码。
- 在带 Monitor Mode 的标准工程中同步转换账号设备类型、联锁、UAC 标签和屏保地址。MT 无法提供 cMT 的多客户端隔离。特殊 PLC 驱动、用户自定义私有寄存器、跨平台宏函数及不支持的系统设置须在目标设备配置中逐项确认。
- 800×480 反转默认 MT8071iE 组，可用 `--target-model MT8070iE` 选择另一组。资料取样组数超过已确认的目标上限时停止输出。已核对 cMT3071 为 40 组、MT8070iE 组为 256 组。其他机型请在目标编辑器确认。
- 竖屏工程保留原方向。部分竖屏模板的系统窗口止于 82 号。缺少系统数字键盘时，cMT 模拟中可能只选中数字而不弹出键盘。原工程的键盘选择保持不变，`reviewKeypads` 列出需要复核的窗口号和元件序号。新建[竖屏示例](examples/mt_portrait.json)使用 59 号整数键盘。
- 请在 EBPro 中打开输出副本，核对迁移报告，编译并做离线模拟。注意 MT 系统键盘透明度和 cMT 事件显示模式、历史保存及排序。文件中的通信、报警、配方、权限和宏保留不代表现场运行已验证。请勿将含真实配置的项目对外分发。
- 如只需画面，可用 `wt_convert`。其中 `native_project=true` 只移植同尺寸画面，反向生成需要额外的本机空白 MT 模板（发布包未附带），目标项目设置来自模板。此选项不能保留整个工程。

## 在本机使用

安装完成后，用 Codex 打开 WEINTEK-MCP 项目，项目配置位于 `.codex/config.toml`。其他支持 stdio 的客户端可参考生成的 `weintek.local.json`。服务名为 `weintek`，服务器自报 `WEINTEK-MCP`。没有修改全局配置。如在原有会话中看不到工具，需要让客户端重新加载项目配置。客户端可能要求信任此项目。

在本目录打开 PowerShell，可直接运行以下命令。示例输出目录必须是新目录。

```powershell
.\WEINTEK-MCP.cmd status
.\WEINTEK-MCP.cmd analyze mt_to_cmt --source examples\mt.json
.\WEINTEK-MCP.cmd convert mt_to_cmt --source examples\mt.json --dest work\my_cmt
.\WEINTEK-MCP.cmd convert cmt_to_mt --source work\my_cmt\Screen.cmtp --dest work\my_mt
```

直接运行 `WEINTEK-MCP.cmd` 会等待 MCP 客户端发送 JSON-RPC 消息。需要查看结果时使用上面的子命令。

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

## 仅迁移画面的两种方向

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

## 仅迁移画面的边界

- 适配静态文字、实心矩形、位灯、置位、复位、点动、切换、无符号 16 位数值显示和输入、基本窗口换页。覆盖 Local HMI 的 LB / LW 0～7999，以及只读时钟 LW9017～9019。目标型号的保留地址仍需复核。
- 目标 cMT 画布支持 800×480、1024×600、1024×768、480×800、600×1024、768×1024、1280×800、1920×1080、1080×1920。最多 40 个业务窗口。指定不同画布尺寸时横纵分别缩放，字号保持原值。画面外观、文字排版和按钮底图不保证相同。可为 JSON 换页键指定 `hideButtonImage: true`，配合底层矩形使用。三个新增竖屏模板的数值输入限无小数的 UINT16。
- 识别到外部 PLC 绑定、长按、权限、互锁、读写分离、缺失换页目标、动态限值或未知动作时阻止转换。未迁移宏、报警、配方、采样和工程级设置。画面导出本身可能缺少这些信息，必须与原工程逐项对照。
- MT 后端没有直线类型，装饰线会在报告中列出并省略。禁止将省略的线条视为已还原的管路关系。迁移预览仅示意坐标和绑定。预检通过仍需实际构建和编译。
- `wt_*` 工具不操作编辑器或现场设备。原有 `eb_*` 和 `hmi_*` 工具保留它们的原生行为，其中部分能够改动活动窗口、系统剪贴板或文件，只用于已确认的副本。

## 本机实测

四页回转样例 已由 EasyBuilder Pro V6.10.02.421s 编译成功，0 错误、0 警告。详见 [验证记录](VALIDATION.md)。上游 6.09.01.617 的专用生成器仍需要其匹配模板。本机的 6.10.02.392 模板由独立画面适配器支持。不能将 `wt_status` 中的 bridge610 就绪视为全部 hmi 工具就绪。

## 重建与测试

Windows x64，Python 3.11+（本机 3.12），Git、.NET 10/11 SDK 和 .NET 10 Desktop Runtime。其他安装位置可设置环境变量 `EBPRO_HOME`。

```powershell
.\install.ps1
.\.venv\Scripts\python.exe test_weintek.py
```

安装脚本只写入项目目录，已有上游版本不一致时会停止。可传 `-Python` 指定解释器，或 `-Minimal` 仅装核心依赖。测试在临时目录运行，不连接硬件，缺少上游发布示例或实际运行包时会标为跳过。原始仓库及许可证保留如下。

| 来源 | 本机代码 | 版本 |
|---|---|---|
| [hanlele888/weintek-mcp](https://github.com/hanlele888/weintek-mcp) | [MIT](https://github.com/hanlele888/weintek-mcp/blob/41297ea765306b82920d85d5bfa3847380ed24db/LICENSE) | 1.9.1 · 41297ea |
| [pcyamzguy12138/weintek-hmi-mcp](https://github.com/pcyamzguy12138/weintek-hmi-mcp) | [工程项目使用许可](https://github.com/pcyamzguy12138/weintek-hmi-mcp/blob/322b49d2cc5fb9e9c394af7821270f066e54c3c1/LICENSE.md) | 1.12.2 · 322b49d |

cMT 上游允许用于自有和客户工程。销售 MCP 或将其集成到收费软件、插件或服务中，需按原许可另行取得书面同意。
