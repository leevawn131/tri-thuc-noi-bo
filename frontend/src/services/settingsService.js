import { apiClient, IS_MOCK_MODE, simulateLatency } from './apiClient.js';

export const settingsService = {
  async saveSettings(settings) {
    if (IS_MOCK_MODE) {
      await simulateLatency(260);
      return settings;
    }
    return apiClient.put('/settings', settings);
  },

  async syncDataSource(sourceId) {
    if (IS_MOCK_MODE) {
      await simulateLatency(700);
      return { sourceId, lastSynced: 'Vừa xong' };
    }
    return apiClient.post(`/settings/data-sources/${sourceId}/sync`);
  },
};
