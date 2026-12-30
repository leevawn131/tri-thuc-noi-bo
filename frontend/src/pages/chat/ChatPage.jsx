import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useOutletContext } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { useKnowledge } from '../../contexts/KnowledgeContext.jsx';
import { resolveOrgProfile } from '../../utils/orgProfiles.js';
import { getBusinessTodayIso } from '../../utils/documentMetadata.js';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import VnDateInput from '../../components/VnDateInput.jsx';
import { LoadingState, StatusBanner } from '../../components/StateFeedback.jsx';
import { IS_MOCK_MODE } from '../../services/apiClient.js';
import { getFileVisual } from '../../utils/fileVisuals.js';
import SourceExcerptModal from './SourceExcerptModal.jsx';
import ConversationHistoryDrawer from './ConversationHistoryDrawer.jsx';

function getAnswerBadgeProps(msg) {
  const status = msg.answerStatus || (msg.grounded ? 'LEGACY_UNVERIFIED' : 'INSUFFICIENT_EVIDENCE');
  switch (status) {
    case 'VERIFIED':
      return { tone: 'ready', icon: 'verified', label: msg.badgeLabel || 'Đã xác minh từ đoạn gốc' };
    case 'NEED_CLARIFICATION':
      return { tone: 'primary', icon: 'help', label: msg.badgeLabel || 'Cần làm rõ thêm thông tin' };
    case 'CONFLICT':
      return { tone: 'failed', icon: 'warning', label: msg.badgeLabel || 'Phát hiện nguồn mâu thuẫn' };
    case 'TECHNICAL_ERROR':
      return { tone: 'failed', icon: 'error', label: msg.badgeLabel || 'Lỗi kỹ thuật hệ thống' };
    case 'LEGACY_UNVERIFIED':
      return { tone: 'neutral', icon: 'history', label: 'Câu trả lời cũ (chưa kiểm chứng lại)' };
    case 'INSUFFICIENT_EVIDENCE':
    default:
      return { tone: 'processing', icon: 'info', label: msg.badgeLabel || 'Chưa xác minh được từ tài liệu' };
  }
}

