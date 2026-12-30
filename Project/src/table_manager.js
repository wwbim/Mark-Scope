/**
 * Mark Scope - Advanced Table Engine
 * 1. Overrides Vditor's block/keep-all table layout with true responsive table layout
 * 2. Adaptive Column Balancing Algorithm (eliminates excessive line wrapping and horizontal scrollbars)
 * 3. Interactive Column Resizer via drag-and-drop handles on column borders
 * 4. External floating action pill for Table-Only Full Width Breakout without polluting Markdown AST
 */
class TableManager {
  constructor(app) {
    this.app = app;
    this.resizingData = null;
    this.floatingPill = null;
    this.currentHoveredTable = null;
    this.debounceTimer = null;
    this.hidePillTimer = null;
    this.observer = null;
    this.isEnhancing = false;
  }

  init() {
    this.createFloatingPill();
    this.bindGlobalEvents();
    this.observeEditorTables();
  }

  // Create single shared floating action pill
  createFloatingPill() {
    if (document.getElementById('ms-table-floating-pill')) return;

    const pill = document.createElement('div');
    pill.id = 'ms-table-floating-pill';
    pill.className = 'ms-table-floating-pill';
    pill.innerHTML = `
      <button type="button" class="ms-pill-btn btn-pill-breakout" data-tooltip="让此表格向两侧展开至视口全宽 / 恢复正文宽" aria-label="切换表格全宽">
        <span class="icon" aria-hidden="true">⛶</span> <span class="label">表格全宽</span>
      </button>
      <button type="button" class="ms-pill-btn btn-pill-balance" data-tooltip="重新智能平衡列宽与行高（亦可双击列分割线重置）" aria-label="重新智能平衡表格列宽">
        <span class="icon" aria-hidden="true">⚖️</span> <span class="label">智能平衡</span>
      </button>
    `;

    document.body.appendChild(pill);
    this.floatingPill = pill;

    // Button actions
    const breakoutBtn = pill.querySelector('.btn-pill-breakout');
    const balanceBtn = pill.querySelector('.btn-pill-balance');

    breakoutBtn.onclick = (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (!this.currentHoveredTable) return;
      this.toggleTableBreakout(this.currentHoveredTable, breakoutBtn);
    };

    balanceBtn.onclick = (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (!this.currentHoveredTable) return;
      delete this.currentHoveredTable.dataset.customColWidths;
      this.balanceColumnWidths(this.currentHoveredTable, true);
      this.app.showToast('已重新计算并应用最佳平衡列宽', 'info');
    };

    // Keep pill visible when hovering over pill itself
    pill.addEventListener('mouseenter', () => {
      clearTimeout(this.hidePillTimer);
    });

    pill.addEventListener('mouseleave', () => {
      this.hidePillTimer = setTimeout(() => {
        this.floatingPill.style.display = 'none';
      }, 200);
    });
  }

  // Observe editor for table DOM updates (guarded against self-triggered loops)
  observeEditorTables() {
    const container = document.getElementById('vditor-container');
    if (!container) return;

    this.enhanceAllTables();

    if (this.observer) {
      this.observer.disconnect();
    }

    this.observer = new MutationObserver(() => {
      if (this.isEnhancing || this.resizingData) return;
      clearTimeout(this.debounceTimer);
      this.debounceTimer = setTimeout(() => {
        this.enhanceAllTables();
      }, 150);
    });

    this.observer.observe(container, {
      childList: true,
      subtree: true
    });
  }

  destroy() {
    if (this.observer) {
      this.observer.disconnect();
      this.observer = null;
    }
    clearTimeout(this.debounceTimer);
    clearTimeout(this.hidePillTimer);
    this.resizingData = null;
    document.body.classList.remove('ms-resizing-col');
  }

  // Enhance all tables in the editor
  enhanceAllTables() {
    const container = document.getElementById('vditor-container');
    if (!container || this.isEnhancing) return;

    this.isEnhancing = true;
    try {
      const tables = container.querySelectorAll('table');
      tables.forEach(table => {
        this.enhanceSingleTable(table);
      });
    } finally {
      this.isEnhancing = false;
    }
  }

  enhanceSingleTable(table) {
    if (!table || table.rows.length === 0) return;

    // Force table layout rules
    table.classList.add('ms-balanced-table');
    table.style.display = 'table';
    table.style.width = '100%';
    table.style.tableLayout = 'fixed';
    table.style.borderCollapse = 'collapse';

    // Auto-balance columns
    this.balanceColumnWidths(table);

    // Attach interactive column resizer handles
    this.attachColumnResizers(table);

    // Attach hover listener for floating pill
    if (!table.dataset.pillAttached) {
      table.dataset.pillAttached = 'true';
      table.addEventListener('mouseenter', () => this.showFloatingPillForTable(table));
      table.addEventListener('mouseleave', () => {
        this.hidePillTimer = setTimeout(() => {
          if (this.floatingPill) this.floatingPill.style.display = 'none';
        }, 300);
      });
    }
  }

