# BatchRename 1.1.0 测试报告

## 环境与结论

在 Windows 11 x64（系统构建 26200）上测试。使用 CPython 3.12.13、PySide6 Essentials 6.12.1、Pillow 13.0.0、PyInstaller 6.22.3、pytest 9.2.0、pywinauto 0.6.9、Ruff 0.17.8。沿用 1.0.0 依赖清单。涉及文件改名的测试都在项目 `.tmp` 内使用临时目录、独立数据库和测试程序副本。

升级前复测为 32 项通过。升级后保留这 32 项，增加规则和存储测试 39 项、窗口集成测试 3 项。**共 74 项通过，无失败、无警告。** 拖入事件测试改用 `QPointF`，消除了旧版的 Qt 构造函数弃用警告。

| 命令或检查 | 实测结果 |
| --- | --- |
| `python -m pytest -q --tb=short` | `74 passed in 7.56s` |
| `ruff check` | `All checks passed!` |
| `.\build.ps1` | 目录版构建成功，PyInstaller 用时约 47 秒 |
| Windows EXE 属性 | FileVersion 和 ProductVersion 均为 `1.1.0` |
| `python tests/smoke_exe.py` | 文字替换、照片预设两个场景均通过，进程正常退出 |
| `python package_release.py --portable-only` | ZIP 共 220 个文件，CRC、EXE 和随包文档比对通过，包含 Pillow 许可，未包含本机 `data` |
| `python tests/smoke_exe.py --zip` | 从便携 ZIP 重新解压，两个场景的预览、执行、撤销、字节比对及退出检查全部通过 |

`dist/1.1.0/BatchRename/BatchRename.exe` 的 SHA-256 为 `B2EF46E252E88056031A08B6CF6D55C0DCF2D4A169D3001CB9E779D3BC926D19`。

便携包为 `release/BatchRename-1.1.0-win-x64.zip`，压缩包的校验值见同目录 `SHA256SUMS-1.1.0.txt`。原版发布目录与本地历史均保留。

## 1.1 新增覆盖

| 功能 | 通过的测试与断言 |
| --- | --- |
| 正则替换 | `test_regex_groups`、`test_regex_literal_and_delete` 验证数字和命名分组、美元符号、空替换、空查找、保留扩展名及字面规则兼容性 |
| 出错后继续编辑 | `test_invalid_regex`、`test_live_regex_errors` 覆盖未闭合括号、错误范围、超大重复次数、不存在的组和错误转义。无文件时有提示，导入文件后禁用执行，修正后恢复 |
| 本地预设 | `test_presets_restart_and_delete`、`test_presets_ui_restart` 覆盖中文名称、跨窗口重新读取、规则顺序、参数、编号顺序、覆盖取消、删除以及保留当前编辑 |
| 配置保护 | `test_invalid_json_preserved`、`test_invalid_rule_and_write_failure` 覆盖损坏配置、错误版本、错误参数、空名和模拟替换失败。磁盘上的旧配置保持不变 |
| 自定义日期 | `test_custom_format`、`test_bad_date`、`test_editable_time_and_fallback` 验证创建时间、修改时间、中文格式、简写格式、无效指令、Windows 非法字符和可编辑下拉框 |
| 同名自动编号 | `test_number_after_chain_and_undo`、`test_keep_distinct_targets` 覆盖同秒、不同目录与扩展名、后续规则更改扩展名、已占用的文件与目录、保留已匹配名称、降序重算稳定性和撤销 |
| 图片拍摄时间 | `test_camera_date` 对 JPEG、TIFF、PNG、WebP 分别生成顶层和 Exif IFD 内的 `DateTimeOriginal`，核对日期、改名和撤销后的字节 |
| 回退修改时间 | `test_camera_fallback` 覆盖非图片、损坏图片、无标签、全零和无效闰日，检查名称、编号和预览说明 |

## 打包程序实测

使用 Windows UI Automation 启动独立程序副本，按进程定位窗口。两个场景均检查了预览阶段原文件存在、执行后原路径消失、目标内容逐字节一致、撤销恢复原路径和字节，最后验证退出码为 0。

1. 导入两个 TXT 文件，在“查找内容”和“替换为”填入“原图”和“旅行”。预览显示 `旅行 1.txt`、`旅行 2.txt`，预计修改 2 项。
2. 在临时目录预写测试预设并启动程序，使用“规则预设 → 加载预设 → 相册测试”。三张 JPEG 中两张拍摄于 2000 年 4 月 5 日 06 时 07 分 08 秒，第三张没有拍摄时间。自定义时间格式和正则分组替换组合后，预览显示 `060708_20000405.jpg`、`060708_20000405_001.jpg`、`121314_20231011.jpg`。界面提示 1 项使用修改时间。

## 1.0 功能回归

| 需求 | 通过的测试 |
| --- | --- |
| 单文件、文字替换、预览只读 | test_single |
| 多文件、前后缀、扩展名、中文空格与特殊字符、连续多批撤销 | test_batch_history |
| 数字自然排序、起始值、步长与补零 | test_order |
| 多规则、插入与删除、空白、大小写 | test_chain |
| 非法字符、设备名、空名、长度等 12 组参数 | test_bad |
| 目标冲突、同名、无变化、依赖阻塞 | test_conflicts、test_late_conflict |
| 互换与仅变更大小写 | test_swap、test_case |
| 真实文件占用、第二阶段冲突、回滚 | test_locked、test_race |
| 目标被占用、原文件缺失或外部改写后拒绝撤销 | test_undo_blocked、test_undo_modified |
| 中断状态恢复、回滚受阻后保留外来文件并再次恢复 | test_recovery、test_rollback_blocked_and_retry |
| 源状态过期、递归导入、去重、创建时间和修改时间 | test_stale、test_time_and_recursive |
| Qt 拖放、预览、取消确认、真实执行、历史撤销 | test_drag_execute_undo |
| 筛选、移除、清空、深浅色、最小窗口、规则排序 | test_import_filter_clear、test_layout_and_order |
| 200 文件、快速编辑 30 次后采用末次输入 | test_latest_revision |

## 范围限制

仅在 Windows 11 x64 实机验证。未对 Windows 10、网络共享、断电、磁盘耗尽、真实 ACL 拒绝或超大目录做实机验证。中断恢复采用真实计划和部分改名后的磁盘状态模拟。EXIF 测试使用程序生成的图片，未覆盖所有相机的私有元数据。程序未做代码签名。
