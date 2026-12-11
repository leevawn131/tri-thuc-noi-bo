import React, { createContext, useCallback, useContext, useMemo, useState } from 'react';
import {
  DEMO_USERS,
  INITIAL_CONVERSATIONS,
  INITIAL_DOCUMENTS,
  INITIAL_SETTINGS,
} from '../services/mockData.js';
import { documentService } from '../services/documentService.js';
import { chatService } from '../services/chatService.js';
import { userService } from '../services/userService.js';
import { settingsService } from '../services/settingsService.js';

const KnowledgeContext = createContext(null);

export function KnowledgeProvider({ children }) {
  const [documents, setDocuments] = useState(INITIAL_DOCUMENTS);
  const [conversations, setConversations] = useState(INITIAL_CONVERSATIONS);
  const [activeConversationId, setActiveConversationId] = useState(INITIAL_CONVERSATIONS[0].id);
  const [users, setUsers] = useState(DEMO_USERS);
  const [settings, setSettings] = useState(INITIAL_SETTINGS);
  const [totalAnsweredCount, setTotalAnsweredCount] = useState(1284);

  const uploadDocument = useCallback(async (payload) => {
    const created = await documentService.uploadDocument(payload);
    setDocuments((prev) => [created, ...prev]);

    // Mô phỏng pipeline Processing -> Embedding -> Retrieval hoàn tất sau 2.5 giây
    window.setTimeout(() => {
      setDocuments((prev) =>
        prev.map((doc) =>
          doc.id === created.id ? { ...doc, status: 'INDEXED' } : doc
        )
      );
    }, 2500);

    return created;
  }, []);

  const updateDocument = useCallback(async (docId, updates) => {
    await documentService.updateDocument(docId, updates);
    const today = new Date();
    const updatedAt = `${String(today.getDate()).padStart(2, '0')}/${String(
      today.getMonth() + 1
    ).padStart(2, '0')}/${today.getFullYear()}`;

    setDocuments((prev) =>
      prev.map((doc) =>
        doc.id === docId
          ? { ...doc, ...updates, updatedAt, status: 'INDEXED' }
          : doc
      )
    );
  }, []);

  const deleteDocument = useCallback(async (docId) => {
    await documentService.deleteDocument(docId);
    setDocuments((prev) => prev.filter((doc) => doc.id !== docId));
  }, []);

  const startNewConversation = useCallback((userId) => {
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
  }, []);

  const askQuestion = useCallback(
    async ({ question, user }) => {
      const trimmed = question.trim();
      if (!trimmed) return null;

      let targetConvId = activeConversationId;
      const existing = conversations.find((c) => c.id === targetConvId);
      if (!existing) {
        targetConvId = `conv-${Date.now()}`;
        setConversations((prev) => [
          {
            id: targetConvId,
            userId: user?.id || 'usr-1',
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
        documents,
        user,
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
    },
    [activeConversationId, conversations, documents, settings]
  );

  const rateMessage = useCallback(async ({ conversationId, messageId, rating }) => {
    await chatService.submitFeedback({ conversationId, messageId, rating });
    setConversations((prev) =>
      prev.map((conv) => {
        if (conv.id !== conversationId) return conv;
        return {
          ...conv,
          messages: conv.messages.map((m) =>
            m.id === messageId ? { ...m, feedback: m.feedback === rating ? null : rating } : m
          ),
        };
      })
    );
  }, []);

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
  }, []);

  const saveSettings = useCallback(async (nextSettings) => {
    const saved = await settingsService.saveSettings(nextSettings);
    setSettings(saved);
    return saved;
  }, []);

  const syncDataSource = useCallback(async (sourceId) => {
    const res = await settingsService.syncDataSource(sourceId);
    setSettings((prev) => ({
      ...prev,
      dataSources: prev.dataSources.map((src) =>
        src.id === sourceId
          ? {
              ...src,
              connected: true,
              autoSync: true,
              statusLabel: 'Đang đồng bộ tự động',
              lastSynced: res.lastSynced,
              pathLabel: src.pathLabel || 'Trang hỗ trợ:',
              pathValue: src.pathValue || 'https://help.knowdesk.vn',
            }
          : src
      ),
    }));
  }, []);

  const metrics = useMemo(() => {
    const indexedCount = documents.filter((d) => d.status === 'INDEXED').length;
    const processingCount = documents.filter((d) => d.status === 'PROCESSING').length;
    const activeUsersCount = users.filter((u) => u.status === 'ACTIVE').length;
    return {
      indexedCount,
      processingCount,
      totalDocuments: documents.length,
      totalAnsweredCount,
      satisfactionRate: 94,
      activeUsersCount,
    };
  }, [documents, users, totalAnsweredCount]);

  const value = useMemo(
    () => ({
      documents,
      conversations,
      activeConversationId,
      setActiveConversationId,
      users,
      settings,
      metrics,
      uploadDocument,
      updateDocument,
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
      uploadDocument,
      updateDocument,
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
