import { apiClient, IS_MOCK_MODE } from './apiClient.js';

export const metricsService = {
  async getMetrics() {
    if (IS_MOCK_MODE) {
      return null;
    }
    return apiClient.get('/metrics');
  },
};