export function ChatPage() {
  const { user, permissions } = useAuth();
  const outletContext = useOutletContext();
  const hasBottomNav = Boolean(outletContext?.hasBottomNav);

  const {
    conversations,
    activeConversationId,
    setActiveConversationId,
    startNewConversation,
    askQuestion,
    rateMessage,
    deleteConversation,
    settings,
    loadingStates,
    errorStates,
  } = useKnowledge();

  const orgProfile = useMemo(() => resolveOrgProfile(settings?.branding), [settings?.branding]);

  const location = useLocation();
  const [question, setQuestion] = useState('');
  const [asOfMode, setAsOfMode] = useState('auto'); // 'auto' (default: send null!) | 'manual'
  const [asOfDate, setAsOfDate] = useState(() => getBusinessTodayIso());
  const [asOfValid, setAsOfValid] = useState(true);
  const [isAsking, setIsAsking] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [activeCitation, setActiveCitation] = useState(null);
  const [copiedId, setCopiedId] = useState(null);
  const [historyOpen, setHistoryOpen] = useState(false);

  const inputRef = useRef(null);
  const bottomAnchorRef = useRef(null);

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

  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 144)}px`;
  }, [question]);

  async function submitQuestion() {
    const trimmed = question.trim();
    if (!trimmed || isAsking) return;
    if (asOfMode === 'manual' && asOfDate && !asOfValid) {
      setErrorMsg('Mốc ngày tra cứu chưa hợp lệ (định dạng dd/mm/yyyy).');
      return;
    }

    setErrorMsg('');
    setQuestion('');
    setIsAsking(true);

    try {
      const effectiveAsOf = asOfMode === 'manual' && asOfDate ? asOfDate : null;
      await askQuestion({ question: trimmed, asOf: effectiveAsOf, user });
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

  function handleSubmit(e) {
    e.preventDefault();
    submitQuestion();
  }

  function handleComposerKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submitQuestion();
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
      // Bỏ qua nếu trình duyệt hạn chế clipboard trên HTTP local
    }
    setCopiedId(msg.id);
    window.setTimeout(() => {
      setCopiedId((curr) => (curr === msg.id ? null : curr));
    }, 1800);
  }

  const messages = activeConversation?.messages || [];

  return (
    <div className="flex-1 h-full min-h-0 flex flex-col overflow-hidden">
      {/* Compact Workspace Sub-header */}
      <header className="shrink-0 bg-white/75 dark:bg-[#121212]/75 backdrop-blur-md border-b border-slate-200/80 dark:border-neutral-800/80 px-4 sm:px-6 lg:px-8 py-3">
        <div className="max-w-4xl mx-auto flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-xl bg-blue-50 dark:bg-blue-500/15 text-blue-600 dark:text-blue-400 border border-blue-200/60 dark:border-blue-500/25 flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                auto_awesome
              </span>
            </div>
            <div className="flex flex-col min-w-0">
              <h1 className="font-title text-title-md text-slate-900 dark:text-white truncate">
                {activeConversation?.title || orgProfile.chatSubtitle}
              </h1>
              <span className="font-label text-[11px] text-slate-500 dark:text-neutral-400 truncate">
                Trả lời dựa trên tài liệu {orgProfile.orgName} được phân quyền (
                {user?.department || orgProfile.orgShortName}) kèm nguồn trích dẫn
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <Button
              variant="secondary"
              size="sm"
              icon="history"
              onClick={() => setHistoryOpen(true)}
            >
              <span className="hidden sm:inline">Lịch sử</span>
              <span>({visibleConversations.length})</span>
            </Button>
            <Button variant="subtle" size="sm" icon="add" onClick={handleNewChat}>
              Cuộc hỏi mới
            </Button>
          </div>
        </div>
      </header>

      {/* Scrollable Conversation Area */}
      <main className="flex-1 overflow-y-auto px-4 sm:px-6 lg:px-8 py-5 sm:py-6">
        <div className="max-w-3xl mx-auto flex flex-col gap-5">
          {(errorMsg || errorStates.conversations) && (
            <StatusBanner
              tone="error"
              message={errorMsg || errorStates.conversations}
              onClose={() => setErrorMsg('')}
            />
          )}

          {loadingStates.conversations && conversations.length === 0 ? (
            <LoadingState message="Đang tải lịch sử hội thoại..." />
          ) : messages.length === 0 ? (
            <section className="animate-surface-enter flex flex-col gap-6 py-2 sm:py-6">
              {/* Welcome Banner */}
              <div className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-6 sm:p-8 shadow-card flex flex-col sm:flex-row sm:items-center gap-4">
                <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-blue-600 to-indigo-600 text-white shadow-md shadow-blue-600/20 flex items-center justify-center shrink-0">
                  <span className="material-symbols-outlined text-[24px]" aria-hidden="true">
                    menu_book
                  </span>
                </div>
                <div className="flex flex-col gap-1">
                  <h2 className="font-display text-headline-md text-slate-900 dark:text-white text-balance">
                    Xin chào {user?.fullName}, bạn cần tra cứu quy định gì?
                  </h2>
                  <p className="font-body text-body-md text-slate-500 dark:text-neutral-400 text-pretty">
                    Chọn một tình huống mẫu bên dưới hoặc đặt câu hỏi bằng tiếng Việt tự nhiên. Trợ
                    lý sẽ đối chiếu kho tri thức và hiển thị nguồn trích dẫn cụ thể.
                  </p>
                </div>
              </div>

              {/* Starter Question Grid */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                {orgProfile.starterPrompts.map((item) => (
                  <button
                    key={item.text}
                    type="button"
                    onClick={() => handleSuggestionClick(item.text)}
                    className="group text-left bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-4 shadow-card hover:shadow-card-hover hover:border-blue-400 dark:hover:border-blue-500/50 transition-all duration-state-change flex flex-col justify-between gap-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
                  >
                    <div className="flex items-start gap-3">
                      <div className="w-8 h-8 rounded-xl bg-blue-50 dark:bg-blue-500/15 text-blue-600 dark:text-blue-400 flex items-center justify-center shrink-0">
                        <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                          {item.icon}
                        </span>
                      </div>
                      <span className="font-label text-label-md text-slate-800 dark:text-neutral-100 leading-snug text-pretty">
                        {item.text}
                      </span>
                    </div>
                    <div className="flex items-center justify-between pl-11">
                      <span className="font-label text-[11px] px-2 py-0.5 rounded-full bg-slate-100 dark:bg-neutral-800 text-slate-500 dark:text-neutral-400">
                        {item.tag}
                      </span>
                      <span className="font-label text-label-sm text-blue-600 dark:text-blue-400 opacity-80 group-hover:opacity-100 inline-flex items-center gap-1">
                        Hỏi mẫu
                        <span className="material-symbols-outlined text-[15px]" aria-hidden="true">
                          arrow_forward
                        </span>
                      </span>
                    </div>
                  </button>
                ))}
              </div>
            </section>
          ) : (
            <section aria-label="Nội dung hỏi đáp" className="flex flex-col gap-5">
              {messages.map((msg) => {
                if (msg.role === 'user') {
                  return (
                    <div key={msg.id} className="flex justify-end animate-surface-enter">
                      <div className="max-w-[88%] sm:max-w-xl bg-gradient-to-br from-blue-600 to-indigo-600 text-white rounded-2xl rounded-tr-sm px-4 sm:px-5 py-3 shadow-sm shadow-blue-600/20">
                        <p className="font-body text-body-lg text-pretty leading-relaxed">
                          {msg.text}
                        </p>
                      </div>
                    </div>
                  );
                }

                return (
                  <article
                    key={msg.id}
                    className="animate-surface-enter bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-4 sm:p-6 shadow-card flex flex-col gap-4"
                  >
                    {/* Answer Header */}
                    <header className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-100 dark:border-neutral-800">
                      <div className="flex items-center gap-2.5">
                        <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-blue-600 to-indigo-600 text-white flex items-center justify-center shrink-0">
                          <span className="material-symbols-outlined text-[17px]" aria-hidden="true">
                            verified
                          </span>
                        </div>
                        <span className="font-title text-title-md text-slate-900 dark:text-white">
                          Trợ lý KnowDesk
                        </span>
                      </div>
                      <StatusBadge
                        tone={getAnswerBadgeProps(msg).tone}
                        icon={getAnswerBadgeProps(msg).icon}
                      >
                        {getAnswerBadgeProps(msg).label}
                      </StatusBadge>
                    </header>
                    {msg.asOfDate && (
                      <span className="font-mono text-[11px] text-slate-400 dark:text-neutral-500 -mt-2">
                        Mốc hiệu lực áp dụng: {msg.asOfDate}
                      </span>
                    )}

                    {/* Answer Body */}
                    <div className="flex flex-col gap-2.5 max-w-prose">
                      <p className="font-body text-body-lg text-slate-800 dark:text-neutral-100 text-pretty leading-relaxed">
                        {msg.lead && (
                          <strong className="font-semibold text-slate-950 dark:text-white">
                            {msg.lead}{' '}
                          </strong>
                        )}
                        {msg.summary}
                      </p>
                      {msg.bullets?.length > 0 && (
                        <ul className="list-disc pl-5 flex flex-col gap-1.5 text-slate-700 dark:text-neutral-200">
                          {msg.bullets.map((bullet, idx) => (
                            <li key={idx}>
                              <span className="font-body text-body-md text-pretty leading-relaxed">
                                {bullet}
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>

                    {/* RAG Source Citations */}
                    {!msg.hideCitationsUi && msg.citations?.length > 0 && (
                      <div className="flex flex-col gap-2.5 pt-2">
                        <span className="font-label text-label-sm uppercase tracking-wider text-slate-400 dark:text-neutral-500">
                          Nguồn tham khảo ({msg.citations.length}) · bấm để xem nguyên văn
                        </span>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-stretch">
                          {msg.citations.map((cit, idx) => {
                            const visual = getFileVisual(cit.docTitle);
                            return (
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
                                className="group h-full bg-slate-50/80 dark:bg-neutral-900/60 border border-slate-200/80 dark:border-neutral-800 rounded-xl p-3.5 flex flex-col justify-between gap-2 hover:border-blue-400 dark:hover:border-blue-500/50 hover:bg-blue-50/40 dark:hover:bg-blue-500/10 transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
                              >
                                <header className="flex items-start gap-2.5">
                                  <div
                                    className={`w-8 h-8 rounded-lg ring-1 ring-inset flex items-center justify-center shrink-0 ${visual.bgCls} ${visual.textCls} ${visual.ringCls}`}
                                  >
                                    <span
                                      className="material-symbols-outlined text-[16px]"
                                      aria-hidden="true"
                                    >
                                      {visual.icon}
                                    </span>
                                  </div>
                                  <div className="flex flex-col gap-0.5 min-w-0">
                                    <h3 className="font-label text-label-md text-slate-900 dark:text-neutral-100 group-hover:text-blue-700 dark:group-hover:text-blue-300 transition-colors line-clamp-1">
                                      {cit.docTitle}
                                    </h3>
                                    <span className="font-mono text-[11px] text-slate-500 dark:text-neutral-400">
                                      {cit.location}
                                    </span>
                                  </div>
                                </header>
                                <p className="font-body text-label-sm text-slate-600 dark:text-neutral-400 text-pretty line-clamp-2">
                                  {cit.preview}
                                </p>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {/* Feedback + Copy Footer */}
                    <footer className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-slate-100 dark:border-neutral-800">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-label text-label-sm text-slate-400 dark:text-neutral-500 hidden sm:inline">
                          Đánh giá:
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
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-label text-label-sm transition-colors ${
                            msg.feedback === 'up'
                              ? 'bg-emerald-50 dark:bg-emerald-500/15 border-emerald-300 dark:border-emerald-500/40 text-emerald-700 dark:text-emerald-300'
                              : 'border-slate-200 dark:border-neutral-700 text-slate-600 dark:text-neutral-300 hover:bg-slate-50 dark:hover:bg-neutral-800'
                          }`}
                        >
                          <span className="material-symbols-outlined text-[15px]" aria-hidden="true">
                            thumb_up
                          </span>
                          <span>Hữu ích</span>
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
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-label text-label-sm transition-colors ${
                            msg.feedback === 'down'
                              ? 'bg-rose-50 dark:bg-rose-500/15 border-rose-300 dark:border-rose-500/40 text-rose-700 dark:text-rose-300'
                              : 'border-slate-200 dark:border-neutral-700 text-slate-600 dark:text-neutral-300 hover:bg-slate-50 dark:hover:bg-neutral-800'
                          }`}
                        >
                          <span className="material-symbols-outlined text-[15px]" aria-hidden="true">
                            thumb_down
                          </span>
                          <span>Chưa đúng ý</span>
                        </button>
                      </div>

                      <button
                        type="button"
                        onClick={() => handleCopyAnswer(msg)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-100 dark:bg-neutral-800 text-slate-700 dark:text-neutral-200 hover:bg-blue-50 dark:hover:bg-blue-500/15 hover:text-blue-700 dark:hover:text-blue-300 font-label text-label-sm transition-colors"
                      >
                        <span className="material-symbols-outlined text-[15px]" aria-hidden="true">
                          {copiedId === msg.id ? 'check' : 'content_copy'}
                        </span>
                        <span>{copiedId === msg.id ? 'Đã sao chép' : 'Sao chép câu trả lời'}</span>
                      </button>
                    </footer>
                  </article>
                );
              })}

              {isAsking && (
                <article className="animate-surface-enter bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-5 shadow-card flex items-center gap-4">
                  <div className="flex items-center gap-1.5 px-3 py-2 rounded-xl bg-blue-50 dark:bg-blue-500/15">
                    <span
                      className="w-2 h-2 rounded-full bg-blue-600 dark:bg-blue-400 animate-typing-dot"
                      style={{ animationDelay: '0ms' }}
                    />
                    <span
                      className="w-2 h-2 rounded-full bg-blue-600 dark:bg-blue-400 animate-typing-dot"
                      style={{ animationDelay: '160ms' }}
                    />
                    <span
                      className="w-2 h-2 rounded-full bg-blue-600 dark:bg-blue-400 animate-typing-dot"
                      style={{ animationDelay: '320ms' }}
                    />
                  </div>
                  <div className="flex flex-col">
                    <span className="font-label text-label-md text-slate-900 dark:text-white">
                      Đang tra cứu trong kho tài liệu nội bộ...
                    </span>
                    <span className="font-body text-label-sm text-slate-500 dark:text-neutral-400">
                      Đang đối chiếu phân quyền và trích xuất đoạn văn bản phù hợp nhất.
                    </span>
                  </div>
                </article>
              )}

              <div ref={bottomAnchorRef} />
            </section>
          )}
        </div>
      </main>

      {/* Bottom Question Composer Dock */}
      <div
        className={`shrink-0 z-20 bg-[#F7F8FC]/95 dark:bg-[#0A0A0A]/95 backdrop-blur-md border-t border-slate-200/70 dark:border-neutral-800/80 pt-2.5 px-4 sm:px-6 lg:px-8 ${
          hasBottomNav ? 'pb-[4.5rem] md:pb-4' : 'pb-4 sm:pb-5'
        }`}
      >
        <div className="max-w-3xl mx-auto flex flex-col gap-2">
          {/* Quick Suggestions Strip + As-Of Date */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div
              className="flex items-center gap-1.5 overflow-x-auto no-scrollbar py-0.5 min-w-0 flex-1"
              aria-label="Câu hỏi gợi ý"
            >
              <span className="font-label text-[11px] text-slate-400 dark:text-neutral-500 shrink-0 pr-1">
                Gợi ý:
              </span>
              {orgProfile.quickSuggestions.map((item) => (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => handleSuggestionClick(item.question)}
                  className="shrink-0 px-3 py-1 rounded-full bg-white dark:bg-[#121212] border border-slate-200 dark:border-neutral-800 text-slate-600 dark:text-neutral-300 hover:border-blue-400 dark:hover:border-blue-500 hover:text-blue-600 dark:hover:text-blue-300 font-label text-label-sm transition-colors shadow-2xs"
                >
                  {item.label}
                </button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              <div
                className="inline-flex items-center rounded-lg border border-slate-200 dark:border-neutral-800 bg-white dark:bg-[#121212] p-0.5 text-[11px] font-label"
                role="group"
                aria-label="Chế độ mốc ngày tra cứu"
              >
                <button
                  type="button"
                  onClick={() => setAsOfMode('auto')}
                  className={`px-2 py-0.5 rounded-md transition-colors ${
                    asOfMode === 'auto'
                      ? 'bg-blue-600 text-white'
                      : 'text-slate-600 dark:text-neutral-300 hover:bg-slate-100 dark:hover:bg-neutral-800'
                  }`}
                >
                  Mốc ngày: Tự động
                </button>
                <button
                  type="button"
                  onClick={() => setAsOfMode('manual')}
                  className={`px-2 py-0.5 rounded-md transition-colors ${
                    asOfMode === 'manual'
                      ? 'bg-blue-600 text-white'
                      : 'text-slate-600 dark:text-neutral-300 hover:bg-slate-100 dark:hover:bg-neutral-800'
                  }`}
                >
                  Chọn ngày
                </button>
              </div>
              {asOfMode === 'manual' && (
                <div className="w-[148px]">
                  <VnDateInput
                    id="chat-as-of-date"
                    ariaLabel="Chọn mốc ngày hiệu lực dd/mm/yyyy"
                    value={asOfDate}
                    onChange={setAsOfDate}
                    onValidityChange={(valid) => setAsOfValid(valid)}
                  />
                </div>
              )}
            </div>
          </div>

          <form onSubmit={handleSubmit}>
            <div className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-2 shadow-float flex items-end gap-2 focus-within:border-blue-500 focus-within:ring-2 focus-within:ring-blue-500/20 transition-all">
              <label htmlFor="questionInput" className="sr-only">
                Nhập câu hỏi của bạn
              </label>
              <textarea
                ref={inputRef}
                id="questionInput"
                name="question"
                rows={1}
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={handleComposerKeyDown}
                disabled={isAsking}
                placeholder="Hỏi quy trình, chính sách nội bộ..."
                className="flex-1 resize-none border-0 bg-transparent px-3 py-2 max-h-36 font-body text-body-md text-slate-900 dark:text-neutral-100 placeholder:text-slate-400 focus:ring-0 focus:outline-none"
              />
              <Button
                type="submit"
                variant="primary"
                size="md"
                icon={isAsking ? 'hourglass_top' : 'send'}
                disabled={isAsking || !question.trim()}
                className="shrink-0"
              >
                <span className="hidden sm:inline">{isAsking ? 'Đang tìm...' : 'Gửi câu hỏi'}</span>
              </Button>
            </div>
          </form>
        </div>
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
