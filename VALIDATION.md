# 验证记录

WEINTEK-MCP v0.1.0 在 Windows x64、Python 3.12 和 EasyBuilder Pro V6.10.02.421s 下进行离线测试。未连接 PLC 或下载到触摸屏。

## 复测

安装后，在仓库目录运行以下命令。

```powershell
.\.venv\Scripts\python.exe -m unittest test_weintek
.\WEINTEK-MCP.cmd project --source "$PWD/examples/mt_role_login/Login.emtp" --dest "$PWD/work/check-cmt"
.\WEINTEK-MCP.cmd project --source "$PWD/work/check-cmt/Screen.cmtp" --dest "$PWD/work/check-mt"
Get-FileHash -LiteralPath examples/mt_role_login/Login.emtp,work/check-mt/Screen.emtp
```

输出目录应为新目录。完整本机样本下 29 项测试通过。独立目录使用 GitHub 上游仓库和缓存的 Python 依赖进行最小安装，识别 81 个工具，26 项通过、3 项跳过。跳过项分别依赖本机升级的 MT 空白模板、上游四页示例和已编译的运行包。

## 工程转换

| 测试 | 验证内容 | 编译错误 / 注意 |
| --- | --- | --- |
| 三角色登录模板 1.0.1 | MT8102iE 与 cMT2105X 两个独立输入，各自转回后与输入逐字节相同 | 四个工程均 0 / 0 |
| 800×480、1024×600、1024×768 | 温度示例、参数换页等同尺寸双向转换 | 各 0 / 0 |
| 480×800、600×1024、768×1024 | 竖屏输送线双向回读和编译 | 480×800 为 0 / 2，其余 0 / 0 |
| 通信、报警和配方 | 核对 MODBUS RTU 配置、报警条件及两行配方数据 | 两向 0 / 0 |
| 资料取样 | 更改周期后回转并核对通道及周期 | 0 / 0 |

三角色示例已在离线模拟中检查自动手动切换、分级权限、手动注销和空闲退出。1.0.1 对两个方向的输出补测连续改密，确认旧口令被拒绝、新口令可登录，再恢复演示口令并登录。仅使用本机模拟地址。参见[模板说明](examples/mt_role_login/README.md)。

## 适用边界

- 工程换型仅覆盖 README 所列的版本、机型和布局。两份旧版自定义系统窗口示例换型试验中出现文件无法打开或编辑器退出，现只返回清点结果。cMT-HDM 1920×1080 和 cMT-SVR 1024×748 也只做清点。
- 文件回读核对转换前后的保存内容。编辑器另存仍可能改变键盘透明度、事件显示模式、排序和宏记录。可用 `wt_compare_project` 对照。编译通过不保证目标机型的权限、驱动、宏和断电保持符合现场要求。
- 画面迁移另有一组四页用例，原始 397 个元件迁移 385 个，省略 12 条装饰线，核对 64 处地址和 12 个换页目标。该结果仅针对画面适配器。
