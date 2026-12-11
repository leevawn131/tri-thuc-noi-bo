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

  async uploadDocument({ title, category, accessScope, file, needsOcr = false }) {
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

      return {
        id: `doc-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        title: title.trim(),
        originalFilename: file?.name || `${title.trim()}.pdf`,
        category,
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
    formData.append('category', category);
    formData.append('access_scope', accessScope || 'ALL');
    formData.append('needs_ocr', String(Boolean(needsOcr)));
    if (file) formData.append('file', file);
    return apiClient.post('/documents/upload', formData, {
      timeout: 60000,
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

  async reprocessDocument(docId, { forceOcr = false } = {}) {
    if (IS_MOCK_MODE) {
      await simulateLatency(200);
      return { id: docId, status: 'PENDING', ocrUsed: Boolean(forceOcr), needsOcr: Boolean(forceOcr) };
    }
    return apiClient.post(`/documents/${docId}/reprocess`, { forceOcr: Boolean(forceOcr) });
  },

  async deleteDocument(docId) {
    if (IS_MOCK_MODE) {
      await simulateLatency(200);
      return { deleted: true, id: docId };
    }
    return apiClient.delete(`/documents/${docId}`);
  },
};
