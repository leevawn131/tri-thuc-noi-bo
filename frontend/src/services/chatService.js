import { apiClient, IS_MOCK_MODE, simulateLatency } from './apiClient.js';

function normalizeText(value) {
  return (value || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd');
}

const STOP_WORDS = new Set([
  'la', 'gi', 'nhu', 'the', 'nao', 'co', 'duoc', 'khong', 'thi', 'khi',
  'cho', 'cua', 'va', 'cac', 'mot', 'trong', 've', 'voi', 'bao', 'lau',
  'lam', 'sao', 'hoi', 'toi', 'minh', 'khach', 'hang', 'chinh', 'sach',
  'quy', 'dinh', 'huong', 'dan', 'noi', 'bo', 'nay', 'nhung', 'nhieu',
]);

function extractWords(text) {
  return normalizeText(text)
    .split(/[^a-z0-9]+/)
    .filter((w) => w.length >= 2 && !STOP_WORDS.has(w));
}

function extractBigrams(words) {
  const bigrams = [];
  for (let i = 0; i < words.length - 1; i += 1) {
    bigrams.push(`${words[i]} ${words[i + 1]}`);
  }
  return bigrams;
}

function mapDepartmentToScope(department = '') {
  const norm = normalizeText(department).replace(/\s+/g, ' ').trim().toUpperCase();
  if (!norm) return null;
  if (norm.includes('DAO TAO') || norm === 'PHONG_DAO_TAO') return 'PHONG_DAO_TAO';
  if (norm.includes('HSSV') || norm.includes('CONG TAC') || norm.includes('SINH VIEN') || norm === 'PHONG_CT_HSSV') {
    return 'PHONG_CT_HSSV';
  }
  if (norm.includes('KH-TC') || norm.includes('KH_TC') || norm.includes('TAI CHINH') || norm.includes('KE HOACH') || norm === 'PHONG_KH_TC') {
    return 'PHONG_KH_TC';
  }
  if (norm.includes('KHOA') || norm.includes('VIEN') || norm === 'KHOA_VIEN') return 'KHOA_VIEN';
  return null;
}

export function canUserAccessDocument(doc, user) {
  if (!user) return false;
  if (user.role === 'ADMIN') return true;
  if (user.role === 'KNOWLEDGE_MANAGER') return doc.accessScope !== 'ADMIN_ONLY';
  if (doc.accessScope === 'ALL') return true;
  const userScope = mapDepartmentToScope(user.department);
  return Boolean(userScope && doc.accessScope === userScope);
}

function scoreSection(queryWords, queryBigrams, doc, section) {
  const headingText = normalizeText(`${doc.title} ${doc.category} ${section.heading}`);
  const fullText = normalizeText(
    `${doc.title} ${doc.category} ${section.heading} ${section.content}`
  );
  const fullWordSet = new Set(extractWords(fullText));
  const headingWordSet = new Set(extractWords(headingText));

  let matchedWords = 0;
  let score = 0;

  for (const token of queryWords) {
    if (headingWordSet.has(token)) {
      matchedWords += 1;
      score += 3;
    } else if (fullWordSet.has(token)) {
      matchedWords += 1;
      score += 2;
    }
  }

  for (const bg of queryBigrams) {
    if (headingText.includes(bg)) {
      score += 4;
    } else if (fullText.includes(bg)) {
      score += 2.5;
    }
  }

  const coverage = queryWords.length > 0 ? matchedWords / queryWords.length : 0;
  return { score, matchedWords, coverage };
}

function searchAccessibleSections(question, documents, user) {
  const uniqueQueryWords = Array.from(new Set(extractWords(question)));
  if (uniqueQueryWords.length === 0) return [];
  const queryBigrams = extractBigrams(extractWords(question));

  const accessibleCandidates = [];
  let highestRestrictedScore = 0;

  for (const doc of documents) {
    if (doc.status !== 'INDEXED') continue;
    const allowed = canUserAccessDocument(doc, user);

    for (const section of doc.sections || []) {
      const result = scoreSection(uniqueQueryWords, queryBigrams, doc, section);
      if (!allowed) {
        if (result.score > highestRestrictedScore) {
          highestRestrictedScore = result.score;
        }
        continue;
      }

      const minWordsRequired = uniqueQueryWords.length >= 4 ? 3 : Math.min(2, uniqueQueryWords.length);
      if (result.matchedWords >= minWordsRequired && result.coverage >= 0.45 && result.score >= 6) {
        accessibleCandidates.push({ ...result, doc, section });
      }
    }
  }

  accessibleCandidates.sort((a, b) => b.score - a.score);
  if (accessibleCandidates.length === 0) return [];

  const topScore = accessibleCandidates[0].score;
  // Nếu câu hỏi khớp mạnh hơn rõ rệt với tài liệu hạn chế mà người dùng không có quyền xem,
  // từ chối suy đoán thay vì trả kết quả lạc đề từ tài liệu khác.
  if (highestRestrictedScore > topScore * 1.25 && accessibleCandidates[0].coverage < 0.7) {
    return [];
  }

  // Chỉ giữ tối đa 2 nguồn thực sự sát nhất (>= 65% điểm của nguồn đứng đầu)
  return accessibleCandidates.filter((item) => item.score >= topScore * 0.65).slice(0, 2);
}

export const chatService = {
  async listConversations() {
    if (IS_MOCK_MODE) {
      await simulateLatency(120);
      return null;
    }
    return apiClient.get('/conversations');
  },

  async createConversation(title = 'Cuộc hỏi mới') {
    if (IS_MOCK_MODE) {
      return null;
    }
    return apiClient.post('/conversations', { title });
  },

  async askQuestion({ question, conversationId, asOf = null, documents, user, settings }) {
    if (IS_MOCK_MODE) {
      await simulateLatency(480);

      const topMatches = searchAccessibleSections(question, documents, user);
      const now = new Date();
      const timeLabel = `${String(now.getHours()).padStart(2, '0')}:${String(
        now.getMinutes()
      ).padStart(2, '0')}`;

      if (topMatches.length === 0) {
        return {
          id: `msg-${Date.now()}`,
          role: 'assistant',
          grounded: false,
          answerStatus: 'INSUFFICIENT_EVIDENCE',
          asOfDate: asOf || null,
          hideCitationsUi: settings?.aiBehavior?.alwaysShowCitations === false,
          badgeLabel: 'Chưa xác minh được từ tài liệu',
          lead: 'Tôi chưa tìm thấy quy định phù hợp trong các tài liệu bạn được phép tra cứu.',
          summary:
            settings?.aiBehavior?.strictness === 'strict'
              ? 'Để đảm bảo độ chính xác, trợ lý không tự suy đoán ngoài kho tài liệu đã duyệt. Bạn có thể thử:'
              : 'Hiện chưa có tài liệu liên quan trực tiếp đến câu hỏi này. Bạn có thể thử:',
          bullets: [
            'Diễn đạt câu hỏi bằng từ khóa cụ thể hơn hoặc nêu rõ học kỳ/năm học/mã văn bản.',
            'Kiểm tra xem văn bản nội bộ liên quan đã được tải lên và phát hành chưa.',
            'Liên hệ Quản lý tri thức hoặc Quản trị viên nếu bạn cần quyền xem văn bản thuộc phạm vi đơn vị hạn chế.',
          ],
          citations: [],
          feedback: null,
          createdAt: timeLabel,
        };
      }

      const maxCitations = Math.max(1, Number(settings?.ragConfig?.maxCitations) || 3);
      const maxBullets = Math.max(1, Number(settings?.ragConfig?.maxBullets) || 6);
      const primary = topMatches[0];
      const citations = topMatches.slice(0, maxCitations).map(({ doc, section }) => ({
        docId: doc.id,
        docTitle: doc.title,
        location: section.location,
        preview: `“${section.content.slice(0, 96).trim()}...”`,
        excerpt: section.content,
        sectionId: section.id,
        documentVersion: doc.versionNumber || 1,
        sourceKind: section.sourceKind || 'EXTRACTED_TEXT',
      }));

      const bullets = topMatches.map(({ section }) => `${section.heading}: ${section.content}`);

      if (settings?.aiBehavior?.strictness === 'flexible') {
        bullets.push(
          'Gợi ý tham khảo: Nêu rõ số văn bản áp dụng và mốc thời gian thực hiện.'
        );
      }

      return {
        id: `msg-${Date.now()}`,
        role: 'assistant',
        grounded: true,
        answerStatus: 'VERIFIED',
        asOfDate: asOf || null,
        hideCitationsUi: settings?.aiBehavior?.alwaysShowCitations === false,
        badgeLabel: `Đã xác minh từ ${citations.length} đoạn mẫu (Demo)`,
        lead: `Dựa trên tài liệu "${primary.doc.title}", đây là hướng dẫn áp dụng:`,
        summary: `Thông tin được trích xuất từ ${topMatches.length} nguồn tài liệu mẫu:`,
        bullets: bullets.slice(0, maxBullets),
        citations,
        feedback: null,
        createdAt: timeLabel,
      };
    }

    const payload = {
      question,
      conversation_id: conversationId,
    };
    if (asOf) payload.as_of = asOf;
    return apiClient.post('/qa/ask', payload, { timeout: 300000 });
  },

  async submitFeedback({ conversationId, messageId, rating }) {
    if (IS_MOCK_MODE) {
      await simulateLatency(120);
      return { conversationId, messageId, rating };
    }
    return apiClient.post(`/conversations/${conversationId}/messages/${messageId}/feedback`, {
      rating,
    });
  },

  async deleteConversation(conversationId) {
    if (IS_MOCK_MODE) {
      await simulateLatency(120);
      return { deleted: true, id: conversationId };
    }
    return apiClient.delete(`/conversations/${conversationId}`);
  },
};
