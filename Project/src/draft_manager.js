/**
 * Mark Scope - Draft & Crash Recovery Manager
 * Manages real-time localStorage snapshots, exact dirty-state tracking,
 * beforeunload protection, and crash-recovery banner notifications.
 */
class DraftManager {
  constructor(app) {
    this.app = app;
    this.storageKey = 'mark_scope_crash_draft_v1';
    this.isDirty = false;
    this.saveDebounceTimer = null;
    this.lastSavedContent = '';
    this.storageAvailable = true;
    this.storageWarned = false;
  }

  init() {
    this.bindBeforeUnload();
    this.checkForRecoverableDraft();
  }

  cancelPendingSave() {
    if (this.saveDebounceTimer) {
      clearTimeout(this.saveDebounceTimer);
      this.saveDebounceTimer = null;
    }
  }

  // Triggered on every user input in the editor
  onContentChange(content) {
    const text = typeof content === 'string' ? content : '';
    const isNowDirty = (text !== this.lastSavedContent);

    if (this.isDirty !== isNowDirty) {
      this.isDirty = isNowDirty;
      this.updateDirtyUI();
    }

    // Capture filename snapshot immediately to avoid race when switching documents
    const snapshotFileName = this.app.currentFileName || '未命名文档.md';
    this.cancelPendingSave();
    this.saveDebounceTimer = setTimeout(() => {
      this.saveDebounceTimer = null;
      this.saveDraftSnapshot(text, snapshotFileName);
    }, 300);
  }

  // Commit draft to localStorage
  saveDraftSnapshot(content, fileNameSnapshot = null) {
    try {
      const data = {
        fileName: fileNameSnapshot || this.app.currentFileName || '未命名文档.md',
        content: typeof content === 'string' ? content : '',
        timestamp: Date.now(),
        isDirty: this.isDirty
      };
      localStorage.setItem(this.storageKey, JSON.stringify(data));
      this.storageAvailable = true;
      if (this.app.statusbar) {
        this.app.statusbar.updateDraftStatus(this.isDirty ? '草稿已缓存' : '已存盘', this.isDirty, true);
      }
    } catch (e) {
      this.storageAvailable = false;
      console.warn('[MarkScope] Draft storage quota exceeded or unavailable:', e);
      if (this.app.recordDiagnosticError) {
        this.app.recordDiagnosticError('draftStorage', e);
      }
      if (this.app.statusbar) {
        this.app.statusbar.updateDraftStatus('草稿缓存不可用', this.isDirty, false);
      }
      if (!this.storageWarned) {
        this.storageWarned = true;
        this.app.showToast('⚠️ 本地草稿缓存不可用或已超出配额，请及时按 Ctrl+S 存盘', 'error');
      }
    }
  }

  // Immediately flush any pending debounced draft snapshot
  flushDraft(content) {
    this.cancelPendingSave();
    const text = typeof content === 'string' ? content : this.app.getContent();
    const isNowDirty = (text !== this.lastSavedContent);
    if (this.isDirty !== isNowDirty) {
      this.isDirty = isNowDirty;
      this.updateDirtyUI();
    }
    if (isNowDirty) {
      this.saveDraftSnapshot(text, this.app.currentFileName || '未命名文档.md');
    }
  }

  // Mark content as committed to disk/file
  markClean(content, recordSaveTime = true) {
    this.cancelPendingSave();
    const text = typeof content === 'string' ? content : '';
    this.lastSavedContent = text;
    this.isDirty = false;
    this.updateDirtyUI(recordSaveTime);
    this.saveDraftSnapshot(text, this.app.currentFileName || '未命名文档.md');
  }

  updateDirtyUI(recordSaveTime = false) {
    const dirtyBadge = document.getElementById('file-dirty-indicator');
    if (dirtyBadge) {
      dirtyBadge.style.display = this.isDirty ? 'inline-block' : 'none';
    }
    const saveBtn = document.getElementById('btn-save-file');
    if (saveBtn) {
      saveBtn.classList.toggle('btn-highlight-save', this.isDirty);
    }
    if (this.app.statusbar) {
      this.app.statusbar.updateDirtyState(this.isDirty, recordSaveTime);
    }
  }

  // Check if a crash draft exists on startup (with strict type validation)
  checkForRecoverableDraft() {
    try {
      const raw = localStorage.getItem(this.storageKey);
      if (!raw) return;
      const data = JSON.parse(raw);

      if (
        data &&
        typeof data === 'object' &&
        typeof data.content === 'string' &&
        data.content.trim().length > 0 &&
        data.isDirty === true
      ) {
        const safeFileName = (typeof data.fileName === 'string' && data.fileName.trim())
          ? data.fileName
          : '未命名文档.md';
        const safeTimestamp = (typeof data.timestamp === 'number' && Number.isFinite(data.timestamp))
          ? data.timestamp
          : 0;
        const timeAgo = this.formatTimeAgo(safeTimestamp);
        this.showRecoveryBanner(safeFileName, timeAgo, data.content);
      }
    } catch (e) {
      console.warn('[MarkScope] Failed to inspect crash draft:', e);
      if (this.app.recordDiagnosticError) {
        this.app.recordDiagnosticError('draftInspect', e);
      }
    }
  }

  showRecoveryBanner(fileName, timeAgo, content) {
    const banner = document.getElementById('crash-recovery-banner');
    if (!banner) return;

    const descEl = document.getElementById('recovery-banner-desc');
    if (descEl) {
      descEl.textContent = `检测到崩溃/意外退出前未保存的草稿（文件：${fileName}，缓存于 ${timeAgo}）。是否立即恢复？`;
    }

    const restoreBtn = document.getElementById('btn-restore-draft');
    const discardBtn = document.getElementById('btn-discard-draft');

    if (restoreBtn) {
      restoreBtn.onclick = () => {
        this.app.restoreContent(content, fileName);
        this.isDirty = true;
        this.updateDirtyUI();
        banner.style.display = 'none';
        this.app.showToast('✅ 草稿已恢复，请按 Ctrl+S 存盘！', 'success');
      };
    }

    if (discardBtn) {
      discardBtn.onclick = () => {
        this.clearDraftSnapshot();
        banner.style.display = 'none';
        this.app.showToast('已放弃历史草稿', 'info');
      };
    }

    banner.style.display = 'flex';
  }

  clearDraftSnapshot() {
    try {
      localStorage.removeItem(this.storageKey);
    } catch (e) {
      console.warn('[MarkScope] Failed to clear draft snapshot:', e);
      if (this.app.recordDiagnosticError) {
        this.app.recordDiagnosticError('draftClear', e);
      }
    }
  }

  formatTimeAgo(timestamp) {
    if (!timestamp) return '不久前';
    const diff = Math.max(0, Math.floor((Date.now() - timestamp) / 1000));
    if (diff < 60) return `${diff}秒前`;
    if (diff < 3600) return `${Math.floor(diff / 60)}分钟前`;
    if (diff < 86400) return `${Math.floor(diff / 3600)}小时前`;
    return new Date(timestamp).toLocaleDateString();
  }

  bindBeforeUnload() {
    window.addEventListener('beforeunload', (e) => {
      if (this.isDirty) {
        e.preventDefault();
        e.returnValue = '您有未保存的文档修改，确定要退出吗？';
        return e.returnValue;
      }
    });
  }
}
