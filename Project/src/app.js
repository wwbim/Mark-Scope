/**
 * Mark Scope - Main Application Coordinator
 * Manages Vditor lifecycle, toolbar actions, theme/mode switching,
 * toast notifications, and keyboard shortcuts.
 */
class MarkScopeApp {
  constructor() {
    this.vditor = null;
    this.currentFileName = '欢迎体验_MarkScope.md';
    this.currentMode = 'ir'; // Default: Instant Rendering (Typora style)
    this.currentTheme = 'dark'; // Default: Dark Engineering theme
    this.isReaderMode = false;
    this.isFullWidth = false;
    this.tableEnhanceTimers = [];
    this.diagnosticErrors = [];
    this.mermaidSources = new Map();
    this._mermaidRenderSeq = 0;

    // Submodules
    this.draftManager = new DraftManager(this);
    this.fileIO = new FileIO(this);
    this.outline = new OutlineManager(this);
    this.statusbar = new StatusbarManager(this);
    this.tableManager = new TableManager(this);
  }

  async init() {
    console.log('[MarkScope] Initializing application...');
    this.initGlobalErrorCapture();
    this.secureMermaid();
    this.initTheme();
    this.syncContentThemeHref();
    this.initVditor();
    this.bindHeaderActions();
    this.bindShortcuts();
    this.initFluentTooltip();
    this.initDiagnosticsModal();
    this.fileIO.init();
    this.outline.init();
    this.statusbar.init();
    this.draftManager.init();
    this.tableManager.init();
    this.updateSaveTooltipForEnv();
    this.initPWA();
  }

  // Global ring-buffer error capture for offline diagnostics
  initGlobalErrorCapture() {
    if (this._errorCaptureBound) return;
    this._errorCaptureBound = true;
    window.addEventListener('error', (e) => {
      this.recordDiagnosticError('window.error', e.error || e.message || 'Unknown error');
    });
    window.addEventListener('unhandledrejection', (e) => {
      this.recordDiagnosticError('unhandledrejection', e.reason || 'Unknown promise rejection');
    });
  }

  recordDiagnosticError(source, err) {
    const msg = err && err.message ? err.message : String(err);
    this.diagnosticErrors.push({
      time: new Date().toISOString(),
      source,
      message: msg.slice(0, 300)
    });
    if (this.diagnosticErrors.length > 20) {
      this.diagnosticErrors.shift();
    }
  }

  updateSaveTooltipForEnv() {
    if (!this.fileIO || this.fileIO.hasFSAccess) return;
    const saveBtn = document.getElementById('btn-save-file');
    if (saveBtn) {
      saveBtn.setAttribute('data-tooltip', '保存文档（当前浏览器不支持原地覆写，将触发下载）');
    }
  }

  // Force Mermaid strict securityLevel and capture sources for theme re-rendering
  secureMermaid() {
    if (!window.mermaid || typeof window.mermaid.initialize !== 'function' || window.mermaid.__msSecured) {
      return;
    }
    const originalInit = window.mermaid.initialize.bind(window.mermaid);
    window.mermaid.initialize = (config = {}) => {
      const theme = this.currentTheme === 'dark' ? 'dark' : 'default';
      return originalInit({
        ...config,
        theme,
        securityLevel: 'strict'
      });
    };
    if (typeof window.mermaid.render === 'function') {
      const originalRender = window.mermaid.render.bind(window.mermaid);
      window.mermaid.render = (id, text, svgContainingElement) => {
        if (typeof text === 'string' && text.trim()) {
          this.mermaidSources.set(id, text);
          if (this.mermaidSources.size > 100) {
            const firstKey = this.mermaidSources.keys().next().value;
            this.mermaidSources.delete(firstKey);
          }
        }
        return originalRender(id, text, svgContainingElement);
      };
    }
    window.mermaid.__msSecured = true;
    try {
      originalInit({
        startOnLoad: false,
        securityLevel: 'strict',
        theme: this.currentTheme === 'dark' ? 'dark' : 'default'
      });
    } catch (e) {
      this.recordDiagnosticError('mermaidInit', e);
    }
  }

