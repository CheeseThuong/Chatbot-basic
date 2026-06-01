// Trang quản trị - Đồng bộ và nạp dữ liệu cục bộ vào ChromaDB
// CHỈ DÀNH CHO SỬ DỤNG NỘI BỘ - không triển khai công khai

import { useEffect, useRef, useState } from 'react';
import {
  syncSeedUrls,
  syncUrl,
  getSyncStatus,
  ingestLocal,
  uploadFiles,
} from '../services/api';
import type { IngestResult } from '../types';

export function AdminPage() {
  // Trạng thái Sync Status
  const [syncStatus, setSyncStatus] = useState<any>(null);
  const [statusLoading, setStatusLoading] = useState(false);

  // Trạng thái đồng bộ Seed URLs
  const [syncSeedLoading, setSyncSeedLoading] = useState(false);
  const [syncSeedResult, setSyncSeedResult] = useState<any>(null);
  const [syncSeedError, setSyncSeedError] = useState<string | null>(null);

  // Trạng thái đồng bộ 1 URL
  const [singleUrlInput, setSingleUrlInput] = useState('');
  const [syncSingleLoading, setSyncSingleLoading] = useState(false);
  const [syncSingleResult, setSyncSingleResult] = useState<any>(null);
  const [syncSingleError, setSyncSingleError] = useState<string | null>(null);

  // Trạng thái nạp dữ liệu Local (Ingest Local)
  const [ingestRebuild, setIngestRebuild] = useState(true);
  const [ingestLoading, setIngestLoading] = useState(false);
  const [ingestResult, setIngestResult] = useState<IngestResult | null>(null);
  const [ingestError, setIngestError] = useState<string | null>(null);

  // Trạng thái upload file
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [fileLoading, setFileLoading] = useState(false);
  const [fileResult, setFileResult] = useState<IngestResult | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  // Trạng thái kiểm tra kết nối thử
  const [testResult, setTestResult] = useState<any>(null);
  const [testLoading, setTestLoading] = useState(false);
  const [testError, setTestError] = useState<string | null>(null);

  const handleTestConnection = async () => {
    setTestLoading(true);
    setTestError(null);
    setTestResult(null);
    try {
      const response = await fetch((import.meta.env.VITE_API_URL || 'http://localhost:8001') + '/api/health');
      if (!response.ok) {
        throw new Error(`Lỗi kết nối: HTTP ${response.status} ${response.statusText}`);
      }
      const data = await response.json();
      setTestResult(data);
    } catch (err: any) {
      setTestError(err instanceof Error ? err.message : 'Lỗi không thể kết nối đến backend tại http://localhost:8001');
    } finally {
      setTestLoading(false);
    }
  };

  // Lấy trạng thái đồng bộ hiện tại
  const fetchSyncStatus = async () => {
    setStatusLoading(true);
    try {
      const result = await getSyncStatus();
      setSyncStatus(result);
    } catch (err) {
      console.error('Không thể lấy trạng thái đồng bộ:', err);
    } finally {
      setStatusLoading(false);
    }
  };

  useEffect(() => {
    fetchSyncStatus();
  }, []);

  // Xử lý đồng bộ toàn bộ Seed URLs
  const handleSyncSeedUrls = async () => {
    const confirmed = window.confirm(
      'Hệ thống sẽ tải lại toàn bộ các trang web hạt giống của TBD về máy cục bộ. Bạn có muốn thực hiện?'
    );
    if (!confirmed) return;

    setSyncSeedLoading(true);
    setSyncSeedError(null);
    setSyncSeedResult(null);

    try {
      const result = await syncSeedUrls();
      setSyncSeedResult(result);
      await fetchSyncStatus();
    } catch (err) {
      setSyncSeedError(err instanceof Error ? err.message : 'Lỗi không xác định');
    } finally {
      setSyncSeedLoading(false);
    }
  };

  // Xử lý đồng bộ 1 URL đơn lẻ
  const handleSyncSingleUrl = async () => {
    const url = singleUrlInput.trim();
    if (!url) {
      setSyncSingleError('Vui lòng nhập URL cần đồng bộ');
      return;
    }

    setSyncSingleLoading(true);
    setSyncSingleError(null);
    setSyncSingleResult(null);

    try {
      const result = await syncUrl(url);
      setSyncSingleResult(result);
      setSingleUrlInput('');
      await fetchSyncStatus();
    } catch (err) {
      setSyncSingleError(err instanceof Error ? err.message : 'Lỗi không xác định');
    } finally {
      setSyncSingleLoading(false);
    }
  };

  // Xử lý nạp dữ liệu Local vào ChromaDB
  const handleIngestLocal = async () => {
    const modeLabel = ingestRebuild ? 'Rebuild (Xóa hết nạp lại)' : 'Incremental (Chỉ nạp thay đổi)';
    const confirmed = window.confirm(
      `Hệ thống sẽ nạp toàn bộ các trang web đã tải cục bộ, FAQ biên soạn và các file đã tải lên vào CSDL Vector bằng chế độ: ${modeLabel}.\nBạn có chắc chắn muốn thực hiện?`
    );
    if (!confirmed) return;

    setIngestLoading(true);
    setIngestError(null);
    setIngestResult(null);

    try {
      const result = await ingestLocal(ingestRebuild);
      setIngestResult(result);
    } catch (err) {
      setIngestError(err instanceof Error ? err.message : 'Lỗi không xác định');
    } finally {
      setIngestLoading(false);
    }
  };

  // Xử lý upload file tài liệu lẻ
  const handleUploadFiles = async () => {
    if (selectedFiles.length === 0) {
      setFileError('Vui lòng chọn ít nhất một file');
      return;
    }

    setFileLoading(true);
    setFileError(null);
    setFileResult(null);

    try {
      const result = await uploadFiles(selectedFiles);
      setFileResult(result);
      setSelectedFiles([]);
      if (fileInputRef.current) fileInputRef.current.value = '';
    } catch (err) {
      setFileError(err instanceof Error ? err.message : 'Lỗi không xác định');
    } finally {
      setFileLoading(false);
    }
  };

  // Xử lý chọn file tải lên
  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    setSelectedFiles(files);
    setFileError(null);
    setFileResult(null);
  };

  // Định dạng kích thước file
  const formatBytes = (bytes: number) => {
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const dm = 2;
    const sizes = ['Bytes', 'KB', 'MB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(dm)) + ' ' + sizes[i];
  };

  return (
    <div className="admin-layout">
      {/* Cảnh báo sử dụng nội bộ */}
      <div className="admin-warning">
        <strong>CẢNH BÁO: TRANG QUẢN TRỊ - CHỈ SỬ DỤNG NỘI BỘ</strong>
        Trang này cho phép đồng bộ thông tin website và nạp dữ liệu cục bộ vào CSDL Vector ChromaDB. Mọi thay đổi dữ liệu sẽ ảnh hưởng trực tiếp đến câu trả lời của chatbot tuyển sinh.
      </div>

      {/* 0. Kết nối thử backend */}
      <div className="admin-section">
        <div className="admin-section-header">
          <h3>Kết Nối Thử Backend</h3>
          <p>Kiểm tra trực tiếp kết nối từ trình duyệt đến API Health của Backend tại cổng 8001.</p>
        </div>
        <div className="admin-section-body">
          <button className="btn btn-secondary" onClick={handleTestConnection} disabled={testLoading}>
            {testLoading ? 'Đang kiểm tra...' : 'Kết nối thử backend'}
          </button>
          
          {testError && (
            <div className="ingest-result error" style={{ marginTop: '12px' }}>
              {testError}
            </div>
          )}
          
          {testResult && (
            <div className="ingest-result success" style={{ marginTop: '12px' }}>
              <strong>Kết nối thành công! Kết quả JSON:</strong>
              <pre style={{ margin: '8px 0 0 0', background: 'var(--color-bg-secondary)', padding: '10px', borderRadius: '4px', overflowX: 'auto', fontSize: '12px', color: 'var(--color-text)' }}>
                {JSON.stringify(testResult, null, 2)}
              </pre>
            </div>
          )}
        </div>
      </div>

      {/* 1. Trạng thái đồng bộ cục bộ hiện tại */}
      <div className="admin-section">
        <div className="admin-section-header">
          <h3>Trạng Thái Dữ Liệu Cục Bộ</h3>
          <p>Thông tin thống kê từ nhật ký đồng bộ hóa cục bộ (sync_manifest.json).</p>
        </div>
        <div className="admin-section-body">
          {statusLoading ? (
            <div>Đang tải thông tin trạng thái...</div>
          ) : syncStatus ? (
            <div className="sync-status-details">
              <div className="sync-status-row">
                <span>Tổng số URL theo dõi:</span>
                <span className="sync-status-value">{syncStatus.total_monitored_urls} URL</span>
              </div>
              <div className="sync-status-row">
                <span>Số trang web đồng bộ thành công:</span>
                <span className="sync-status-value">{syncStatus.total_pages} trang</span>
              </div>
              <div className="sync-status-row">
                <span>Dung lượng dữ liệu cục bộ:</span>
                <span className="sync-status-value">{formatBytes(syncStatus.total_content_size_bytes)}</span>
              </div>
              <div className="sync-status-row">
                <span>Đồng bộ gần nhất:</span>
                <span className="sync-status-value">
                  {syncStatus.last_sync_time
                    ? new Date(syncStatus.last_sync_time).toLocaleString('vi-VN')
                    : 'Chưa thực hiện'}
                </span>
              </div>
              {syncStatus.failed_urls && syncStatus.failed_urls.length > 0 && (
                <div style={{ marginTop: '8px' }}>
                  <div style={{ color: 'var(--color-error)', fontWeight: 'bold', fontSize: '12px', marginBottom: '4px' }}>
                    Danh sách URL lỗi ({syncStatus.failed_urls.length}):
                  </div>
                  <div style={{ maxHeight: '100px', overflowY: 'auto', background: '#FEE2E2', border: '1px solid #FCA5A5', padding: '8px', borderRadius: '4px', fontSize: '12px' }}>
                    {syncStatus.failed_urls.map((f: any, idx: number) => (
                      <div key={idx} style={{ marginBottom: '4px', borderBottom: '1px solid #FECACA', paddingBottom: '2px' }}>
                        <a href={f.url} target="_blank" rel="noreferrer" style={{ color: '#B91C1C', textDecoration: 'none' }}>{f.url}</a>
                        <div style={{ color: '#991B1B', fontSize: '11px' }}>Lỗi: {f.error}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div>Chưa có thông tin đồng bộ cục bộ. Hãy chạy đồng bộ.</div>
          )}
          <button className="btn btn-secondary" onClick={fetchSyncStatus} disabled={statusLoading}>
            Cập nhật trạng thái
          </button>
        </div>
      </div>

      {/* 2. Đồng bộ Website */}
      <div className="admin-section">
        <div className="admin-section-header">
          <h3>Đồng Bộ Hóa Website TBD</h3>
          <p>Tải nội dung trang tuyển sinh chính thức về các file JSON/MD cục bộ.</p>
        </div>
        <div className="admin-section-body" style={{ gap: '20px' }}>
          {/* Seed URLs sync */}
          <div style={{ borderBottom: '1px solid var(--color-border)', paddingBottom: '20px' }}>
            <h4 style={{ fontSize: '14px', fontWeight: 'bold', marginBottom: '8px', color: 'var(--color-primary)' }}>
              Đồng bộ Toàn bộ Seed URLs
            </h4>
            <p style={{ fontSize: '13px', color: 'var(--color-text-muted)', marginBottom: '12px' }}>
              Tải lại toàn bộ 10 URL trang tuyển sinh hạt giống chính thức của TBD để làm mới tệp tin cục bộ.
            </p>
            {syncSeedError && <div className="ingest-result error" style={{ marginBottom: '12px' }}>{syncSeedError}</div>}
            {syncSeedResult && (
              <div className="ingest-result success" style={{ marginBottom: '12px' }}>
                Đồng bộ Seed URLs hoàn tất. Thành công: {syncSeedResult.successful_urls}/{syncSeedResult.total_urls} trang.
              </div>
            )}
            <button className="btn btn-primary" onClick={handleSyncSeedUrls} disabled={syncSeedLoading}>
              {syncSeedLoading ? 'Đang đồng bộ...' : 'Đồng bộ danh sách Seed URLs'}
            </button>
          </div>

          {/* Single URL sync */}
          <div>
            <h4 style={{ fontSize: '14px', fontWeight: 'bold', marginBottom: '8px', color: 'var(--color-primary)' }}>
              Đồng bộ 1 URL đơn lẻ
            </h4>
            <p style={{ fontSize: '13px', color: 'var(--color-text-muted)', marginBottom: '12px' }}>
              Đồng bộ một URL cụ thể thuộc tên miền tbd.edu.vn hoặc tuyensinh.tbd.edu.vn.
            </p>
            <div style={{ display: 'flex', gap: '12px', marginBottom: '12px' }}>
              <input
                type="text"
                className="chat-input"
                style={{ minHeight: '40px', padding: '8px 12px', fontSize: '14px' }}
                placeholder="https://tbd.edu.vn/tuyen-sinh/hoc-phi/"
                value={singleUrlInput}
                onChange={(e) => setSingleUrlInput(e.target.value)}
                disabled={syncSingleLoading}
              />
              <button className="btn btn-primary" onClick={handleSyncSingleUrl} disabled={syncSingleLoading || !singleUrlInput.trim()}>
                {syncSingleLoading ? 'Đang lưu...' : 'Đồng bộ URL'}
              </button>
            </div>
            {syncSingleError && <div className="ingest-result error">{syncSingleError}</div>}
            {syncSingleResult && (
              <div className="ingest-result success">
                Đồng bộ thành công: "{syncSingleResult.title}" đã được lưu tại thư mục cục bộ.
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 3. Ingest Local Data */}
      <div className="admin-section">
        <div className="admin-section-header">
          <h3>Nạp Dữ Liệu Cục Bộ Vào CSDL Vector</h3>
          <p>
            Phân tách toàn bộ trang web cục bộ đã tải, curated FAQ và tài liệu tải lên thành phân mảnh (chunks),
            sau đó nhúng và chèn vào ChromaDB.
          </p>
        </div>
        <div className="admin-section-body">
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', cursor: 'pointer', marginBottom: '8px', userSelect: 'none' }}>
            <input
              type="checkbox"
              checked={ingestRebuild}
              onChange={(e) => setIngestRebuild(e.target.checked)}
              disabled={ingestLoading}
              style={{ width: '16px', height: '16px', cursor: 'pointer' }}
            />
            <span style={{ fontSize: '14px', fontWeight: '600' }}>
              Chế độ Rebuild (Xóa toàn bộ dữ liệu CSDL cũ trước khi nạp mới)
            </span>
          </label>
          <p style={{ fontSize: '12px', color: 'var(--color-text-muted)', marginTop: '-6px', marginBottom: '12px', marginLeft: '24px' }}>
            * Nếu bỏ tích, hệ thống sẽ chạy ở chế độ <strong>Incremental</strong> (Chỉ thêm các phân mảnh mới hoặc phân mảnh có nội dung thay đổi dựa trên mã băm).
          </p>

          {ingestError && <div className="ingest-result error" style={{ marginBottom: '12px' }}>{ingestError}</div>}
          {ingestResult && (
            <div className="ingest-result success" style={{ marginBottom: '12px' }}>
              <div>{ingestResult.message}</div>
              <div className="ingest-result-stats">
                <span className="ingest-stat">Thêm mới: {ingestResult.added}</span>
                <span className="ingest-stat">Trùng lặp: {ingestResult.skipped}</span>
                <span className="ingest-stat">Thất bại: {ingestResult.failed}</span>
              </div>
            </div>
          )}

          <button className="btn btn-accent" onClick={handleIngestLocal} disabled={ingestLoading}>
            {ingestLoading ? 'Đang nạp dữ liệu...' : 'Nạp Dữ Liệu Cục Bộ'}
          </button>
        </div>
      </div>

      {/* 4. Upload File lẻ */}
      <div className="admin-section">
        <div className="admin-section-header">
          <h3>Tải Lên Tài Liệu Phụ Trợ (.txt, .pdf, .docx, .md)</h3>
          <p>Các tài liệu bổ sung sẽ được lưu vào thư mục cục bộ và chèn vào ChromaDB.</p>
        </div>
        <div className="admin-section-body">
          <div className="file-drop-zone">
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".txt,.pdf,.docx,.md,.markdown"
              onChange={handleFileChange}
              disabled={fileLoading}
            />
            <div className="file-drop-label">
              <strong>Chọn các tệp tin từ máy tính</strong>
              Định dạng cho phép: .txt, .pdf, .docx, .md (Tối đa 10MB/file)
            </div>
          </div>

          {selectedFiles.length > 0 && (
            <div className="selected-files">
              {selectedFiles.map((f) => (
                <div key={f.name} className="selected-file-item">
                  <span>{f.name}</span>
                  <strong>{(f.size / 1024).toFixed(1)} KB</strong>
                </div>
              ))}
            </div>
          )}

          {fileError && <div className="ingest-result error">{fileError}</div>}
          {fileResult && (
            <div className="ingest-result success">
              <div>{fileResult.message}</div>
              <div className="ingest-result-stats">
                <span className="ingest-stat">Thêm mới: {fileResult.added}</span>
                <span className="ingest-stat">Bỏ qua: {fileResult.skipped}</span>
                <span className="ingest-stat">Thất bại: {fileResult.failed}</span>
              </div>
            </div>
          )}

          <button
            className="btn btn-primary"
            onClick={handleUploadFiles}
            disabled={fileLoading || selectedFiles.length === 0}
            type="button"
          >
            {fileLoading ? 'Đang xử lý...' : `Nạp ${selectedFiles.length} tài liệu vào CSDL`}
          </button>
        </div>
      </div>
    </div>
  );
}
