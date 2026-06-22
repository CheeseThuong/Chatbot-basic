// Panel hien thi danh sach nguon trich dan sau moi cau tra loi
// Hien thi tieu de, URL, va doan trich theo schema Source

import type { Source } from '../types';

interface SourcePanelProps {
  sources: Source[];
  isAdminMode?: boolean;
}

export function SourcePanel({ sources, isAdminMode = false }: SourcePanelProps) {
  // Map loai nguon sang tieng Viet
  const getSourceTypeLabel = (type: string) => {
    switch (type) {
      case 'official_website':
        return 'Dữ liệu website chính thức';
      case 'curated_faq':
        return 'Câu hỏi thường gặp đã biên soạn';
      case 'uploaded_file':
        return 'Tài liệu đã tải lên';
      default:
        return 'Nguồn tài liệu khác';
    }
  };

  return (
    <div className="card source-panel">
      <div className="card-header">Nguồn Trích Dẫn</div>

      {sources.length === 0 ? (
        <div className="source-empty">
          Chưa có nguồn trích dẫn
          <br />
          Nguồn sẽ hiển thị sau khi câu hỏi được trả lời từ dữ liệu cục bộ.
        </div>
      ) : (
        <div className="source-list">
          {sources.map((source, index) => (
            <div key={`${source.source}-${index}`} className="source-item">
              {/* Tiêu đề nguồn */}
              <div className="source-item-title">
                <span>{source.title || source.source}</span>
                <span className={`source-type-badge ${source.source_type}`}>
                  {getSourceTypeLabel(source.source_type)}
                </span>
              </div>

              {/* URL gốc nếu có */}
              {source.original_url ? (
                <a
                  href={source.original_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="source-item-url"
                  title={source.original_url}
                >
                  {source.original_url}
                </a>
              ) : source.source_type === 'official_website' ? (
                <a
                  href={source.source}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="source-item-url"
                  title={source.source}
                >
                  {source.source}
                </a>
              ) : null}

              {/* Đoạn trích ngắn */}
              {source.snippet && (
                <p className="source-item-snippet">{source.snippet}</p>
              )}

              {/* Hien thi duong dan local va distance chi trong admin/debug mode */}
              {isAdminMode && (
                <div className="source-item-debug-path" style={{ marginTop: '4px', fontSize: '0.8rem', color: '#ffb703' }}>
                  {source.local_path && <span>Đường dẫn cục bộ: {source.local_path} | </span>}
                  <span>Khoảng cách vector (Distance): {source.distance !== undefined ? source.distance.toFixed(4) : 'N/A'}</span>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