  async reRenderMermaidDiagrams(isDark) {
    if (!window.mermaid || typeof window.mermaid.render !== 'function') return;
    const nodes = Array.from(document.querySelectorAll('#vditor-container .language-mermaid[data-processed="true"]'));
    if (nodes.length === 0) return;

    try {
      window.mermaid.initialize({
        startOnLoad: false,
        securityLevel: 'strict',
        theme: isDark ? 'dark' : 'default'
      });
    } catch (e) {
      this.recordDiagnosticError('mermaidReInit', e);
      return;
    }

    for (const node of nodes) {
      const svg = node.querySelector('svg');
      const prevId = svg ? svg.getAttribute('id') : '';
      let source = prevId && this.mermaidSources.has(prevId) ? this.mermaidSources.get(prevId) : '';
      if (!source && node.dataset.msMermaidSrc) {
        source = node.dataset.msMermaidSrc;
      }
      if (!source) {
        const pre = node.closest('.vditor-ir__node, .vditor-wysiwyg__block');
        const codeEl = pre ? pre.querySelector('pre.vditor-ir__marker--pre code, pre.vditor-wysiwyg__pre code') : null;
        if (codeEl) source = codeEl.textContent || '';
      }
      if (!source.trim()) continue;
      node.dataset.msMermaidSrc = source;
      const newId = `ms-mermaid-${++this._mermaidRenderSeq}`;
      try {
        const rendered = await window.mermaid.render(newId, source);
        if (rendered && typeof rendered.svg === 'string') {
          node.innerHTML = rendered.svg;
          this.mermaidSources.set(newId, source);
        }
      } catch (err) {
        this.recordDiagnosticError('mermaidReRender', err);
      }
    }
  }

  // Restore stub #vditorIconScript after vditor.destroy() removes it so Vditor never fetches unpkg icons
  ensureIconScriptStub() {
    if (!document.getElementById('vditorIconScript')) {
      const stub = document.createElement('script');
      stub.id = 'vditorIconScript';
      document.head.appendChild(stub);
    }
  }

  // Keep #vditorContentTheme href aligned with current theme so Vditor reuses inline <style>
  syncContentThemeHref() {
    const el = document.getElementById('vditorContentTheme');
    if (el) {
      const themeName = this.currentTheme === 'dark' ? 'dark' : 'light';
      el.setAttribute('href', `./offline-vditor/content-theme/${themeName}.css`);
    }
  }

  // Shared offline-hardened Vditor options
  buildVditorOptions(mode, value, isInitial = false) {
    const contentTheme = this.currentTheme === 'dark' ? 'dark' : 'light';
    return {
      value: value,
      mode: mode,
      height: '100%',
      theme: this.currentTheme,
      cdn: './offline-vditor',
      i18n: window.VditorI18n,
      hint: {
        emojiPath: ''
      },
      preview: {
        theme: {
          current: contentTheme,
          path: './offline-vditor/content-theme'
        },
        hljs: {
          style: 'github',
          lineNumber: true
        },
        math: {
          engine: 'KaTeX'
        }
      },
      toolbar: [
        'emoji', 'headings', 'bold', 'italic', 'strike', 'link', '|',
        'list', 'ordered-list', 'check', 'outdent', 'indent', '|',
        'quote', 'line', 'code', 'inline-code', 'insert-before', 'insert-after', '|',
        'table', 'undo', 'redo', '|',
        'fullscreen'
      ],
      toolbarConfig: {
        pin: true
      },
      cache: {
        enable: false
      },
      focus: () => {
        const vp = document.querySelector('.editor-viewport');
        if (vp) vp.classList.add('is-focused');
      },
      blur: () => {
        const vp = document.querySelector('.editor-viewport');
        if (vp) vp.classList.remove('is-focused');
      },
      input: (val) => {
        this.draftManager.onContentChange(val);
        this.outline.onContentChange(val);
        this.statusbar.onContentChange(val);
      },
      after: () => {
        if (isInitial) {
          console.log('[MarkScope] Vditor ready!');
          this.updateFileName(this.currentFileName);
          this.draftManager.markClean(value, false);
          this.statusbar.onContentChange(value, true);
        } else if (this.isReaderMode && this.vditor) {
          this.vditor.disabled();
        }
        this.outline.refreshOutline();
        this.statusbar.updateMode(mode);
        this.initEditorFocusTracker();
        this.mountModeSwitchToToolbar();
        setTimeout(() => this.tableManager.enhanceAllTables(), 100);
      }
    };
  }

