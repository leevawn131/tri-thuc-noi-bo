import { useCallback, useState } from 'react';

export function useAsyncAction(actionFn) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const run = useCallback(
    async (...args) => {
      setLoading(true);
      setError(null);
      try {
        return await actionFn(...args);
      } catch (err) {
        const message = err?.message || 'Đã xảy ra lỗi không mong muốn. Vui lòng thử lại.';
        setError(message);
        throw err;
      } finally {
        setLoading(false);
      }
    },
    [actionFn]
  );

  const clearError = useCallback(() => setError(null), []);

  return { loading, error, run, clearError };
}

export default useAsyncAction;
