import React from 'react';
import { BrowserRouter } from 'react-router-dom';
import { AuthProvider } from './contexts/AuthContext.jsx';
import { KnowledgeProvider } from './contexts/KnowledgeContext.jsx';
import AppRoutes from './routes/AppRoutes.jsx';

function App() {
  return (
    <BrowserRouter
      future={{
        v7_startTransition: true,
        v7_relativeSplatPath: true,
      }}
    >
      <AuthProvider>
        <KnowledgeProvider>
          <AppRoutes />
        </KnowledgeProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