  // Initialize Vditor in offline self-contained configuration
  initVditor() {
    const defaultMarkdown = `# 📝 欢迎使用 Mark Scope

> **100% 离线单文件 Markdown 所见即所得编辑器与阅读器**  
> *Pure Client-Side, 100% Offline Standalone Single-File Markdown WYSIWYG Editor & Reader*

---

## ⚡ 核心离线工程特性

### 1. 🧮 现代数学公式排版 (KaTeX)
行内公式如爱因斯坦质能方程 $E = mc^2$ 以及高斯积分 $\\int_{-\\infty}^{\\infty} e^{-x^2} dx = \\sqrt{\\pi}$。

块级公式：
$$
f(x) = \\frac{1}{\\sigma \\sqrt{2\\pi}} \\exp\\left( -\\frac{(x - \\mu)^2}{2\\sigma^2} \\right)
$$

### 2. 📊 矢量图表与流程拓扑 (Mermaid)
\`\`\`mermaid
graph LR
    A[本地 .md 文件] --> B(Mark Scope 离线引擎)
    B --> C{多模态排版与阅读}
    C -->|即时渲染| D[Typora 风格沉浸式编辑]
    C -->|所见即所得| E[富文本式流畅排版]
    C -->|纯净阅读| F[一键极简优雅阅读]
    C --> G[Ctrl+S 原地覆写 / 导出 HTML / PDF]
\`\`\`

### 3. 💻 语法高亮代码块 (Highlight.js)
\`\`\`python
# Mark Scope 离线引擎状态守护
def mark_scope_guard():
    status = "100% Standalone Offline"
    print(f"[{status}] - Zero-Server, 零外部网络依赖，极致保护文档隐私。")
    return True

mark_scope_guard()
\`\`\`

### 4. 📋 任务清单与工程表格
- [x] 100% 离线自包含单文件启动
- [x] Lute 核心离线 AST 解析引擎
- [x] 原地直接覆写保存 (File System Access API) 与安全下载
- [x] 实时防丢失本地快照与崩溃一键恢复
- [x] 树状大纲目录 ToC 实时导航与平滑跳转

| 特性模块 | 运行环境 | 网络外链请求 | 响应表现 |
| :--- | :---: | :---: | :---: |
| **Lute 解析引擎** | 纯客户端 | 0 | 毫秒级即时响应 |
| **KaTeX 数学排版** | 内置 WOFF2 字体 | 0 | 矢量锐利高精呈现 |
| **Mermaid 拓扑图** | 纯客户端 | 0 | 动态渲染拓扑图 |
| **文件安全写盘** | 浏览器沙箱 | 0 | 原地存盘 / 安全导出 |

---
*提示：按 **Ctrl+S** 可直接保存修改；按 **Ctrl+O** 可打开本地 Markdown 文件；点击顶部右上角可一键切换【阅读模式】与【深浅主题】。*
`;

    this.ensureIconScriptStub();
    this.syncContentThemeHref();
    this.vditor = new Vditor('vditor-container', this.buildVditorOptions(this.currentMode, defaultMarkdown, true));
  }

  // Get current markdown plain text
  getContent() {
    return this.vditor ? this.vditor.getValue() : '';
  }

  scheduleTableEnhance() {
    this.tableEnhanceTimers.forEach(id => clearTimeout(id));
    this.tableEnhanceTimers = [50, 200, 500, 1000].map(delay =>
      setTimeout(() => this.tableManager.enhanceAllTables(), delay)
    );
  }

