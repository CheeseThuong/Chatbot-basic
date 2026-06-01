// Component hien thi trang thai ket noi backend
// Su dung van ban thuan (khong dung emoji hay icon)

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

  // Kiem tra trang thai khi component mount va moi 30 giay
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

  // Xac dinh class CSS va nhan van ban theo trang thai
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
      statusText = 'Backend đã kết nối';
    }
  }

  return (
    <div className="card status-panel-card">
      <div className="card-header">Trạng thái hệ thống</div>
      <div style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
        <div className={indicatorClass}>
          <span className="status-dot" />
          <span className="status-text">{statusText}</span>
        </div>

        {showDebug && error && (
          <div className="status-debug-hint" style={{ fontSize: '11px', color: '#B91C1C', background: '#FEF2F2', border: '1px solid #FEE2E2', padding: '8px', borderRadius: '4px' }}>
            <div style={{ fontWeight: 'bold', marginBottom: '2px' }}>Chi tiết lỗi kết nối (Debug):</div>
            <div>- URL gọi: http://localhost:8001/api/health</div>
            <div>- Endpoint: /api/health</div>
            <div>- Chi tiết lỗi: {error}</div>
          </div>
        )}

        {!loading && !error && status && (
          <div className="status-details">
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '6px' }}>
              <span>Dữ liệu cục bộ:</span>
              <span className="status-count">{status.vector_db_count >= 0 ? `${status.vector_db_count} tài liệu` : 'Lỗi kết nối DB'}</span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '6px' }}>
              <span>Chế độ trả lời:</span>
              <strong style={{ color: 'var(--color-primary)' }}>Local-first RAG</strong>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span>Nguồn ưu tiên:</span>
              <strong style={{ color: 'var(--color-primary)', textAlign: 'right' }}>Website chính thức & FAQ</strong>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
