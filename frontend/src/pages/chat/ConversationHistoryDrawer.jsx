import React, { useMemo, useState } from 'react';
import Button from '../../components/Button.jsx';

export function ConversationHistoryDrawer({
  open,
  onClose,
  conversations,
  activeId,
  onSelect,
  onNew,
  onDelete,
}) {
  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return conversations;
    return conversations.filter((conv) => (conv.title || '').toLowerCase().includes(q));
  }, [conversations, query]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-label="Lịch sử hội thoại"
    >
      <div
        className="fixed inset-0 bg-slate-950/55 backdrop-blur-sm animate-fade-in"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside className="relative z-10 animate-slide-in-right bg-white dark:bg-[#121212] border-l border-slate-200 dark:border-neutral-800 w-full max-w-sm h-full flex flex-col shadow-modal">
        <header className="px-5 py-4 border-b border-slate-200/80 dark:border-neutral-800 flex items-center justify-between gap-3">
          <div className="flex flex-col">
            <h2 className="font-title text-title-lg text-slate-900 dark:text-white">
              Lịch sử hội thoại
            </h2>
            <span className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
              {conversations.length} cuộc trò chuyện đã lưu
            </span>
          </div>
          <Button
            variant="ghost"
            size="icon"
            icon="close"
            aria-label="Đóng lịch sử"
            onClick={onClose}
          />
        </header>

        <div className="p-4 border-b border-slate-100 dark:border-neutral-800/80 flex flex-col gap-3">
          <Button
            variant="primary"
            icon="add"
            className="w-full"
            onClick={() => {
              onNew();
              onClose();
            }}
          >
            Bắt đầu cuộc hỏi mới
          </Button>

          <label className="relative flex items-center" htmlFor="drawer-conv-search">
            <span className="sr-only">Tìm cuộc trò chuyện</span>
            <span
              className="material-symbols-outlined text-[18px] text-slate-400 absolute left-3 pointer-events-none"
              aria-hidden="true"
            >
              search
            </span>
            <input
              id="drawer-conv-search"
              name="conversationSearch"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Tìm theo tiêu đề hội thoại..."
              className="w-full rounded-xl bg-slate-50 dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 pl-9 pr-3 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 placeholder:text-slate-400 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
            />
          </label>
        </div>

        <div className="flex-1 overflow-y-auto p-4 flex flex-col gap-2">
          {filtered.length === 0 ? (
            <p className="font-body text-body-md text-slate-400 dark:text-neutral-500 text-center py-10">
              {conversations.length === 0
                ? 'Bạn chưa có lịch sử hỏi đáp nào.'
                : 'Không tìm thấy cuộc trò chuyện phù hợp.'}
            </p>
          ) : (
            filtered.map((conv) => {
              const isActive = conv.id === activeId;
              return (
                <div
                  key={conv.id}
                  className={`group rounded-xl border p-3 flex items-start justify-between gap-2 transition-all ${
                    isActive
                      ? 'bg-blue-50/70 dark:bg-blue-500/15 border-blue-300 dark:border-blue-500/40'
                      : 'bg-white dark:bg-neutral-900/50 border-slate-200/80 dark:border-neutral-800 hover:border-blue-300 dark:hover:border-neutral-700'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => {
                      onSelect(conv.id);
                      onClose();
                    }}
                    className="flex-1 min-w-0 text-left flex flex-col gap-1 focus-visible:outline-none"
                  >
                    <span className="font-label text-label-md text-slate-900 dark:text-neutral-100 line-clamp-2">
                      {conv.title}
                    </span>
                    <span className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                      {conv.updatedAt} · {conv.messages.length} tin nhắn
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onDelete(conv.id)}
                    aria-label="Xóa hội thoại"
                    className="w-8 h-8 rounded-lg inline-flex items-center justify-center text-slate-400 hover:bg-rose-50 dark:hover:bg-rose-500/15 hover:text-rose-600 dark:hover:text-rose-400 transition-colors shrink-0"
                  >
                    <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                      delete_outline
                    </span>
                  </button>
                </div>
              );
            })
          )}
        </div>
      </aside>
    </div>
  );
}

export default ConversationHistoryDrawer;