  showFloatingPillForTable(table) {
    clearTimeout(this.hidePillTimer);
    this.currentHoveredTable = table;

    const rect = table.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return;

    const pill = this.floatingPill;
    pill.style.display = 'flex';

    // Sync breakout button state before measuring pill width
    const breakoutBtn = pill.querySelector('.btn-pill-breakout');
    const isFull = table.classList.contains('table-breakout-full');
    breakoutBtn.querySelector('.label').textContent = isFull ? '适应正文' : '表格全宽';
    breakoutBtn.classList.toggle('active', isFull);

    // Clamp pill below visible header & toolbar so it never occludes chrome
    let minTop = 10;
    const header = document.querySelector('.app-header');
    if (header && getComputedStyle(header).display !== 'none') {
      minTop = Math.max(minTop, Math.ceil(header.getBoundingClientRect().bottom) + 6);
    }
    const toolbar = document.querySelector('.vditor-toolbar');
    if (toolbar && getComputedStyle(toolbar).display !== 'none') {
      minTop = Math.max(minTop, Math.ceil(toolbar.getBoundingClientRect().bottom) + 6);
    }

    const pillH = pill.offsetHeight || 30;
    const pillW = pill.offsetWidth || 180;
    let top = rect.top - pillH - 4;
    if (top < minTop) {
      top = Math.min(Math.max(minTop, rect.top + 6), Math.max(minTop, rect.bottom - pillH - 6));
    }
    const maxTop = Math.max(minTop, window.innerHeight - pillH - 36);
    top = Math.min(top, maxTop);

    const maxLeft = Math.max(10, window.innerWidth - pillW - 12);
    const left = Math.min(maxLeft, Math.max(10, rect.right - pillW - 8));

    pill.style.top = `${Math.round(top)}px`;
    pill.style.left = `${Math.round(left)}px`;
  }

  toggleTableBreakout(table, breakoutBtn) {
    const isFull = table.classList.toggle('table-breakout-full');
    breakoutBtn.querySelector('.label').textContent = isFull ? '适应正文' : '表格全宽';
    breakoutBtn.classList.toggle('active', isFull);

    // Calculate dynamic negative margin based on parent reset padding
    const reset = table.closest('.vditor-reset');
    if (reset) {
      const pad = parseInt(window.getComputedStyle(reset).paddingLeft, 10) || 0;
      const expand = Math.max(0, pad - 16);
      if (isFull && expand > 4) {
        table.style.marginLeft = `-${expand}px`;
        table.style.marginRight = `-${expand}px`;
        table.style.width = `calc(100% + ${expand * 2}px)`;
        table.style.maxWidth = `calc(100% + ${expand * 2}px)`;
      } else {
        table.style.marginLeft = '';
        table.style.marginRight = '';
        table.style.width = '100%';
        table.style.maxWidth = '100%';
      }
    }

    this.balanceColumnWidths(table);
    this.showFloatingPillForTable(table);
  }

  // Requirement 3: Smart Column Width Balancing Algorithm
  balanceColumnWidths(table, force = false) {
    if (table.dataset.customColWidths && !force) {
      return;
    }

    const rows = Array.from(table.rows);
    if (rows.length === 0) return;

    // Skip auto-balancing for tables with merged cells (colspan / rowspan)
    const hasMergedCells = rows.some(row =>
      Array.from(row.cells).some(cell => cell.colSpan > 1 || cell.rowSpan > 1)
    );
    if (hasMergedCells) return;

    const headerCells = Array.from(rows[0].cells);
    const colCount = headerCells.length;
    if (colCount <= 1) return;

    // Collect stats for each column
    const colStats = [];
    let grandTotalChars = 0;

    for (let c = 0; c < colCount; c++) {
      const headerText = headerCells[c] ? headerCells[c].textContent.trim() : '';
      let totalCellChars = 0;
      let maxCellChars = 0;
      let count = 0;

      for (let r = 1; r < rows.length; r++) {
        if (rows[r].cells[c]) {
          const txt = rows[r].cells[c].textContent.trim();
          totalCellChars += txt.length;
          if (txt.length > maxCellChars) maxCellChars = txt.length;
          count++;
        }
      }

      const avgChars = count > 0 ? (totalCellChars / count) : 0;
      grandTotalChars += totalCellChars + headerText.length;
      colStats.push({
        hLen: headerText.length,
        avgLen: avgChars,
        maxLen: maxCellChars
      });
    }

    // Calculate intelligent weights
    // Columns with only dates/codes get compact proportions, rich columns get larger proportions
    const rawWeights = colStats.map(s => {
      const headerBase = Math.min(26, Math.max(12, s.hLen * 0.9));
      const contentFactor = Math.pow(Math.max(0, s.avgLen - 6), 0.6) * 7.0 + Math.pow(Math.max(0, s.maxLen - 12), 0.4) * 5.0;
      return headerBase + contentFactor;
    });

    const sumWeights = rawWeights.reduce((a, b) => a + b, 0) || 1;
    const minColPct = Math.max(4, Math.min(10, Math.floor(100 / (colCount * 1.8))));

    let colPcts = rawWeights.map(w => Math.max(minColPct, Math.round((w / sumWeights) * 100)));
    let sumPcts = colPcts.reduce((a, b) => a + b, 0);

    // Normalize exact sum to 100% without driving any column <= 0%
    if (sumPcts > 100) {
      let excess = sumPcts - 100;
      const order = colPcts
        .map((v, i) => ({ v, i }))
        .sort((a, b) => b.v - a.v);
      let guard = 0;
      while (excess > 0 && guard < 500) {
        guard++;
        let reduced = false;
        for (const item of order) {
          if (excess <= 0) break;
          if (colPcts[item.i] > minColPct) {
            colPcts[item.i] -= 1;
            excess -= 1;
            reduced = true;
          }
        }
        if (!reduced) {
          // Last-resort clamp so every column stays strictly positive
          for (const item of order) {
            if (excess <= 0) break;
            if (colPcts[item.i] > 1) {
              colPcts[item.i] -= 1;
              excess -= 1;
            }
          }
        }
      }
    } else if (sumPcts < 100) {
      colPcts[colPcts.length - 1] += (100 - sumPcts);
    }

    // Apply widths directly on header cells (table-layout: fixed).
    // IMPORTANT: Never inject <colgroup> into Vditor's editable DOM — Lute HTML2Md
    // drops the entire <table> when <colgroup> is present inside <table>!
    const existingColgroup = table.querySelector('colgroup');
    if (existingColgroup) {
      existingColgroup.remove();
    }

    headerCells.forEach((th, idx) => {
      th.style.width = `${colPcts[idx]}%`;
      th.setAttribute('data-col-index', idx);
    });
  }

