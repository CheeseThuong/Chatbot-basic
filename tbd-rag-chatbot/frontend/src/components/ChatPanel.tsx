// Panel chat chinh: danh sach tin nhan, o nhap, nut gui
// Quan ly conversation_id de duy tri lich su hoi thoai

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from 'react';
import { sendMessage } from '../services/api';
import type { ChatMessage, Source } from '../types';
import { MessageBubble } from './MessageBubble';

interface ChatPanelProps {
  onSourcesUpdate: (sources: Source[]) => void;
  pendingQuestion?: string | null;
  onPendingQuestionHandled?: () => void;
  showDebug?: boolean;
  onShowDebugChange?: (show: boolean) => void;
}

export function ChatPanel({
  onSourcesUpdate,
  pendingQuestion,
  onPendingQuestionHandled,
  showDebug = false,
  onShowDebugChange,
}: ChatPanelProps) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [conversationId, setConversationId] = useState<string | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Xu ly cau hoi dang cho tu SuggestedQuestions (truyen qua App.tsx)
  useEffect(() => {
    if (pendingQuestion) {
      handleSend(pendingQuestion);
      onPendingQuestionHandled?.();
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingQuestion]);

  // Tu dong cuon xuong cuoi khi co tin nhan moi
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // Xu ly gui cau hoi
  const handleSend = useCallback(
    async (questionText?: string) => {
      const question = (questionText ?? input).trim();
      if (!question || isLoading) return;

      setInput('');
      setError(null);

      // Tao tin nhan cua nguoi dung
      const userMessage: ChatMessage = {
        id: `user-${Date.now()}`,
        role: 'user',
        content: question,
        timestamp: new Date().toISOString(),
      };

      // Tao tin nhan loading cua tro ly
      const loadingId = `loading-${Date.now()}`;
      const loadingMessage: ChatMessage = {
        id: loadingId,
        role: 'assistant',
        content: '',
        timestamp: new Date().toISOString(),
        is_loading: true,
      };

      setMessages((prev) => [...prev, userMessage, loadingMessage]);
      setIsLoading(true);

      try {
        // Gui cau hoi kem conversation_id (neu da co)
        const response = await sendMessage(question, conversationId);

        // Cap nhat conversation_id tu response
        if (response.conversation_id) {
          setConversationId(response.conversation_id);
        }

        // Cap nhat panel nguon trich dan
        onSourcesUpdate(response.sources);

        // Thay the loading bubble bang cau tra loi thuc su
        const assistantMessage: ChatMessage = {
          id: `assistant-${Date.now()}`,
          role: 'assistant',
          content: response.answer,
          sources: response.sources,
          has_context: response.has_context,
          timestamp: new Date().toISOString(),
          answer_type: response.answer_type,
          performance: response.performance,
        };

        setMessages((prev) =>
          prev.map((m) => (m.id === loadingId ? assistantMessage : m)),
        );
      } catch (err) {
        let errorMsg = 'Hệ thống phản hồi quá lâu. Vui lòng thử lại hoặc kiểm tra backend.';
        if (err instanceof Error) {
          if (err.message.includes('Failed to fetch') || err.message.includes('NetworkError') || err.message.includes('fetch')) {
            errorMsg = 'Không thể kết nối backend. Vui lòng kiểm tra server FastAPI tại cổng 8001.';
          } else {
            errorMsg = err.message;
          }
        }

        setError(errorMsg);

        // Hien thi loi trong bubble thay vi loading
        const errorMessage: ChatMessage = {
          id: `error-${Date.now()}`,
          role: 'assistant',
          content: `Lỗi hệ thống: ${errorMsg}`,
          has_context: false,
          timestamp: new Date().toISOString(),
          answer_type: 'error',
        };

        setMessages((prev) =>
          prev.map((m) => (m.id === loadingId ? errorMessage : m)),
        );
      } finally {
        setIsLoading(false);
        inputRef.current?.focus();
      }
    },
    [input, isLoading, conversationId, onSourcesUpdate],
  );

  // Xu ly phim Enter (gui), Shift+Enter (xuong dong)
  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  // Bat dau cuoc hoi thoai moi
  const handleNewConversation = () => {
    setMessages([]);
    setConversationId(undefined);
    setError(null);
    onSourcesUpdate([]);
    inputRef.current?.focus();
  };

  const isEmpty = messages.length === 0;

  return (
    <div className="chat-panel">
      {/* Danh sach tin nhan */}
      <div className="chat-messages">
        {isEmpty ? (
          <div className="chat-empty-state">
            <span className="tbd-badge">TBD CHATBOT</span>
            <h2>Hỗ Trợ Tuyển Sinh</h2>
            <p>
              Chào bạn! Tôi là chatbot chính thức hỗ trợ tuyển sinh của Trường Đại học Thái Bình Dương.
              Bạn có thể hỏi tôi về các ngành học, học phí, chính sách học bổng, phương thức xét tuyển hoặc thông tin liên hệ tuyển sinh của trường.
            </p>
            <p style={{ fontSize: '13px', color: 'var(--color-text-light)' }}>
              Chọn câu hỏi gợi ý bên phải hoặc nhập câu hỏi của bạn bên dưới.
            </p>
          </div>
        ) : (
          messages.map((msg) => (
            <MessageBubble key={msg.id} message={msg} showDebug={showDebug} />
          ))
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Thanh nhap lieu */}
      <div className="chat-input-area">
        {error && (
          <div className="ingest-result error" style={{ padding: '8px 12px', fontSize: '12px' }}>
            {error}
          </div>
        )}

        <div className="chat-input-row">
          <textarea
            ref={inputRef}
            className="chat-input"
            placeholder="Nhập câu hỏi tuyển sinh của bạn tại đây... (Enter để gửi, Shift+Enter để xuống dòng)"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={isLoading}
            rows={1}
            maxLength={2000}
          />
          <button
            className="btn-send"
            onClick={() => handleSend()}
            disabled={!input.trim() || isLoading}
            type="button"
            aria-label="Gui cau hoi"
          >
            {isLoading ? 'Đang gửi...' : 'Gửi'}
          </button>
        </div>

        <div className="chat-input-actions">
          <div style={{ display: 'flex', gap: '16px', alignItems: 'center' }}>
            <button
              className="btn-new-conversation"
              onClick={handleNewConversation}
              type="button"
              disabled={isLoading}
            >
              Cuộc trò chuyện mới
            </button>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', cursor: 'pointer', userSelect: 'none' }}>
              <input
                type="checkbox"
                checked={showDebug}
                onChange={(e) => onShowDebugChange?.(e.target.checked)}
                style={{ cursor: 'pointer' }}
                disabled={isLoading}
              />
              <span style={{ color: 'var(--color-text-muted)', fontSize: '12px' }}>Chế độ Debug</span>
            </label>
          </div>
          <span className="input-hint">
            {conversationId
              ? `Hội thoại: ${conversationId.slice(0, 8)}`
              : 'Hội thoại mới'}
          </span>
        </div>
      </div>
    </div>
  );
}

export type { ChatPanelProps };
