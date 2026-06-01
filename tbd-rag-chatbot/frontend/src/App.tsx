// Ung dung chinh - dieu huong giua trang Chat va trang Admin
// Su dung useState don gian thay vi React Router de giam phu thuoc

import { useCallback, useState } from 'react';
import { AdminPage } from './components/AdminPage';
import { ChatPanel } from './components/ChatPanel';
import { SourcePanel } from './components/SourcePanel';
import { StatusIndicator } from './components/StatusIndicator';
import { SuggestedQuestions } from './components/SuggestedQuestions';
import type { Source } from './types';

type Page = 'chat' | 'admin';

export function App() {
  const [currentPage, setCurrentPage] = useState<Page>('chat');
  const [sources, setSources] = useState<Source[]>([]);
  // Tham chieu den ham gui cau hoi tu ChatPanel (de SuggestedQuestions co the kich hoat)
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null);
  const [showDebug, setShowDebug] = useState<boolean>(false);

  // Xu ly khi nguoi dung chon cau hoi goi y
  const handleSuggestedQuestion = useCallback((question: string) => {
    setCurrentPage('chat');
    setPendingQuestion(question);
  }, []);

  // Xu ly cap nhat nguon trich dan tu ChatPanel
  const handleSourcesUpdate = useCallback((newSources: Source[]) => {
    setSources(newSources);
  }, []);

  return (
    <div className="app-layout">
      {/* Header voi tieu de va dieu huong */}
      <header className="app-header">
        <div className="app-header-left">
          <div className="app-header-title">
            <span>TBD</span> Chatbot Hỗ Trợ Tuyển Sinh
          </div>
          <div className="app-header-subtitle">
            Trợ lý tra cứu thông tin từ dữ liệu chính thức của trường
          </div>
        </div>
        <nav className="app-header-nav">
          <button
            className={`nav-btn${currentPage === 'chat' ? ' active' : ''}`}
            onClick={() => setCurrentPage('chat')}
            type="button"
          >
            Chatbot
          </button>
          <button
            className={`nav-btn${currentPage === 'admin' ? ' active' : ''}`}
            onClick={() => setCurrentPage('admin')}
            type="button"
          >
            Quản trị
          </button>
        </nav>
      </header>

      {/* Noi dung chinh */}
      <main className="main-content">
        {currentPage === 'chat' ? (
          <div className="chat-layout">
            {/* Panel chat chinh */}
            <div className="chat-main">
              <ChatPanel
                onSourcesUpdate={handleSourcesUpdate}
                pendingQuestion={pendingQuestion}
                onPendingQuestionHandled={() => setPendingQuestion(null)}
                showDebug={showDebug}
                onShowDebugChange={setShowDebug}
              />
            </div>

            {/* Sidebar ben phai */}
            <aside className="chat-sidebar">
              <StatusIndicator showDebug={showDebug} />
              <SuggestedQuestions
                onSelect={handleSuggestedQuestion}
              />
              <SourcePanel sources={sources} isAdminMode={showDebug} />
            </aside>
          </div>
        ) : (
          <AdminPage />
        )}
      </main>
    </div>
  );
}
