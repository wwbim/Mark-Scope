# 📝 Mark Scope

> **100% 离线单文件 Markdown 所见即所得编辑器与阅读器**  
> **Pure Client-Side, 100% Offline Standalone Single-File Markdown WYSIWYG Editor & Reader**

---

## 📖 项目简介 / Introduction

**Mark Scope** 是与 **BIM Scope** 秉承相同技术哲学的姊妹工程——专注于打造一个**零服务端依赖 (Zero-Server)、100% 纯客户端、单文件自包含 (Standalone Single HTML)** 的现代化 Markdown 编辑与阅读环境。

双击单个 `MarkScope.html` 文件即可在现代浏览器中离线启动；内置严格零外联 CSP（`connect-src 'none'`、`img-src 'self' data: blob:`），保护文档隐私。

- **技术底座**：Vditor `3.11.3`（MIT）+ Lute（Apache-2.0）+ Highlight.js `11.7.0`（BSD-3-Clause）+ KaTeX `0.16.9`（MIT）+ Mermaid `11.16.1`（MIT），完整许可与修改说明见根目录 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)。
- **目标产物**：`Deliverables/MarkScope.html`（及 `.sha256` 校验和与 `Deliverables/index.html` 镜像）。

---

## 🌟 当前已实现核心特性 / Key Features

1. **三模编辑 + 沉浸阅读**：即时渲染（IR，默认）、所见即所得（WYSIWYG）、分屏预览（SV）及 880px 对称居中纯净阅读模式（`Esc` 退出）。
2. **安全离线文件交互 (File I/O)**：拖拽 `.md` 打开、File System Access API 原地覆写保存（不支持的浏览器自动降级为下载并提示）、草稿防丢与崩溃恢复、净化且带无脚本 CSP 的独立 HTML 导出及白底多页 PDF 打印。
3. **Fluent 2 视觉与无障碍体系**：Dark/Light 双主题对称磨砂（解耦 `::before` Acrylic）、WCAG 2.1 AA 对比度达标、全局 `:focus-visible` 焦点环、共享 Tooltip、两级响应式断点与 `prefers-reduced-motion` 支持。
4. **右侧悬浮大纲与精简 HUD**：双级微缩横线导航、6 级标题筛选滑块、Outline/Stats 双标签面板；底部状态栏显示存盘状态、编码、模式及可点击的「关于与诊断」版本号按钮。

---

## 🛠️ 构建与测试 / Build & Verification

```bash
# 安装测试脚本依赖（仅无头浏览器回归需要）
python -m pip install -r Project/requirements-dev.txt

# 构建单文件产物、同步 SW CACHE_NAME 并生成 .sha256
python Project/build_mark_scope.py

# 运行回归测试（自动探测本地 Edge/Chrome 与空闲端口）
python Project/test_deliverable.py
python Project/test_table_features.py
python Project/test_pwa.py
python Project/test_drag_drop.py
python Project/test_floating_outline.py
python Project/test_floating_toolbar_reader.py
python Project/test_changelog_table.py
python Project/test_tooltip_downward.py
```

---

## 📂 目录结构 / Directory Structure

```
Project/
├── VERSION                      # 单一版本号源文件
├── requirements-dev.txt         # 测试脚本依赖（websockets）
├── src/
│   ├── index.html               # 单文件模板、严格 CSP 与占位符
│   ├── styles.css               # Fluent 2 语义 Token 与响应式样式表
│   ├── app.js                   # 主协调器、离线 Vditor 配置、Mermaid 严格模式与诊断浮层
│   ├── draft_manager.js         # 精确脏检查、防丢快照与崩溃恢复
│   ├── file_io.js               # 文件读写、拖拽过滤、净化导出 HTML/PDF
│   ├── outline.js               # 右侧悬浮双级大纲与捕获阶段滚动同步
│   ├── statusbar.js             # 底栏状态与 Stats 标签统计
│   └── table_manager.js         # 智能表格平衡、拖拽调宽与单表全宽
├── libs/vditor/                 # 离线内联第三方发行包
├── build_mark_scope.py          # 单文件编译器与 PWA 路径校验
├── download_vditor.py           # 安全依赖拉取脚本（SHA-256 + Tar-Slip 防护）
├── publish_release.py           # 参数化发布脚本（支持 --dry-run）
├── test_common.py               # 跨平台无头浏览器 CDP 共享夹具
├── test_*.py                    # 自动化回归测试
└── AI_INSTRUCTIONS.md           # 历史立项档案与最新架构速查
```