  // Load new document from file or recovery
  loadDocument(text, fileName) {
    if (this.draftManager && this.draftManager.cancelPendingSave) {
      this.draftManager.cancelPendingSave();
    }
    if (this.vditor) {
      this.vditor.setValue(text);
    }
    this.updateFileName(fileName);
    this.draftManager.markClean(text, false);
    this.outline.refreshOutline();
    this.statusbar.onContentChange(text);
    this.scheduleTableEnhance();
  }

  // Restore content from crash draft
  restoreContent(text, fileName) {
    if (this.draftManager && this.draftManager.cancelPendingSave) {
      this.draftManager.cancelPendingSave();
    }
    // Clear any previously bound file handle so Ctrl+S cannot overwrite another file
    if (this.fileIO) {
      this.fileIO.fileHandle = null;
    }
    if (this.vditor) {
      this.vditor.setValue(text);
    }
    this.updateFileName(fileName);
    this.outline.refreshOutline();
    this.statusbar.onContentChange(text);
    this.scheduleTableEnhance();
  }

  updateFileName(name) {
    this.currentFileName = name;
    const titleEl = document.getElementById('current-doc-title');
    if (titleEl) titleEl.textContent = name;
    document.title = `${name} - Mark Scope`;
  }

  // Bind top navbar buttons and dropdowns
  bindHeaderActions() {
    // Open & Save
    document.getElementById('btn-open-file')?.addEventListener('click', () => this.fileIO.openFile());
    document.getElementById('btn-save-file')?.addEventListener('click', () => this.fileIO.saveFile());
    document.getElementById('btn-save-as')?.addEventListener('click', () => this.fileIO.saveFileAs());

    // Export Dropdown
    const exportBtn = document.getElementById('btn-export-dropdown');
    const exportMenu = document.getElementById('export-menu');
    const setExportMenuOpen = (open) => {
      if (!exportMenu) return;
      exportMenu.classList.toggle('show', open);
      if (exportBtn) exportBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    };
    if (exportBtn && exportMenu) {
      exportBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        setExportMenuOpen(!exportMenu.classList.contains('show'));
      });
      document.addEventListener('click', () => setExportMenuOpen(false));
    }

    document.getElementById('action-export-html')?.addEventListener('click', () => {
      setExportMenuOpen(false);
      this.fileIO.exportHTML();
    });

    document.getElementById('action-export-pdf')?.addEventListener('click', () => {
      setExportMenuOpen(false);
      this.fileIO.exportPDF();
    });

    // Theme Toggle
    document.getElementById('btn-toggle-theme')?.addEventListener('click', () => this.toggleTheme());

    // Full Width Toggle
    document.getElementById('btn-toggle-full-width')?.addEventListener('click', () => this.toggleFullWidth());

    // Mode switches
    document.querySelectorAll('.mode-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const targetMode = btn.getAttribute('data-mode');
        this.switchEditorMode(targetMode);
      });
    });

    // Reader Mode
    document.getElementById('btn-reader-mode')?.addEventListener('click', () => this.enterReaderMode());
    document.getElementById('btn-exit-reader-mode')?.addEventListener('click', () => this.exitReaderMode());
  }

  // Toggle Full Width Mode (100% available viewport width)
  toggleFullWidth() {
    this.isFullWidth = !this.isFullWidth;
    document.body.classList.toggle('mode-full-width', this.isFullWidth);

    const fullWidthBtn = document.getElementById('btn-toggle-full-width');
    if (fullWidthBtn) {
      fullWidthBtn.classList.toggle('active-mode', this.isFullWidth);
      fullWidthBtn.setAttribute('aria-pressed', this.isFullWidth ? 'true' : 'false');
      fullWidthBtn.innerHTML = this.isFullWidth ? '<span>📏 适应版心</span>' : '<span>📏 全宽</span>';
    }

    if (this.tableManager) {
      this.tableManager.enhanceAllTables();
    }
    this.showToast(this.isFullWidth ? '已开启正文全宽模式' : '已恢复标准舒适阅读宽度', 'info');
  }

  // Switch between IR, WYSIWYG, and Split View
  switchEditorMode(mode) {
    if (this.currentMode === mode) return;
    const prevMode = this.currentMode;
    const currentVal = this.getContent();

    if (this.draftManager && typeof this.draftManager.flushDraft === 'function') {
      this.draftManager.flushDraft(currentVal);
    }

    this.currentMode = mode;
    document.querySelectorAll('.mode-btn').forEach(b => {
      const active = b.getAttribute('data-mode') === mode;
      b.classList.toggle('active', active);
      b.setAttribute('aria-pressed', active ? 'true' : 'false');
    });

    try {
      if (this.vditor) {
        this.vditor.destroy();
      }
      this.ensureIconScriptStub();
      this.syncContentThemeHref();
      this.initVditorWithMode(mode, currentVal);
    } catch (err) {
      console.error('[MarkScope] Failed to switch editor mode:', err);
      this.currentMode = prevMode;
      document.querySelectorAll('.mode-btn').forEach(b => {
        b.classList.toggle('active', b.getAttribute('data-mode') === prevMode);
      });
      this.showToast('切换编辑模式失败，正在尝试恢复原模式', 'error');
      try {
        this.ensureIconScriptStub();
        this.syncContentThemeHref();
        this.initVditorWithMode(prevMode, currentVal);
      } catch (recoverErr) {
        console.error('[MarkScope] Failed to recover editor:', recoverErr);
      }
    }
  }

  initVditorWithMode(mode, value) {
    this.vditor = new Vditor('vditor-container', this.buildVditorOptions(mode, value, false));
  }

  // Ensure mode switch group exists and is up to date
  ensureModeSwitchGroup() {
    let modeGroup = document.getElementById('mode-switch-group');
    if (!modeGroup) {
      modeGroup = document.createElement('div');
      modeGroup.id = 'mode-switch-group';
      modeGroup.className = 'mode-switch-group';
      modeGroup.innerHTML = `
        <button type="button" class="mode-btn ${this.currentMode === 'ir' ? 'active' : ''}" data-mode="ir" data-tooltip="即时渲染 (Typora 式行内实时排版)" aria-label="即时渲染模式" aria-pressed="${this.currentMode === 'ir' ? 'true' : 'false'}">即时渲染</button>
        <button type="button" class="mode-btn ${this.currentMode === 'wysiwyg' ? 'active' : ''}" data-mode="wysiwyg" data-tooltip="所见即所得 (完全富文本排版)" aria-label="所见即所得模式" aria-pressed="${this.currentMode === 'wysiwyg' ? 'true' : 'false'}">所见即所得</button>
        <button type="button" class="mode-btn ${this.currentMode === 'sv' ? 'active' : ''}" data-mode="sv" data-tooltip="分屏预览 (传统双栏对照)" aria-label="分屏对照模式" aria-pressed="${this.currentMode === 'sv' ? 'true' : 'false'}">分屏对照</button>
      `;
      modeGroup.querySelectorAll('.mode-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          const targetMode = btn.getAttribute('data-mode');
          this.switchEditorMode(targetMode);
        });
      });
    } else {
      modeGroup.querySelectorAll('.mode-btn').forEach(b => {
        const active = b.getAttribute('data-mode') === this.currentMode;
        b.classList.toggle('active', active);
        b.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
    }
    return modeGroup;
  }

  // Mount mode switch buttons to the far left of floating Vditor toolbar
  mountModeSwitchToToolbar() {
    const toolbar = document.querySelector('.vditor-toolbar');
    if (!toolbar) return;
    const modeGroup = this.ensureModeSwitchGroup();
    if (!toolbar.contains(modeGroup)) {
      let divider = toolbar.querySelector('.mode-toolbar-divider');
      if (!divider) {
        divider = document.createElement('div');
        divider.className = 'mode-toolbar-divider';
      }
      toolbar.prepend(divider);
      toolbar.prepend(modeGroup);
    }
  }

  // Track editor focus state to smoothly darken background
  initEditorFocusTracker() {
    const viewport = document.querySelector('.editor-viewport');
    if (!viewport || viewport.dataset.focusTrackerBound) return;
    viewport.dataset.focusTrackerBound = 'true';

    viewport.addEventListener('focusin', () => {
      viewport.classList.add('is-focused');
    });
    viewport.addEventListener('focusout', (e) => {
      if (!viewport.contains(e.relatedTarget)) {
        viewport.classList.remove('is-focused');
      }
    });
  }

  // Toggle Dark / Light Theme
  toggleTheme() {
    this.currentTheme = this.currentTheme === 'dark' ? 'classic' : 'dark';
    const isDark = this.currentTheme === 'dark';
    document.body.classList.toggle('theme-dark', isDark);
    document.body.classList.toggle('theme-light', !isDark);

    const themeBtn = document.getElementById('btn-toggle-theme');
    if (themeBtn) {
      themeBtn.innerHTML = isDark ? '🌙 深色' : '☀️ 明亮';
    }

    this.syncContentThemeHref();
    if (this.vditor) {
      this.vditor.setTheme(this.currentTheme, isDark ? 'dark' : 'light', 'github');
    }
    this.reRenderMermaidDiagrams(isDark);
  }

  initTheme() {
    const isDark = this.currentTheme === 'dark';
    document.body.classList.toggle('theme-dark', isDark);
    document.body.classList.toggle('theme-light', !isDark);
    const themeBtn = document.getElementById('btn-toggle-theme');
    if (themeBtn) {
      themeBtn.innerHTML = isDark ? '🌙 深色' : '☀️ 明亮';
    }
  }

  // Reader Mode
  enterReaderMode() {
    this.isReaderMode = true;
    document.body.classList.add('reader-mode');
    if (this.vditor) this.vditor.disabled();
    this.showToast('已进入沉浸阅读模式（按 Esc 或右下角退出）', 'info');
  }

  exitReaderMode() {
    this.isReaderMode = false;
    document.body.classList.remove('reader-mode');
    if (this.vditor) this.vditor.enable();
    this.showToast('已返回编辑模式', 'info');
  }

  // Keyboard Shortcuts
  bindShortcuts() {
    window.addEventListener('keydown', (e) => {
      // Ctrl+S / Cmd+S: Save
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        e.preventDefault();
        if (e.shiftKey) {
          this.fileIO.saveFileAs();
        } else {
          this.fileIO.saveFile();
        }
      }

      // Ctrl+O / Cmd+O: Open
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'o') {
        e.preventDefault();
        this.fileIO.openFile();
      }

      // Esc: Dismiss diagnostics modal, export dropdown, or exit Reader Mode
      if (e.key === 'Escape') {
        const diagBackdrop = document.getElementById('ms-diag-backdrop');
        if (diagBackdrop && diagBackdrop.classList.contains('show')) {
          this.closeDiagnosticsModal();
          return;
        }
        const exportMenu = document.getElementById('export-menu');
        const exportBtn = document.getElementById('btn-export-dropdown');
        if (exportMenu && exportMenu.classList.contains('show')) {
          exportMenu.classList.remove('show');
          if (exportBtn) exportBtn.setAttribute('aria-expanded', 'false');
          return;
        }
        if (this.isReaderMode) {
          this.exitReaderMode();
        }
      }
    });
  }

  // PWA Service Worker & File Handling API
  initPWA() {
    // Only register service worker over HTTPS or localhost, completely silent on file:///
    if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1')) {
      window.addEventListener('load', () => {
        const swPath = location.pathname.includes('/Deliverables/') ? '../sw.js' : './sw.js';
        navigator.serviceWorker.register(swPath).then((reg) => {
          console.log('[MarkScope] PWA Service Worker registered:', reg.scope);
        }).catch((err) => {
          console.warn('[MarkScope] SW registration note:', err);
        });
      });
    }

    // PWA File Handling API (opens .md files directly when launched as default app)
    if ('launchQueue' in window && 'LaunchParams' in window && 'files' in window.LaunchParams.prototype) {
      window.launchQueue.setConsumer(async (launchParams) => {
        if (!launchParams.files || launchParams.files.length === 0) return;
        try {
          const fileHandle = launchParams.files[0];
          const file = await fileHandle.getFile();
          const text = await file.text();
          this.fileIO.fileHandle = fileHandle;
          this.loadDocument(text, file.name);
          this.showToast(`已通过桌面文件关联打开: ${file.name}`, 'success');
        } catch (err) {
          console.error('[MarkScope] Failed to open file via launchQueue:', err);
        }
      });
    }
  }

  // Shared Fluent 2 Tooltip Controller (replaces native browser title= popups)
  initFluentTooltip() {
    const tooltip = document.getElementById('ms-fluent-tooltip');
    if (!tooltip || tooltip.dataset.initialized) return;
    tooltip.dataset.initialized = 'true';

    let activeTarget = null;

    const hide = () => {
      activeTarget = null;
      tooltip.classList.remove('show');
      tooltip.setAttribute('aria-hidden', 'true');
    };

    const showFor = (el) => {
      const text = el.getAttribute('data-tooltip');
      if (!text) {
        hide();
        return;
      }
      activeTarget = el;
      tooltip.textContent = text;
      tooltip.setAttribute('aria-hidden', 'false');
      tooltip.classList.add('show');

      const rect = el.getBoundingClientRect();
      const tipRect = tooltip.getBoundingClientRect();
      const gap = 8;
      let top = rect.bottom + gap;
      if (top + tipRect.height > window.innerHeight - 8) {
        top = rect.top - tipRect.height - gap;
      }
      if (top < 8) top = 8;

      let left = rect.left + (rect.width - tipRect.width) / 2;
      if (left + tipRect.width > window.innerWidth - 8) {
        left = window.innerWidth - tipRect.width - 8;
      }
      if (left < 8) left = 8;

      tooltip.style.top = `${Math.round(top)}px`;
      tooltip.style.left = `${Math.round(left)}px`;
    };

    document.addEventListener('mouseover', (e) => {
      const target = e.target.closest ? e.target.closest('[data-tooltip]') : null;
      if (target && target !== activeTarget) {
        showFor(target);
      } else if (!target && activeTarget) {
        hide();
      }
    });

    document.addEventListener('mouseout', (e) => {
      if (!activeTarget) return;
      const related = e.relatedTarget;
      if (!related || !activeTarget.contains(related)) {
        const nextTip = related && related.closest ? related.closest('[data-tooltip]') : null;
        if (!nextTip) hide();
      }
    });

    document.addEventListener('focusin', (e) => {
      const target = e.target.closest ? e.target.closest('[data-tooltip]') : null;
      if (target) showFor(target);
    });

    document.addEventListener('focusout', hide);
    document.addEventListener('scroll', hide, true);
    window.addEventListener('resize', hide);
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') hide();
    });
  }

  getDiagnostics() {
    const verEl = document.getElementById('stat-app-version');
    let storageOk = false;
    try {
      const k = '__ms_diag_probe__';
      localStorage.setItem(k, '1');
      localStorage.removeItem(k);
      storageOk = true;
    } catch (e) {
      storageOk = false;
    }
    return {
      version: verEl ? verEl.textContent.trim() : 'Mark Scope',
      protocol: location.protocol,
      origin: location.origin,
      fileSystemAccess: !!(this.fileIO && this.fileIO.hasFSAccess),
      localStorageAvailable: storageOk,
      draftStorageHealthy: !!(this.draftManager && this.draftManager.storageAvailable),
      serviceWorkerSupported: 'serviceWorker' in navigator,
      currentMode: this.currentMode,
      currentTheme: this.currentTheme,
      userAgent: navigator.userAgent,
      libraries: {
        Vditor: '3.11.3 (MIT)',
        Lute: 'go1.21.13 build (Apache-2.0)',
        HighlightJs: '11.7.0 (BSD-3-Clause)',
        KaTeX: '0.16.9 (MIT)',
        Mermaid: '11.16.1 (MIT)',
        AntIcons: 'bundled via Vditor (MIT)'
      },
      recentErrors: this.diagnosticErrors.slice(-20)
    };
  }

  initDiagnosticsModal() {
    const trigger = document.getElementById('stat-app-version');
    const backdrop = document.getElementById('ms-diag-backdrop');
    const closeBtn = document.getElementById('btn-close-diag');
    const dismissBtn = document.getElementById('btn-dismiss-diag');
    const copyBtn = document.getElementById('btn-copy-diag');
    if (!trigger || !backdrop) return;

    trigger.addEventListener('click', () => this.openDiagnosticsModal());
    closeBtn?.addEventListener('click', () => this.closeDiagnosticsModal());
    dismissBtn?.addEventListener('click', () => this.closeDiagnosticsModal());
    backdrop.addEventListener('click', (e) => {
      if (e.target === backdrop) this.closeDiagnosticsModal();
    });
    copyBtn?.addEventListener('click', async () => {
      const payload = JSON.stringify(this.getDiagnostics(), null, 2);
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(payload);
          this.showToast('已复制诊断报告到剪贴板', 'success');
        } else {
          this.showToast('当前环境不支持剪贴板 API，请手动选中复制', 'info');
        }
      } catch (e) {
        this.recordDiagnosticError('copyDiagnostics', e);
        this.showToast('复制诊断报告失败', 'error');
      }
    });
  }

  openDiagnosticsModal() {
    const backdrop = document.getElementById('ms-diag-backdrop');
    const body = document.getElementById('ms-diag-body');
    if (!backdrop || !body) return;

    const info = this.getDiagnostics();
    body.textContent = '';

    const grid = document.createElement('div');
    grid.className = 'ms-diag-grid';
    const rows = [
      ['版本', info.version],
      ['运行协议', info.protocol],
      ['原地覆写 (FSA)', info.fileSystemAccess ? '支持' : '不支持（使用下载保存）'],
      ['本地草稿存储', info.localStorageAvailable ? (info.draftStorageHealthy ? '可用' : '配额异常') : '不可用'],
      ['Service Worker', info.serviceWorkerSupported ? '支持' : '不支持'],
      ['当前模式 / 主题', `${info.currentMode} / ${info.currentTheme}`],
    ];
    rows.forEach(([k, v]) => {
      const kEl = document.createElement('div');
      kEl.className = 'ms-diag-key';
      kEl.textContent = k;
      const vEl = document.createElement('div');
      vEl.className = 'ms-diag-val';
      vEl.textContent = v;
      grid.appendChild(kEl);
      grid.appendChild(vEl);
    });
    body.appendChild(grid);

    const libTitle = document.createElement('div');
    libTitle.className = 'ms-diag-section-title';
    libTitle.textContent = '内联第三方组件（完整许可详见 THIRD_PARTY_NOTICES.md）';
    body.appendChild(libTitle);

    const libBox = document.createElement('pre');
    libBox.className = 'ms-diag-errors';
    libBox.textContent = Object.entries(info.libraries).map(([k, v]) => `${k}: ${v}`).join('\n');
    body.appendChild(libBox);

    const errTitle = document.createElement('div');
    errTitle.className = 'ms-diag-section-title';
    errTitle.textContent = `最近运行期错误（${info.recentErrors.length}/20）`;
    body.appendChild(errTitle);

    const errBox = document.createElement('pre');
    errBox.className = 'ms-diag-errors';
    errBox.textContent = info.recentErrors.length
      ? info.recentErrors.map(e => `[${e.time}] ${e.source}: ${e.message}`).join('\n')
      : '无记录错误';
    body.appendChild(errBox);

    backdrop.classList.add('show');
    backdrop.setAttribute('aria-hidden', 'false');
    document.getElementById('btn-close-diag')?.focus();
  }

  closeDiagnosticsModal() {
    const backdrop = document.getElementById('ms-diag-backdrop');
    if (!backdrop) return;
    backdrop.classList.remove('show');
    backdrop.setAttribute('aria-hidden', 'true');
  }

  // Toast Notification System
  showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const toast = document.createElement('div');
    toast.className = `toast-item toast-${type}`;
    toast.textContent = message;

    container.appendChild(toast);
    setTimeout(() => toast.classList.add('show'), 10);

    setTimeout(() => {
      toast.classList.remove('show');
      setTimeout(() => toast.remove(), 300);
    }, 3000);
  }
}

// Global initialization
window.addEventListener('DOMContentLoaded', () => {
  window.markScopeApp = new MarkScopeApp();
  window.markScopeApp.init();
});
