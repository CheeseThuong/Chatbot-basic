import { useEffect, useState } from 'react';
import type { ChatMessage } from '../types';

// Bộ phân tích văn bản: Hỗ trợ định dạng in đậm (**) và in nghiêng (*)
const renderFormattedText = (text: string) => {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    const italicParts = part.split(/(\*[^*]+\*)/g);
    return italicParts.map((subPart, subIdx) => {
      if (subPart.startsWith('*') && subPart.endsWith('*')) {
        return <em key={`${idx}-${subIdx}`}>{subPart.slice(1, -1)}</em>;
      }
      return subPart;
    });
  });
};

// Định dạng văn bản cho các đoạn văn, tiêu đề và danh sách
function formatMessageContent(content: string): React.ReactNode {
  const lines = content.split('\n');
  const elements: React.ReactNode[] = [];
  let currentListType: 'ul' | 'ol' | null = null;
  let currentList: React.ReactNode[] = [];

  const flushList = (key: number) => {
    if (currentList.length > 0) {
      if (currentListType === 'ul') {
        elements.push(<ul key={`ul-${key}`} className="markdown-list">{currentList}</ul>);
      } else {
        elements.push(<ol key={`ol-${key}`} className="markdown-list">{currentList}</ol>);
      }
      currentList = [];
      currentListType = null;
    }
  };

  lines.forEach((line, idx) => {
    const trimmed = line.trim();
    const isBullet = trimmed.startsWith('* ') || trimmed.startsWith('- ') || trimmed.startsWith('• ');
    const isNumbered = /^\d+\.\s+/.test(trimmed);

    if (isBullet) {
      if (currentListType !== 'ul') {
        flushList(idx);
        currentListType = 'ul';
      }
      const cleanLine = trimmed.replace(/^[*\-•]\s+/, '');
      currentList.push(
        <li key={`li-${idx}`} className="markdown-list-item">
          {renderFormattedText(cleanLine)}
        </li>
      );
    } else if (isNumbered) {
      if (currentListType !== 'ol') {
        flushList(idx);
        currentListType = 'ol';
      }
      const cleanLine = trimmed.replace(/^\d+\.\s+/, '');
      currentList.push(
        <li key={`li-${idx}`} className="markdown-list-item">
          {renderFormattedText(cleanLine)}
        </li>
      );
    } else {
      flushList(idx);
      if (trimmed === '') {
        elements.push(<div key={`br-${idx}`} className="markdown-para-spacing" />);
      } else {
        if (trimmed.startsWith('### ')) {
          elements.push(
            <h4 key={`h3-${idx}`} className="markdown-h4">
              {renderFormattedText(trimmed.substring(4))}
            </h4>
          );
        } else if (trimmed.startsWith('## ')) {
          elements.push(
            <h3 key={`h2-${idx}`} className="markdown-h3">
              {renderFormattedText(trimmed.substring(3))}
            </h3>
          );
        } else if (trimmed.startsWith('# ')) {
          elements.push(
            <h2 key={`h1-${idx}`} className="markdown-h2">
              {renderFormattedText(trimmed.substring(2))}
            </h2>
          );
        } else {
          elements.push(
            <p key={`p-${idx}`} className="markdown-paragraph">
              {renderFormattedText(line)}
            </p>
          );
        }
      }
    }
  });

  flushList(lines.length);
  return elements;
}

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

  // Định dạng thời gian hiển thị theo kiểu Việt Nam
  const timeLabel = new Date(message.timestamp).toLocaleTimeString('vi-VN', {
    hour: '2-digit',
    minute: '2-digit',
  });

  // Kiểm tra điều kiện hiển thị cảnh báo không có context:
  // Không phải tin nhắn của người dùng, không đang load, has_context là false
  // Và loại phản hồi không phải là chào hỏi, làm rõ ý định, hoặc báo lỗi trực tiếp
  const shouldShowNoContextNotice =
    !isLoading &&
    !isUser &&
    message.has_context === false &&
    message.answer_type !== 'greeting' &&
    message.answer_type !== 'clarification' &&
    message.answer_type !== 'error';

  return (
    <div className={`message-bubble ${message.role}`}>
      {/* Nhãn vai trò */}
      <div className="bubble-role-label">
        {isUser ? 'Bạn' : 'TBD Chatbot'}
      </div>

      {/* Nội dung tin nhắn chính hoặc hiệu ứng đang tải */}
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
          {formatMessageContent(message.content)}
        </div>
      )}

      {/* Thông báo khi không có context trích dẫn phù hợp */}
      {shouldShowNoContextNotice && (
        <div className="bubble-no-context">
          Thông tin này chưa có trong cơ sở dữ liệu hiện tại. Chatbot chỉ trả lời từ dữ liệu chính thức đã được nạp.
        </div>
      )}
      {/* Hiển thị chi tiết hiệu năng trong chế độ debug */}
      {showDebug && !isLoading && !isUser && message.performance && (
        <div className="bubble-perf-details">
          <div className="bubble-perf-title">Đo lường hiệu năng (Debug)</div>
          <div className="perf-header-line">
            <strong>API URL:</strong> http://localhost:8001/api/chat<br />
            <strong>Loại câu trả lời:</strong> {message.answer_type}
          </div>
          <div>Ý định câu hỏi (Intent): {message.performance.intent}</div>
          {message.performance.rewrite_called && message.performance.rewritten_query && (
            <div style={{ color: '#ffb703', fontWeight: 'bold' }}>Câu hỏi đã viết lại: "{message.performance.rewritten_query}"</div>
          )}
          <div>Chiến lược tìm kiếm: {message.performance.search_strategy}</div>
          <div>Tổng thời gian: {message.performance.total_ms}ms</div>
          <div>Khớp Cache: {message.performance.cache_hit ? 'Có' : 'Không'}</div>
          <div>Khớp FAQ: {message.performance.faq_matched ? 'Có' : 'Không'}</div>
          <div>Viết lại câu hỏi: {message.performance.rewrite_called ? 'Có' : 'Không'}</div>
          <div>Gọi Gemini: {message.performance.gemini_called ? 'Có' : 'Không'}</div>
          {message.performance.gemini_called && (
            <div className="perf-details-gemini">
              - Nhúng: {message.performance.embedding_ms}ms<br />
              - Tìm kiếm Vector: {message.performance.vector_search_ms}ms<br />
              - Sinh câu trả lời: {message.performance.generation_ms}ms
            </div>
          )}
        </div>
      )}

      {/* Thời gian gửi */}
      {!isLoading && (
        <div className="bubble-meta">{timeLabel}</div>
      )}
    </div>
  );
}
