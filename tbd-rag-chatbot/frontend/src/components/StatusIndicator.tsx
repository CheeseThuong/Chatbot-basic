// Component hiển thị trạng thái kết nối backend
// Sử dụng văn bản thuần (không dùng emoji hay icon)

import { useEffect, useState } from 'react';
import { getHealth } from '../services/api';
import type { HealthStatus } from '../types';

interface StatusIndicatorProps {
  showDebug?: boolean;
}

export function StatusIndicator({ showDebug = false }: StatusIndicatorProps) {
  const [status, setStatus] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Kiểm tra trạng thái khi component mount và mỗi 30 giây
  useEffect(() => {
    let cancelled = false;

    async function checkHealth() {
      try {
        const result = await getHealth();
        if (!cancelled) {
          setStatus(result);
          setError(null);
        }
      } catch (err: any) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Unknown Network Error');
          setStatus(null);
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    checkHealth();
    const interval = setInterval(checkHealth, 30_000);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, []);

  // Xác định class CSS và nhãn văn bản theo trạng thái
  let indicatorClass = 'status-indicator loading';
  let statusText = 'Đang kiểm tra kết nối backend...';

  if (!loading) {
    if (error || !status) {
      indicatorClass = 'status-indicator error';
      statusText = 'Không thể kết nối backend';
    } else if (!status.gemini_configured) {
      indicatorClass = 'status-indicator degraded';
      statusText = 'Backend đang chạy nhưng thiếu cấu hình Gemini';
    } else if (status.vector_db_count <= 0) {
      indicatorClass = 'status-indicator degraded';
      statusText = 'Vector DB chưa có dữ liệu';
    } else {
      indicatorClass = 'status-indicator ok';
      statusText = 'Trạng thái hệ thống: Sẵn sàng';
    }
  }

  return (
    <div className="card status-panel-card">
      <div className="card-header">Trạng thái hệ thống</div>
      <div className="status-card-body">
        <div className={indicatorClass}>
          <span className="status-dot" />
          <span className="status-text">{statusText}</span>
        </div>

        {showDebug && error && (
          <div className="status-debug-hint ingest-result error">
            <div className="status-debug-title">Chi tiết lỗi kết nối (Debug):</div>
            <div>- URL gọi: http://localhost:8001/api/health</div>
            <div>- Endpoint: /api/health</div>
            <div>- Chi tiết lỗi: {error}</div>
          </div>
        )}

        {!loading && !error && status && (
          <div className="status-details">
            <div className="status-row">
              <span>Dữ liệu cục bộ:</span>
              <span className="status-count">{status.vector_db_count >= 0 ? `${status.vector_db_count} tài liệu` : 'Lỗi kết nối DB'}</span>
            </div>
            <div className="status-row">
              <span>Chế độ trả lời:</span>
              <strong className="status-value-highlight">Local-first RAG</strong>
            </div>
            <div className="status-row">
              <span>Nguồn ưu tiên:</span>
              <strong className="status-value-highlight-right">Website chính thức và FAQ đã biên soạn</strong>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
