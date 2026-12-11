import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { useKnowledge } from '../../contexts/KnowledgeContext.jsx';
import { QUICK_SUGGESTIONS } from '../../services/mockData.js';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import { LoadingState, StatusBanner } from '../../components/StateFeedback.jsx';
import { IS_MOCK_MODE } from '../../services/apiClient.js';
import SourceExcerptModal from './SourceExcerptModal.jsx';
import ConversationHistoryDrawer from './ConversationHistoryDrawer.jsx';

export function ChatPage() {
  const { user, permissions } = useAuth();
  const {
    conversations,
    activeConversationId,
    setActiveConversationId,
    startNewConversation,
    askQuestion,
    rateMessage,
    deleteConversation,
    loadingStates,
    errorStates,
  } = useKnowledge();

  const location = useLocation();
  const [question, setQuestion] = useState('');
  const [isAsking, setIsAsking] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [activeCitation, setActiveCitation] = useState(null);
  const [copiedId, setCopiedId] = useState(null);
  const [historyOpen, setHistoryOpen] = useState(false);

  const inputRef = useRef(null);
  const bottomAnchorRef = useRef(null);

  // Lọc hội thoại thuộc về người dùng hiện tại (trong Real API, Backend đã cô lập theo JWT)
  const visibleConversations = useMemo(() => {
    if (!user) return [];
    if (!IS_MOCK_MODE || user.role === 'ADMIN') return conversations;
    const own = conversations.filter((c) => c.userId === user.id || c.id === activeConversationId);
    return own.length > 0 ? own : conversations.slice(0, 1);
  }, [conversations, user, activeConversationId]);

  const activeConversation = useMemo(() => {
    if (!activeConversationId) return null;
    return visibleConversations.find((c) => c.id === activeConversationId) || null;
  }, [visibleConversations, activeConversationId]);

  useEffect(() => {
    const prefill = location.state?.prefillQuestion;
    if (prefill) {
      setQuestion(prefill);
      inputRef.current?.focus();
    }
  }, [location.state]);

  async function handleSubmit(e) {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || isAsking) return;

    setErrorMsg('');
    setQuestion('');
    setIsAsking(true);

    try {
      await askQuestion({ question: trimmed, user });
      window.setTimeout(() => {
        bottomAnchorRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
      }, 60);
    } catch (err) {
      setErrorMsg(err.message || 'Không thể gửi câu hỏi lúc này. Vui lòng thử lại.');
      setQuestion(trimmed);
    } finally {
      setIsAsking(false);
    }
  }

  function handleSuggestionClick(text) {
    setQuestion(text);
    inputRef.current?.focus();
  }

  async function handleNewChat() {
    setErrorMsg('');
    try {
      await startNewConversation(user?.id);
      setQuestion('');
      inputRef.current?.focus();
    } catch (err) {
      setErrorMsg(err.message || 'Không thể tạo cuộc hỏi mới.');
    }
  }

  async function handleCopyAnswer(msg) {
    const lines = [msg.lead, msg.summary, ...(msg.bullets || []).map((b) => `- ${b}`)].filter(
      Boolean
    );
    const fullText = lines.join('\n');
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(fullText);
      }
    } catch {
      // Bỏ qua nếu trình duyệt hạn chế quyền clipboard trong HTTP local
    }
    setCopiedId(msg.id);
    window.setTimeout(() => {
      setCopiedId((curr) => (curr === msg.id ? null : curr));
    }, 1800);
  }

  const messages = activeConversation?.messages || [];

  return (
    <div className="flex-1 flex flex-col">
      {/* Main Workspace (Exact Stitch max-w-4xl centered workspace) */}
      <main className="flex-1 max-w-4xl w-full mx-auto px-gutter-lg py-gutter-xl flex flex-col gap-gutter-lg">
        {/* Friendly Intro & Quick Suggestions */}
        <section className="flex flex-col gap-gutter-md">
          <div className="flex flex-wrap items-end justify-between gap-gutter-md">
            <div className="flex flex-col gap-gutter-xs">
              <h1 className="font-display text-headline-lg text-light-on-surface text-balance">
                Hỏi nhanh quy trình &amp; chính sách
              </h1>
              <p className="font-body text-body-md text-light-on-surface-variant text-pretty">
                Trợ lý chỉ trả lời dựa trên tài liệu nội bộ công ty đã duyệt và luôn đính kèm
                trang trích dẫn.
              </p>
            </div>
            <div className="flex items-center gap-gutter-sm">
              <Button
                variant="secondary"
                icon="history"
                onClick={() => setHistoryOpen(true)}
                className="px-gutter-md"
              >
                Lịch sử ({visibleConversations.length})
              </Button>
              <Button
                variant="secondary"
                icon="add"
                onClick={handleNewChat}
                className="px-gutter-md"
              >
                Cuộc hỏi mới
              </Button>
            </div>
          </div>

          {/* Suggested Questions */}
          <div className="flex flex-wrap items-center gap-gutter-sm" aria-label="Câu hỏi gợi ý">
            <span className="font-label text-label-sm text-light-outline">Gợi ý nhanh:</span>
            {QUICK_SUGGESTIONS.map((item) => (
              <button
                key={item.label}
                type="button"
                onClick={() => handleSuggestionClick(item.question)}
                className="px-gutter-md py-gutter-xs rounded-full bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface-variant hover:border-light-primary hover:text-light-primary transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary"
              >
                <span className="font-label text-label-md">{item.label}</span>
              </button>
            ))}
          </div>
        </section>

        {(errorMsg || errorStates.conversations) && (
          <StatusBanner
            tone="error"
            message={errorMsg || errorStates.conversations}
            onClose={() => setErrorMsg('')}
          />
        )}

        {/* Conversation Thread */}
        <section aria-label="Nội dung hỏi đáp" className="flex flex-col gap-gutter-lg">
          {loadingStates.conversations && conversations.length === 0 ? (
            <LoadingState message="Đang tải lịch sử hội thoại..." />
          ) : messages.length === 0 ? (
            <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-xl flex flex-col gap-gutter-md">
              <div className="flex items-center gap-gutter-sm">
                <div className="w-10 h-10 rounded-full bg-light-surface-container text-light-primary flex items-center justify-center">
                  <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
                    menu_book
                  </span>
                </div>
                <div>
                  <h2 className="font-title text-title-md text-light-on-surface">
                    Xin chào {user?.fullName}, bạn cần tra cứu quy định gì?
                  </h2>
                  <p className="font-body text-body-md text-light-on-surface-variant">
                    Chọn một câu hỏi mẫu bên dưới hoặc gõ tình huống của khách hàng vào ô nhập.
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-md">
                {[
                  'Khách hàng làm mất hóa đơn giấy nhưng còn tin nhắn xác nhận đơn hàng thì có được đổi trả sản phẩm trong 7 ngày không?',
                  'Thời gian bảo hành máy lọc không khí là bao lâu?',
                  'Khách hàng hủy đơn khi đang giao thì hoàn tiền thế nào?',
                  'Hạn mức phê duyệt hoàn tiền ngoại lệ của Trưởng nhóm là bao nhiêu?',
                ].map((sample) => (
                  <button
                    key={sample}
                    type="button"
                    onClick={() => handleSuggestionClick(sample)}
                    className="text-left bg-light-surface-container-low border border-light-outline-variant rounded-md p-gutter-md flex flex-col gap-gutter-xs hover:border-light-primary hover:bg-light-surface-container transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary"
                  >
                    <div className="flex items-start gap-gutter-sm">
                      <span
                        className="material-symbols-outlined text-[18px] text-light-primary mt-0.5 shrink-0"
                        aria-hidden="true"
                      >
                        help_outline
                      </span>
                      <span className="font-label text-label-lg text-light-on-surface">
                        {sample}
                      </span>
                    </div>
                    <span className="font-body text-label-sm text-light-outline pl-7">
                      Bấm để điền câu hỏi nhanh
                    </span>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => {
              if (msg.role === 'user') {
                return (
                  <div key={msg.id} className="flex justify-end animate-surface-enter">
                    <div className="max-w-2xl bg-light-primary text-light-on-primary rounded-lg px-gutter-lg py-gutter-md">
                      <p className="font-body text-body-lg text-pretty">{msg.text}</p>
                    </div>
                  </div>
                );
              }

              return (
                <article
                  key={msg.id}
                  className="animate-surface-enter bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md"
                >
                  {/* Answer Header */}
                  <header className="flex flex-wrap items-center justify-between gap-gutter-sm pb-gutter-sm border-b border-light-outline-variant">
                    <div className="flex items-center gap-gutter-sm">
                      <div className="w-8 h-8 rounded-full bg-light-surface-container text-light-primary flex items-center justify-center">
                        <span
                          className="material-symbols-outlined text-[18px]"
                          aria-hidden="true"
                        >
                          verified
                        </span>
                      </div>
                      <span className="font-title text-title-md text-light-on-surface">
                        Trợ lý KnowDesk
                      </span>
                    </div>
                    <StatusBadge
                      tone={msg.grounded ? 'ready' : 'processing'}
                      icon={msg.grounded ? 'check_circle' : 'info'}
                    >
                      {msg.badgeLabel}
                    </StatusBadge>
                  </header>

                  {/* Answer Body */}
                  <div className="flex flex-col gap-gutter-sm max-w-prose">
                    <p className="font-body text-body-lg text-light-on-surface text-pretty">
                      {msg.lead && <strong>{msg.lead} </strong>}
                      {msg.summary}
                    </p>
                    {msg.bullets?.length > 0 && (
                      <ul className="list-disc pl-gutter-lg flex flex-col gap-gutter-xs text-light-on-surface">
                        {msg.bullets.map((bullet, idx) => (
                          <li key={idx}>
                            <span className="font-body text-body-md text-pretty">{bullet}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {/* RAG Source Citations */}
                  {msg.citations?.length > 0 && (
                    <div className="flex flex-col gap-gutter-sm pt-gutter-sm">
                      <span className="font-label text-label-md text-light-on-surface-variant">
                        Nguồn tham khảo từ kho tài liệu (bấm để xem đoạn trích):
                      </span>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-md items-stretch">
                        {msg.citations.map((cit, idx) => (
                          <div
                            key={`${cit.docId}-${idx}`}
                            role="button"
                            tabIndex={0}
                            onClick={() => setActiveCitation(cit)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter' || e.key === ' ') {
                                e.preventDefault();
                                setActiveCitation(cit);
                              }
                            }}
                            className="h-full bg-light-surface-container-low border border-light-outline-variant rounded-md p-gutter-md flex flex-col justify-between gap-gutter-xs hover:border-light-primary hover:bg-light-surface-container transition-colors duration-state-change cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary"
                          >
                            <header className="flex items-start gap-gutter-sm">
                              <span
                                className="material-symbols-outlined text-[20px] text-light-primary shrink-0 mt-0.5"
                                aria-hidden="true"
                              >
                                description
                              </span>
                              <div className="flex flex-col gap-gutter-xs">
                                <h3 className="font-label text-label-lg text-light-on-surface">
                                  {cit.docTitle}
                                </h3>
                                <span className="font-mono text-mono-sm text-light-on-surface-variant">
                                  {cit.location}
                                </span>
                              </div>
                            </header>
                            <p className="font-body text-body-md text-light-on-surface-variant text-pretty">
                              {cit.preview}
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Action Footer */}
                  <footer className="flex flex-wrap items-center justify-between gap-gutter-sm pt-gutter-md border-t border-light-outline-variant">
                    <div className="flex flex-wrap items-center gap-gutter-sm">
                      <span className="font-label text-label-sm text-light-outline">
                        Câu trả lời này có rõ ràng không?
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          rateMessage({
                            conversationId: activeConversation.id,
                            messageId: msg.id,
                            rating: 'up',
                          })
                        }
                        className={`inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded border transition-colors duration-state-change ${
                          msg.feedback === 'up'
                            ? 'bg-light-secondary-container border-light-secondary text-light-on-secondary-container'
                            : 'border-light-outline-variant text-light-on-surface-variant hover:bg-light-surface-container-low'
                        }`}
                      >
                        <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
                          thumb_up
                        </span>
                        <span className="font-label text-label-sm">Hữu ích</span>
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          rateMessage({
                            conversationId: activeConversation.id,
                            messageId: msg.id,
                            rating: 'down',
                          })
                        }
                        className={`inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded border transition-colors duration-state-change ${
                          msg.feedback === 'down'
                            ? 'bg-light-error-container border-light-error text-light-on-error-container'
                            : 'border-light-outline-variant text-light-on-surface-variant hover:bg-light-surface-container-low'
                        }`}
                      >
                        <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
                          thumb_down
                        </span>
                        <span className="font-label text-label-sm">Chưa đúng ý</span>
                      </button>
                    </div>

                    <button
                      type="button"
                      onClick={() => handleCopyAnswer(msg)}
                      className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded bg-light-surface-container-low text-light-primary hover:bg-light-surface-container transition-colors duration-state-change"
                    >
                      <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
                        {copiedId === msg.id ? 'check' : 'content_copy'}
                      </span>
                      <span className="font-label text-label-md">
                        {copiedId === msg.id ? 'Đã sao chép' : 'Sao chép câu trả lời'}
                      </span>
                    </button>
                  </footer>
                </article>
              );
            })
          )}

          {isAsking && (
            <article className="animate-surface-enter bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex items-center gap-gutter-md">
              <div className="w-8 h-8 rounded-full bg-light-surface-container text-light-primary flex items-center justify-center shrink-0">
                <span
                  className="material-symbols-outlined text-[18px] animate-spin"
                  aria-hidden="true"
                >
                  progress_activity
                </span>
              </div>
              <div className="flex flex-col">
                <span className="font-label text-label-lg text-light-on-surface">
                  Đang tra cứu trong kho tài liệu nội bộ...
                </span>
                <span className="font-body text-label-sm text-light-outline">
                  Đang kiểm tra các tài liệu bạn được phép xem và đối chiếu đoạn trích dẫn.
                </span>
              </div>
            </article>
          )}

          <div ref={bottomAnchorRef} />
        </section>
      </main>

      {/* Bottom Question Input Dock */}
      <div className="sticky bottom-0 z-20 bg-light-surface/95 backdrop-blur-sm border-t border-light-outline-variant py-gutter-md">
        <form onSubmit={handleSubmit} className="max-w-4xl mx-auto px-gutter-lg">
          <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-sm flex flex-col sm:flex-row items-stretch sm:items-center gap-gutter-sm focus-within:border-light-primary focus-within:ring-2 focus-within:ring-light-primary/20">
            <label htmlFor="questionInput" className="sr-only">
              Nhập câu hỏi của bạn
            </label>
            <input
              ref={inputRef}
              id="questionInput"
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={isAsking}
              placeholder="Nhập câu hỏi bằng tiếng Việt tự nhiên (ví dụ: Khách muốn đổi size áo thì làm thế nào?)..."
              className="flex-1 border-0 bg-transparent px-gutter-sm py-gutter-sm font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:ring-0 focus:outline-none"
            />
            <Button
              type="submit"
              variant="primary"
              icon="send"
              disabled={isAsking || !question.trim()}
              className="shrink-0"
            >
              {isAsking ? 'Đang tìm...' : 'Gửi câu hỏi'}
            </Button>
          </div>
        </form>
      </div>

      {/* Modals & Drawers */}
      <SourceExcerptModal
        citation={activeCitation}
        onClose={() => setActiveCitation(null)}
        canViewDocument={permissions.canManageDocuments}
      />

      <ConversationHistoryDrawer
        open={historyOpen}
        onClose={() => setHistoryOpen(false)}
        conversations={visibleConversations}
        activeId={activeConversation?.id}
        onSelect={setActiveConversationId}
        onNew={handleNewChat}
        onDelete={deleteConversation}
      />
    </div>
  );
}

export default ChatPage;
