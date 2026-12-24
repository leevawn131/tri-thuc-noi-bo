import { apiClient, IS_MOCK_MODE, simulateLatency } from './apiClient.js';

export const settingsService = {
  async getPublicProfile() {
    if (IS_MOCK_MODE) {
      return null;
    }
    return apiClient.get('/settings/public-profile');
  },

  async getSettings() {
    if (IS_MOCK_MODE) {
      await simulateLatency(150);
      return null;
    }
    return apiClient.get('/settings');
  },

  async saveSettings(settings) {
    if (IS_MOCK_MODE) {
      await simulateLatency(260);
      return settings;
    }
    return apiClient.put('/settings', settings);
  },

  async syncDataSource(sourceId) {
    if (IS_MOCK_MODE) {
      await simulateLatency(300);
      throw new Error(
        `Đồng bộ tự động nguồn ngoài (${sourceId}) chưa khả dụng. Vui lòng nhập qua tệp hoặc manifest ngoại tuyến.`
      );
    }
    return apiClient.post(`/settings/data-sources/${sourceId}/sync`);
  },
};
