import { useEffect, useState } from 'react';
import type { ChatMessage } from '../types';

interface MessageBubbleProps {
  message: ChatMessage;
  showDebug?: boolean;
}

export function MessageBubble({ message, showDebug = false }: MessageBubbleProps) {
  const isUser = message.role === 'user';
  const isLoading = message.is_loading === true;
  
  const [loadingStage, setLoadingStage] = useState('Đang kiểm tra kết nối...');

  useEffect(() => {
    if (!isLoading) return;

    const stages = [
      { text: 'Đang kiểm tra kết nối...', delay: 0 },
      { text: 'Đang phân tích câu hỏi...', delay: 400 },
      { text: 'Đang tìm trong dữ liệu cục bộ...', delay: 1000 },
      { text: 'Đang tổng hợp câu trả lời...', delay: 2000 },
    ];

    const timeouts = stages.map((stage) =>
      setTimeout(() => {
        setLoadingStage(stage.text);
      }, stage.delay)
    );

    return () => {
      timeouts.forEach(clearTimeout);
    };
  }, [isLoading]);

  // Dinh dang thoi gian theo kieu Viet Nam
  const timeLabel = new Date(message.timestamp).toLocaleTimeString('vi-VN', {
    hour: '2-digit',
    minute: '2-digit',
  });

  return (
    <div className={`message-bubble ${message.role}`}>
      {/* Nhãn vai trò */}
      <div className="bubble-role-label">
        {isUser ? 'Bạn' : 'TBD Chatbot'}
      </div>

      {/* Noi dung tin nhan hoac hien thi loading */}
      {isLoading ? (
        <div className="loading-bubble-content">
          <span>{loadingStage}</span>
          <div className="loading-indicator">
            <div className="loading-indicator-dot" />
            <div className="loading-indicator-dot" />
            <div className="loading-indicator-dot" />
          </div>
        </div>
      ) : (
        <div className="bubble-content">
          {/* Hien thi noi dung dang van ban thuong (khong render HTML) */}
          <span style={{ whiteSpace: 'pre-wrap' }}>{message.content}</span>
        </div>
      )}

      {/* Thông báo khi không có context */}
      {!isLoading && !isUser && message.has_context === false && (
        <div className="bubble-no-context">
          Thông tin này chưa có trong cơ sở dữ liệu hiện tại. Chatbot chỉ trả lời từ dữ liệu chính thức đã được nạp.
        </div>
      )}

      {/* Hiển thị chi tiết hiệu năng trong chế độ debug */}
      {showDebug && !isLoading && !isUser && message.performance && (
        <div className="bubble-perf-details">
          <div className="bubble-perf-title">Đo lường hiệu năng (Debug)</div>
          <div style={{ marginBottom: '4px', borderBottom: '1px solid #334155', paddingBottom: '4px' }}>
            <strong>API URL:</strong> http://localhost:8001/api/chat<br />
            <strong>Loại câu trả lời:</strong> {message.answer_type}
          </div>
          <div>Ý định câu hỏi (Intent): {message.performance.intent}</div>
          <div>Chiến lược tìm kiếm: {message.performance.search_strategy}</div>
          <div>Tổng thời gian: {message.performance.total_ms}ms</div>
          <div>Khớp Cache: {message.performance.cache_hit ? 'Có' : 'Không'}</div>
          <div>Khớp FAQ: {message.performance.faq_matched ? 'Có' : 'Không'}</div>
          <div>Viết lại câu hỏi: {message.performance.rewrite_called ? 'Có' : 'Không'}</div>
          <div>Gọi Gemini: {message.performance.gemini_called ? 'Có' : 'Không'}</div>
          {message.performance.gemini_called && (
            <div style={{ marginTop: '4px', borderTop: '1px dashed #334155', paddingTop: '4px' }}>
              - Nhúng: {message.performance.embedding_ms}ms<br />
              - Tìm kiếm Vector: {message.performance.vector_search_ms}ms<br />
              - Sinh câu trả lời: {message.performance.generation_ms}ms
            </div>
          )}
        </div>
      )}

      {/* Thoi gian gui */}
      {!isLoading && (
        <div className="bubble-meta">{timeLabel}</div>
      )}
    </div>
  );
}
