import React from 'react';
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
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 bg-light-inverse-surface/40 flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-label="Lịch sử hội thoại"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside className="animate-surface-enter bg-light-surface-container-lowest border-l border-light-outline-variant w-full max-w-sm h-full flex flex-col">
        <header className="px-gutter-lg py-gutter-md border-b border-light-outline-variant flex items-center justify-between gap-gutter-sm">
          <div className="flex flex-col">
            <h2 className="font-title text-title-lg text-light-on-surface">Lịch sử hội thoại</h2>
            <span className="font-label text-label-sm text-light-outline">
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

        <div className="p-gutter-md border-b border-light-outline-variant">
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
        </div>

        <div className="flex-1 overflow-y-auto p-gutter-md flex flex-col gap-gutter-sm">
          {conversations.length === 0 ? (
            <p className="font-body text-body-md text-light-outline text-center py-gutter-xl">
              Bạn chưa có lịch sử hỏi đáp nào.
            </p>
          ) : (
            conversations.map((conv) => {
              const isActive = conv.id === activeId;
              return (
                <div
                  key={conv.id}
                  className={`group rounded-md border p-gutter-md flex items-start justify-between gap-gutter-sm transition-colors duration-state-change ${
                    isActive
                      ? 'bg-light-surface-container-low border-light-primary'
                      : 'bg-light-surface-container-lowest border-light-outline-variant hover:border-light-primary/60'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => {
                      onSelect(conv.id);
                      onClose();
                    }}
                    className="flex-1 text-left flex flex-col gap-gutter-xs focus-visible:outline-none"
                  >
                    <span className="font-label text-label-lg text-light-on-surface line-clamp-2">
                      {conv.title}
                    </span>
                    <span className="font-label text-label-sm text-light-outline">
                      {conv.updatedAt} · {conv.messages.length} tin nhắn
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onDelete(conv.id)}
                    aria-label="Xóa hội thoại"
                    className="w-8 h-8 rounded inline-flex items-center justify-center text-light-outline hover:bg-light-error-container hover:text-light-on-error-container transition-colors shrink-0"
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
