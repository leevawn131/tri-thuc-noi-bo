import { apiClient, IS_MOCK_MODE, simulateLatency } from './apiClient.js';

export const documentService = {
  async listDocuments(params = {}) {
    if (IS_MOCK_MODE) {
      await simulateLatency(180);
      return null; // KnowledgeContext quản lý bản state demo
    }
    return apiClient.get('/documents', { params });
  },

  async getDocumentDetail(docId) {
    if (IS_MOCK_MODE) {
      await simulateLatency(120);
      return null;
    }
    return apiClient.get(`/documents/${docId}`);
  },

  async getDocumentExcerpt(docId, { sectionId, location, contentHash, expectedVersion } = {}) {
    if (IS_MOCK_MODE) {
      await simulateLatency(120);
      return null;
    }
    const params = {};
    if (sectionId) params.section_id = sectionId;
    if (location) params.location = location;
    if (contentHash) params.content_hash = contentHash;
    if (expectedVersion != null) params.expected_version = expectedVersion;
    return apiClient.get(`/documents/${docId}/excerpt`, { params });
  },

  async getDocumentStructure(docId) {
    if (IS_MOCK_MODE) {
      await simulateLatency(100);
      return [];
    }
    return apiClient.get(`/documents/${docId}/structure`);
  },

  async getDocumentRelations(docId) {
    if (IS_MOCK_MODE) {
      await simulateLatency(120);
      return { outgoing: [], incoming: [], counts: { outgoing: 0, incoming: 0, pendingReview: 0 } };
    }
    return apiClient.get(`/documents/${docId}/relations`);
  },

  async createDocumentRelation(docId, payload) {
    if (IS_MOCK_MODE) {
      await simulateLatency(180);
      return {
        id: `rel-${Date.now()}`,
        sourceDocumentId: docId,
        ...payload,
        resolutionStatus: payload.targetDocumentId ? 'RESOLVED' : 'UNRESOLVED',
        approvalStatus: payload.approveImmediately ? 'APPROVED' : 'PROPOSED',
      };
    }
    return apiClient.post(`/documents/${docId}/relations`, payload);
  },

  async updateDocumentRelation(docId, relId, payload) {
    if (IS_MOCK_MODE) {
      await simulateLatency(160);
      return { id: relId, ...payload };
    }
    return apiClient.patch(`/documents/${docId}/relations/${relId}`, payload);
  },

  async getDocumentRevisions(docId) {
    if (IS_MOCK_MODE) {
      await simulateLatency(120);
      return [];
    }
    return apiClient.get(`/documents/${docId}/revisions`);
  },

  async updateDocumentWorkflow(docId, payload) {
    if (IS_MOCK_MODE) {
      await simulateLatency(200);
      return null;
    }
    return apiClient.post(`/documents/${docId}/workflow`, payload);
  },

  async uploadDocument({ title, accessScope, file, needsOcr = false }) {
    const lowerName = (file?.name || '').toLowerCase();
    const isImageFile = ['.png', '.jpg', '.jpeg'].some((ext) => lowerName.endsWith(ext));
    const effectiveOcr = Boolean(needsOcr || isImageFile);

    if (IS_MOCK_MODE) {
      await simulateLatency(350);
      const today = new Date();
      const formattedDate = `${String(today.getDate()).padStart(2, '0')}/${String(
        today.getMonth() + 1
      ).padStart(2, '0')}/${today.getFullYear()}`;
      const sizeKb = file ? Math.max(12, Math.round(file.size / 1024)) : 420;
      const sizeLabel =
        sizeKb >= 1024 ? `${(sizeKb / 1024).toFixed(1)} MB` : `${sizeKb} KB`;
      const lowerTitle = `${title} ${lowerName}`.toLowerCase();
      let inferredType = 'Khác';
      if (lowerTitle.includes('kế hoạch') || lowerTitle.includes('ke_hoach')) inferredType = 'Kế hoạch';
      else if (lowerTitle.includes('quy trình') || lowerTitle.includes('quy_trinh')) inferredType = 'Quy trình';
      else if (lowerTitle.includes('thông báo') || lowerTitle.includes('thong_bao')) inferredType = 'Thông báo';
      else if (lowerTitle.includes('quyết định') || lowerTitle.includes('quyet_dinh')) inferredType = 'Quyết định';
      else if (lowerTitle.includes('hướng dẫn') || lowerTitle.includes('kịch bản')) inferredType = 'Hướng dẫn';
      else if (lowerTitle.includes('quy định') || lowerTitle.includes('chính sách')) inferredType = 'Quy định';

      return {
        id: `doc-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        title: title.trim(),
        originalFilename: file?.name || `${title.trim()}.pdf`,
        category: inferredType,
        documentCode: null,
        documentType: inferredType,
        summary: `Tài liệu ${inferredType.toLowerCase()} "${title.trim()}" đã được tiếp nhận và tự động phân tích nội dung.`,
        issuingBody: null,
        issuedDate: null,
        effectiveFrom: null,
        effectiveTo: null,
        validityNote: 'Không thời hạn',
        validityStatus: 'NO_EXPIRY',
        validityLabel: 'Không thời hạn',
        signer: null,
        recipients: null,
        updatedAt: formattedDate,
        status: 'PROCESSING',
        source: effectiveOcr ? 'Tải lên trực tiếp (OCR)' : 'Tải lên trực tiếp',
        accessScope: accessScope || 'ALL',
        fileSize: sizeLabel,
        ocrUsed: effectiveOcr,
        citationCount: 0,
        sections: [
          {
            id: `sec-${Date.now()}-1`,
            location: 'Trang 1 · Mục 1.1',
            heading: `Nội dung chính — ${title.trim()}`,
            content:
              'Nội dung đã được trích xuất tự động từ tài liệu tải lên. Bạn có thể chỉnh sửa lại câu chữ bên dưới để trợ lý AI trả lời sát nhất với quy trình thực tế.',
          },
        ],
      };
    }

    const formData = new FormData();
    formData.append('title', title);
    formData.append('access_scope', accessScope || 'ALL');
    formData.append('needs_ocr', String(Boolean(needsOcr)));
    if (file) formData.append('file', file);
    return apiClient.post('/documents/upload', formData, {
      timeout: 240000,
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },

  async updateDocument(docId, payload) {
    if (IS_MOCK_MODE) {
      await simulateLatency(260);
      return { id: docId, ...payload };
    }
    return apiClient.put(`/documents/${docId}`, payload);
  },

  async reprocessDocument(
    docId,
    { mode = 'full', forceOcr = false, overrideManual = false, targetPages = null } = {}
  ) {
    if (IS_MOCK_MODE) {
      await simulateLatency(200);
      return { id: docId, status: 'PENDING', ocrUsed: Boolean(forceOcr), needsOcr: Boolean(forceOcr) };
    }
    const body = {
      mode,
      forceOcr: Boolean(forceOcr),
      overrideManual: Boolean(overrideManual),
    };
    if (Array.isArray(targetPages) && targetPages.length > 0) {
      body.targetPages = targetPages;
    }
    return apiClient.post(`/documents/${docId}/reprocess`, body);
  },

  async deleteDocument(docId) {
    if (IS_MOCK_MODE) {
      await simulateLatency(200);
      return { deleted: true, id: docId };
    }
    return apiClient.delete(`/documents/${docId}`);
  },
};