  // Requirement 2: Attach interactive draggable column border resizers
  attachColumnResizers(table) {
    const rows = table.rows;
    if (rows.length === 0) return;

    const headerCells = Array.from(rows[0].cells);
    const colCount = headerCells.length;

    headerCells.forEach((th, idx) => {
      th.style.position = 'relative';
      th.style.overflow = 'visible';

      if (idx === colCount - 1) {
        const staleHandle = th.querySelector('.ms-col-resizer');
        if (staleHandle) staleHandle.remove();
        return; // Last column doesn't need right-edge handle
      }

      let handle = th.querySelector('.ms-col-resizer');
      if (!handle) {
        handle = document.createElement('div');
        handle.className = 'ms-col-resizer';
        handle.setAttribute('data-tooltip', '拖拽调节列宽（双击重置为最佳平衡列宽）');
        handle.setAttribute('aria-label', '拖拽调节列宽');
        th.appendChild(handle);

        handle.addEventListener('mousedown', (e) => {
          e.preventDefault();
          e.stopPropagation();
          this.startColumnResize(e, table, idx);
        });

        handle.addEventListener('dblclick', (e) => {
          e.preventDefault();
          e.stopPropagation();
          delete table.dataset.customColWidths;
          this.balanceColumnWidths(table, true);
          this.app.showToast('已重置此表格为最佳平衡列宽', 'info');
        });
      }
    });
  }

  startColumnResize(e, table, colIndex) {
    if (!table || !table.isConnected) return;
    const tableWidth = table.offsetWidth;
    if (!tableWidth || tableWidth <= 0) return;

    const ths = Array.from(table.rows[0].cells);
    if (!ths[colIndex] || !ths[colIndex + 1]) return;

    const w1 = ths[colIndex].offsetWidth;
    const w2 = ths[colIndex + 1].offsetWidth;

    this.resizingData = {
      table,
      ths,
      colIndex,
      startX: e.clientX,
      startW1: w1,
      startW2: w2,
      tableWidth
    };

    document.body.classList.add('ms-resizing-col');
  }

  stopColumnResize() {
    if (this.resizingData) {
      document.body.classList.remove('ms-resizing-col');
      this.resizingData = null;
    }
  }

  bindGlobalEvents() {
    window.addEventListener('mousemove', (e) => {
      if (!this.resizingData) return;

      const { table, ths, colIndex, startX, startW1, startW2, tableWidth } = this.resizingData;
      if (!table || !table.isConnected || !tableWidth || tableWidth <= 0) {
        this.stopColumnResize();
        return;
      }

      e.preventDefault();
      const deltaX = e.clientX - startX;

      const minPx = 45;
      let newW1 = Math.max(minPx, startW1 + deltaX);
      let newW2 = Math.max(minPx, startW2 - deltaX);

      if (newW1 === minPx) newW2 = Math.max(minPx, (startW1 + startW2) - minPx);
      if (newW2 === minPx) newW1 = Math.max(minPx, (startW1 + startW2) - minPx);

      const pct1 = ((newW1 / tableWidth) * 100).toFixed(1);
      const pct2 = ((newW2 / tableWidth) * 100).toFixed(1);

      if (ths[colIndex]) ths[colIndex].style.width = `${pct1}%`;
      if (ths[colIndex + 1]) ths[colIndex + 1].style.width = `${pct2}%`;

      table.dataset.customColWidths = 'true';
    });

    window.addEventListener('mouseup', () => this.stopColumnResize());
    window.addEventListener('blur', () => this.stopColumnResize());
  }
}
