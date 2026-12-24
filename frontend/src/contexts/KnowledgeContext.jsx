import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import {
  DEFAULT_RAG_CONFIG,
  DEMO_USERS,
  INITIAL_CONVERSATIONS,
  INITIAL_DOCUMENTS,
  INITIAL_SETTINGS,
} from '../services/mockData.js';
import { IS_MOCK_MODE } from '../services/apiClient.js';
import { documentService } from '../services/documentService.js';
import { chatService } from '../services/chatService.js';
import { userService } from '../services/userService.js';
import { settingsService } from '../services/settingsService.js';
import { metricsService } from '../services/metricsService.js';
import { useAuth } from './AuthContext.jsx';

const KnowledgeContext = createContext(null);

export function KnowledgeProvider({ children }) {
  const { user, permissions } = useAuth();

  const [documents, setDocuments] = useState(() => (IS_MOCK_MODE ? INITIAL_DOCUMENTS : []));
  const [conversations, setConversations] = useState(() =>
    IS_MOCK_MODE ? INITIAL_CONVERSATIONS : []
  );
  const [activeConversationId, setActiveConversationId] = useState(() =>
    IS_MOCK_MODE ? INITIAL_CONVERSATIONS[0].id : null
  );
  const [users, setUsers] = useState(() => (IS_MOCK_MODE ? DEMO_USERS : []));
  const [settings, setSettings] = useState(INITIAL_SETTINGS);
  const [realMetrics, setRealMetrics] = useState({
    metricsStatus: 'loading',
    indexedCount: null,
    processingCount: null,
    totalDocuments: null,
    needsReviewCount: 0,
    conflictCount: 0,
    revokedCount: 0,
    totalAnsweredCount: null,
    totalTurns: null,
    verifiedAnsweredCount: 0,
    refusedCount: 0,
    errorCount: 0,
    citedTurnsCount: 0,
    satisfactionRate: null,
    feedbackCount: 0,
    positiveFeedbackCount: 0,
    negativeFeedbackCount: 0,
    uniqueFeedbackUsersCount: 0,
    activeUsersCount: null,
  });
  const [totalAnsweredCount, setTotalAnsweredCount] = useState(0);
  const [loadingStates, setLoadingStates] = useState({
    documents: false,
    conversations: false,
    users: false,
    settings: false,
  });
  const [errorStates, setErrorStates] = useState({
    documents: '',
    conversations: '',
    users: '',
    settings: '',
  });

  const refreshDocuments = useCallback(async () => {
    if (IS_MOCK_MODE || !user) return;
    try {
      const [docs, m] = await Promise.all([
        documentService.listDocuments(),
        metricsService.getMetrics().catch(() => null),
      ]);
      if (Array.isArray(docs)) {
        setDocuments(docs);
      }
      if (m) {
        setRealMetrics(m);
      } else {
        setRealMetrics((prev) => ({ ...prev, metricsStatus: 'error' }));
      }
      setErrorStates((prev) => ({ ...prev, documents: '' }));
    } catch (err) {
      setErrorStates((prev) => ({ ...prev, documents: err.message }));
    }
  }, [user]);

  const loadInitialRealData = useCallback(async () => {
    if (IS_MOCK_MODE) return;
    if (!user) {
      setDocuments([]);
      setConversations([]);
      setActiveConversationId(null);
      setUsers([]);
      setSettings(INITIAL_SETTINGS);
      setErrorStates({ documents: '', conversations: '', users: '', settings: '' });
      return;
    }

    setLoadingStates({
      documents: true,
      conversations: true,
      users: permissions.canManageUsers,
      settings: permissions.canManageSettings,
    });

    const convPromise = chatService
      .listConversations()
      .then((convs) => {
        if (Array.isArray(convs)) {
          setConversations(convs);
          setActiveConversationId((curr) =>
            curr && convs.some((c) => c.id === curr) ? curr : convs[0]?.id || null
          );
        }
        setErrorStates((prev) => ({ ...prev, conversations: '' }));
      })
      .catch((err) => {
        setErrorStates((prev) => ({ ...prev, conversations: err.message }));
      })
      .finally(() => setLoadingStates((prev) => ({ ...prev, conversations: false })));

    const docsPromise = Promise.all([
      documentService.listDocuments(),
      metricsService.getMetrics().catch(() => null),
    ])
      .then(([docs, m]) => {
        if (Array.isArray(docs)) setDocuments(docs);
        if (m) setRealMetrics(m);
        else setRealMetrics((prev) => ({ ...prev, metricsStatus: 'error' }));
        setErrorStates((prev) => ({ ...prev, documents: '' }));
      })
      .catch((err) => {
        setErrorStates((prev) => ({ ...prev, documents: err.message }));
      })
      .finally(() => setLoadingStates((prev) => ({ ...prev, documents: false })));

    const usersPromise = permissions.canManageUsers
      ? userService
          .listUsers()
          .then((list) => {
            if (Array.isArray(list)) setUsers(list);
            setErrorStates((prev) => ({ ...prev, users: '' }));
          })
          .catch((err) => {
            setErrorStates((prev) => ({ ...prev, users: err.message }));
          })
          .finally(() => setLoadingStates((prev) => ({ ...prev, users: false })))
      : Promise.resolve();

    const settingsPromise = permissions.canManageSettings
      ? settingsService
          .getSettings()
          .then((s) => {
            if (s) {
              setSettings({
                ...s,
                ragConfig: { ...DEFAULT_RAG_CONFIG, ...(s.ragConfig || {}) },
              });
            }
            setErrorStates((prev) => ({ ...prev, settings: '' }));
          })
          .catch((err) => {
            setErrorStates((prev) => ({ ...prev, settings: err.message }));
          })
          .finally(() => setLoadingStates((prev) => ({ ...prev, settings: false })))
      : Promise.resolve();

    const profilePromise = settingsService
      .getPublicProfile()
      .then((branding) => {
        if (branding) {
          setSettings((prev) => ({ ...prev, branding }));
        }
      })
      .catch(() => {});

    await Promise.all([convPromise, docsPromise, usersPromise, settingsPromise, profilePromise]);
  }, [user, permissions]);

  useEffect(() => {
    loadInitialRealData();
  }, [loadInitialRealData]);

  // Tự động cập nhật trạng thái khi có tài liệu đang PENDING hoặc PROCESSING
  useEffect(() => {
    if (IS_MOCK_MODE || !user) return undefined;
    const hasActiveJobs = documents.some(
      (d) => d.status === 'PENDING' || d.status === 'PROCESSING'
    );
    if (!hasActiveJobs) return undefined;

    const timer = window.setInterval(() => {
      refreshDocuments();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [documents, user, refreshDocuments]);

  const getDocumentDetail = useCallback(async (docId) => {
    if (IS_MOCK_MODE) {
      return null;
    }
    const detail = await documentService.getDocumentDetail(docId);
    if (detail) {
      setDocuments((prev) => {
        const exists = prev.some((d) => d.id === docId);
        return exists ? prev.map((d) => (d.id === docId ? detail : d)) : [detail, ...prev];
      });
    }
    return detail;
  }, []);

  const updateDocumentWorkflow = useCallback(async (docId, payload) => {
    const updated = await documentService.updateDocumentWorkflow(docId, payload);
    if (updated) {
      setDocuments((prev) => prev.map((d) => (d.id === docId ? updated : d)));
    }
    return updated;
  }, []);

  const uploadDocument = useCallback(
    async (payload) => {
      const created = await documentService.uploadDocument(payload);
      setDocuments((prev) => [created, ...prev]);

      if (IS_MOCK_MODE) {
        window.setTimeout(() => {
          setDocuments((prev) =>
            prev.map((doc) =>
              doc.id === created.id ? { ...doc, status: 'INDEXED' } : doc
            )
          );
        }, 2500);
      } else {
        metricsService
          .getMetrics()
          .then((m) => m && setRealMetrics(m))
          .catch(() => {});
      }

      return created;
    },
    []
  );

  const updateDocument = useCallback(async (docId, updates) => {
    const updated = await documentService.updateDocument(docId, updates);
    if (IS_MOCK_MODE) {
      const today = new Date();
      const updatedAt = `${String(today.getDate()).padStart(2, '0')}/${String(
        today.getMonth() + 1
      ).padStart(2, '0')}/${today.getFullYear()}`;
      setDocuments((prev) =>
        prev.map((doc) =>
          doc.id === docId ? { ...doc, ...updates, updatedAt, status: 'INDEXED' } : doc
        )
      );
      return updated;
    }

    setDocuments((prev) => prev.map((doc) => (doc.id === docId ? updated : doc)));
    return updated;
  }, []);

  const reprocessDocument = useCallback(async (docId, options = {}) => {
    const updated = await documentService.reprocessDocument(docId, options);
    if (IS_MOCK_MODE) {
      setDocuments((prev) =>
        prev.map((doc) =>
          doc.id === docId
            ? { ...doc, status: 'PENDING', ocrUsed: Boolean(options?.forceOcr || doc.ocrUsed) }
            : doc
        )
      );
      window.setTimeout(() => {
        setDocuments((prev) =>
          prev.map((doc) => (doc.id === docId ? { ...doc, status: 'INDEXED' } : doc))
        );
      }, 2000);
      return updated;
    }
    if (updated) {
      setDocuments((prev) => prev.map((doc) => (doc.id === docId ? updated : doc)));
    }
    return updated;
  }, []);

  const deleteDocument = useCallback(async (docId) => {
    await documentService.deleteDocument(docId);
    setDocuments((prev) => prev.filter((doc) => doc.id !== docId));
    if (!IS_MOCK_MODE) {
      metricsService
        .getMetrics()
        .then((m) => m && setRealMetrics(m))
        .catch(() => {});
    }
  }, []);

  const startNewConversation = useCallback(
    async (userId) => {
      if (IS_MOCK_MODE) {
        const id = `conv-${Date.now()}`;
        const fresh = {
          id,
          userId: userId || 'usr-1',
          title: 'Cuộc hỏi mới',
          updatedAt: 'Vừa tạo',
          messages: [],
        };
        setConversations((prev) => [fresh, ...prev]);
        setActiveConversationId(id);
        return id;
      }

      const created = await chatService.createConversation('Cuộc hỏi mới');
      setConversations((prev) => [created, ...prev]);
      setActiveConversationId(created.id);
      return created.id;
    },
    []
  );

  const askQuestion = useCallback(
    async ({ question, asOf = null, user: currentUser }) => {
      const trimmed = question.trim();
      if (!trimmed) return null;

      if (IS_MOCK_MODE) {
        let targetConvId = activeConversationId;
        const existing = conversations.find((c) => c.id === targetConvId);
        if (!existing) {
          targetConvId = `conv-${Date.now()}`;
          setConversations((prev) => [
            {
              id: targetConvId,
              userId: currentUser?.id || 'usr-1',
              title: trimmed.slice(0, 52),
              updatedAt: 'Vừa xong',
              messages: [],
            },
            ...prev,
          ]);
          setActiveConversationId(targetConvId);
        }

        const now = new Date();
        const timeLabel = `${String(now.getHours()).padStart(2, '0')}:${String(
          now.getMinutes()
        ).padStart(2, '0')}`;

        const userMessage = {
          id: `msg-u-${Date.now()}`,
          role: 'user',
          text: trimmed,
          createdAt: timeLabel,
        };

        setConversations((prev) =>
          prev.map((conv) => {
            if (conv.id !== targetConvId) return conv;
            const isFirst = conv.messages.length === 0;
            return {
              ...conv,
              title: isFirst ? trimmed.slice(0, 56) : conv.title,
              updatedAt: `Hôm nay, ${timeLabel}`,
              messages: [...conv.messages, userMessage],
            };
          })
        );

        const aiMessage = await chatService.askQuestion({
          question: trimmed,
          conversationId: targetConvId,
          asOf,
          documents,
          user: currentUser,
          settings,
        });

        setConversations((prev) =>
          prev.map((conv) =>
            conv.id === targetConvId
              ? { ...conv, messages: [...conv.messages, aiMessage] }
              : conv
          )
        );

        if (aiMessage.grounded) {
          setTotalAnsweredCount((n) => n + 1);
        }
        return aiMessage;
      }

      // Chế độ Real API: hiển thị tạm tin nhắn của người dùng, nếu Backend lỗi thì hoàn tác (không giả lập thành công)
      const tempConvId = activeConversationId || `temp-conv-${Date.now()}`;
      const tempUserMsgId = `temp-u-${Date.now()}`;
      const hadExistingConv = Boolean(activeConversationId);

      const now = new Date();
      const timeLabel = `${String(now.getHours()).padStart(2, '0')}:${String(
        now.getMinutes()
      ).padStart(2, '0')}`;

      const tempUserMessage = {
        id: tempUserMsgId,
        role: 'user',
        text: trimmed,
        createdAt: timeLabel,
      };

      if (!hadExistingConv) {
        setConversations((prev) => [
          {
            id: tempConvId,
            userId: currentUser?.id || '',
            title: trimmed.slice(0, 56),
            updatedAt: `Hôm nay, ${timeLabel}`,
            messages: [tempUserMessage],
          },
          ...prev,
        ]);
        setActiveConversationId(tempConvId);
      } else {
        setConversations((prev) =>
          prev.map((conv) =>
            conv.id === tempConvId
              ? { ...conv, messages: [...conv.messages, tempUserMessage] }
              : conv
          )
        );
      }

      try {
        const result = await chatService.askQuestion({
          question: trimmed,
          conversationId: hadExistingConv ? activeConversationId : null,
          asOf,
        });

        setConversations((prev) =>
          prev.map((conv) => {
            if (conv.id !== tempConvId) return conv;
            const keptMessages = conv.messages.filter((m) => m.id !== tempUserMsgId);
            return {
              ...conv,
              id: result.conversationId,
              title: result.title || conv.title,
              updatedAt: `Hôm nay, ${result.assistantMessage.createdAt || timeLabel}`,
              messages: [...keptMessages, result.userMessage, result.assistantMessage],
            };
          })
        );
        setActiveConversationId(result.conversationId);

        metricsService
          .getMetrics()
          .then((m) => m && setRealMetrics(m))
          .catch(() => {});

        return result.assistantMessage;
      } catch (err) {
        // Hoàn tác tin nhắn tạm nếu Backend trả về lỗi
        if (!hadExistingConv) {
          setConversations((prev) => prev.filter((conv) => conv.id !== tempConvId));
          setActiveConversationId(null);
        } else {
          setConversations((prev) =>
            prev.map((conv) =>
              conv.id === tempConvId
                ? {
                    ...conv,
                    messages: conv.messages.filter((m) => m.id !== tempUserMsgId),
                  }
                : conv
            )
          );
        }
        throw err;
      }
    },
    [activeConversationId, conversations, documents, settings]
  );

  const rateMessage = useCallback(
    async ({ conversationId, messageId, rating }) => {
      const targetConv = conversations.find((c) => c.id === conversationId);
      const targetMsg = targetConv?.messages.find((m) => m.id === messageId);
      const nextRating = targetMsg?.feedback === rating ? null : rating;

      await chatService.submitFeedback({
        conversationId,
        messageId,
        rating: nextRating,
      });

      setConversations((prev) =>
        prev.map((conv) => {
          if (conv.id !== conversationId) return conv;
          return {
            ...conv,
            messages: conv.messages.map((m) =>
              m.id === messageId ? { ...m, feedback: nextRating } : m
            ),
          };
        })
      );

      if (!IS_MOCK_MODE) {
        metricsService
          .getMetrics()
          .then((m) => m && setRealMetrics(m))
          .catch(() => {});
      }
    },
    [conversations]
  );

  const deleteConversation = useCallback(
    async (conversationId) => {
      await chatService.deleteConversation(conversationId);
      setConversations((prev) => {
        const remaining = prev.filter((c) => c.id !== conversationId);
        if (activeConversationId === conversationId) {
          setActiveConversationId(remaining[0]?.id || null);
        }
        return remaining;
      });
    },
    [activeConversationId]
  );

  const createUser = useCallback(async (payload) => {
    const created = await userService.createUser(payload);
    setUsers((prev) => [created, ...prev]);
    return created;
  }, []);

  const updateUser = useCallback(async (userId, updates) => {
    const updated = await userService.updateUser(userId, updates);
    if (IS_MOCK_MODE) {
      setUsers((prev) =>
        prev.map((u) => {
          if (u.id !== userId) return u;
          return {
            ...u,
            ...updates,
            roleLabel: updated.roleLabel || u.roleLabel,
            initials: updated.initials || u.initials,
          };
        })
      );
      return updated;
    }
    setUsers((prev) => prev.map((u) => (u.id === userId ? updated : u)));
    return updated;
  }, []);

  const saveSettings = useCallback(async (nextSettings) => {
    const saved = await settingsService.saveSettings(nextSettings);
    const base = saved || nextSettings;
    const normalized = {
      ...base,
      ragConfig: { ...DEFAULT_RAG_CONFIG, ...(base?.ragConfig || {}) },
    };
    setSettings(normalized);
    return normalized;
  }, []);

  const syncDataSource = useCallback(async (sourceId) => {
    await settingsService.syncDataSource(sourceId);
  }, []);

  const metrics = useMemo(() => {
    if (!IS_MOCK_MODE) {
      const indexedCount = documents.filter((d) => d.status === 'INDEXED').length;
      const processingCount = documents.filter(
        (d) => d.status === 'PENDING' || d.status === 'PROCESSING'
      ).length;
      return {
        ...realMetrics,
        indexedCount:
          realMetrics.indexedCount !== null && realMetrics.indexedCount !== undefined
            ? realMetrics.indexedCount
            : indexedCount,
        processingCount,
        totalDocuments:
          realMetrics.totalDocuments !== null && realMetrics.totalDocuments !== undefined
            ? realMetrics.totalDocuments
            : documents.length,
      };
    }

    const indexedCount = documents.filter((d) => d.status === 'INDEXED').length;
    const processingCount = documents.filter(
      (d) => d.status === 'PENDING' || d.status === 'PROCESSING'
    ).length;
    const activeUsersCount = users.filter((u) => u.status === 'ACTIVE').length;
    const allAssistantMsgs = conversations.flatMap((c) =>
      (c.messages || []).filter((m) => m.role === 'assistant')
    );
    const rated = allAssistantMsgs.filter((m) => m.feedback === 'up' || m.feedback === 'down');
    const upCount = rated.filter((m) => m.feedback === 'up').length;
    const satisfactionRate = rated.length > 0 ? Math.round((upCount / rated.length) * 100) : null;
    return {
      metricsStatus: 'ok',
      indexedCount,
      processingCount,
      totalDocuments: documents.length,
      totalAnsweredCount: totalAnsweredCount || allAssistantMsgs.length,
      totalTurns: totalAnsweredCount || allAssistantMsgs.length,
      verifiedAnsweredCount: allAssistantMsgs.filter((m) => m.grounded).length,
      refusedCount: allAssistantMsgs.filter((m) => !m.grounded).length,
      errorCount: 0,
      satisfactionRate,
      feedbackCount: rated.length,
      positiveFeedbackCount: upCount,
      negativeFeedbackCount: rated.length - upCount,
      uniqueFeedbackUsersCount: rated.length > 0 ? 1 : 0,
      activeUsersCount,
    };
  }, [documents, users, conversations, totalAnsweredCount, realMetrics]);

  const value = useMemo(
    () => ({
      documents,
      conversations,
      activeConversationId,
      setActiveConversationId,
      users,
      settings,
      metrics,
      loadingStates,
      errorStates,
      reloadAll: loadInitialRealData,
      refreshDocuments,
      getDocumentDetail,
      updateDocumentWorkflow,
      uploadDocument,
      updateDocument,
      reprocessDocument,
      deleteDocument,
      startNewConversation,
      askQuestion,
      rateMessage,
      deleteConversation,
      createUser,
      updateUser,
      saveSettings,
      syncDataSource,
    }),
    [
      documents,
      conversations,
      activeConversationId,
      users,
      settings,
      metrics,
      loadingStates,
      errorStates,
      loadInitialRealData,
      refreshDocuments,
      getDocumentDetail,
      updateDocumentWorkflow,
      uploadDocument,
      updateDocument,
      reprocessDocument,
      deleteDocument,
      startNewConversation,
      askQuestion,
      rateMessage,
      deleteConversation,
      createUser,
      updateUser,
      saveSettings,
      syncDataSource,
    ]
  );

  return <KnowledgeContext.Provider value={value}>{children}</KnowledgeContext.Provider>;
}

export function useKnowledge() {
  const ctx = useContext(KnowledgeContext);
  if (!ctx) {
    throw new Error('useKnowledge phải được sử dụng bên trong KnowledgeProvider');
  }
  return ctx;
}
